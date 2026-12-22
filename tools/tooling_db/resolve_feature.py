"""
Reference implementation of the Module 3 matching logic on top of the tooling database.

It is NOT the production service: it is a readable, runnable spec that shows how the tables
fit together, so the FastAPI service can be built (and tested) against the same behaviour.

    python scripts/resolve_feature.py --dsn ... --shop DEMO-BLR-01 --material "EN8" \
        --feature '{"type": "HOLE", "diameter": 10, "depth": 20, "through": true, "it_grade": 7}'

Statuses per tool requirement
    available            tool (and its holder / insert partner) is owned AND free right now (qty_available > 0)
    purchase_required    a suitable tool exists in the catalogue but the shop has none free (not owned, or all busy)
    catalog_gap          no tool in the catalogue can do this step (catalogue needs extending)
    outsource_operation  the operation itself is not done in-house (grinding, honing, gun drilling)
    manual_review        no rule matched
"""
import argparse, json, math, re, sys
import psycopg
from psycopg.rows import dict_row

DEFAULT_IT = 12   # general tolerance ISO 2768-m when the drawing gives none


def norm(s): return re.sub(r"[\s\-\._/()]", "", s.upper())


class Resolver:
    def __init__(self, conn, shop):
        self.c = conn.cursor(row_factory=dict_row)
        self.shop = shop

    def q(self, sql, *a):
        self.c.execute(sql, a); return self.c.fetchall()

    def q1(self, sql, *a):
        r = self.q(sql, *a); return r[0] if r else None

    # ---------------- material ------------------------------------------------------------
    def material(self, text, hrc=None):
        m = self.q1("""SELECT m.* FROM material_aliases a JOIN materials m USING (material_code)
                       WHERE a.alias_normalized = %s""", norm(text))
        if not m:
            return None
        m = dict(m)
        # drawing hardness overrides the supply condition: machining after hardening -> ISO H
        if hrc and hrc >= 45:
            m.update(iso_group="H", vdi_group=39 if hrc >= 55 else 38, note=f"Hardness {hrc} HRC on drawing -> treated as ISO H")
        return m

    # ---------------- rule selection ------------------------------------------------------
    @staticmethod
    def holds(cond, f, mat):
        D, it, ra = f.get("D"), f.get("it_grade", DEFAULT_IT), f.get("ra")
        ratio = (f["depth"] / D) if f.get("depth") and D else None
        checks = {
            "dia_min": lambda v: D is not None and D >= v, "dia_max": lambda v: D is not None and D <= v,
            "depth_ratio_min": lambda v: ratio is not None and ratio >= v, "depth_ratio_max": lambda v: ratio is None or ratio <= v,
            "it_min": lambda v: it >= v, "it_max": lambda v: it <= v,
            "ra_min": lambda v: ra is not None and ra >= v, "ra_max": lambda v: ra is not None and ra <= v,
            "through": lambda v: f.get("through") is v,
            "thread_series": lambda v: f.get("series") == v,
            "pitch_min": lambda v: f.get("P") is not None and f["P"] >= v, "pitch_max": lambda v: f.get("P") is not None and f["P"] <= v,
            "iso_groups": lambda v: mat["iso_group"] in v, "iso_groups_not": lambda v: mat["iso_group"] not in v,
            "hardness_hrc_min": lambda v: (mat.get("hardness_hrc_typ") or 0) >= v,
            "width_min": lambda v: f.get("width", 0) >= v, "width_max": lambda v: f.get("width", 1e9) <= v,
            "flatness_min": lambda v: f.get("flatness") is not None and f["flatness"] >= v,
            "flatness_max": lambda v: f.get("flatness") is not None and f["flatness"] <= v,
        }
        return all(checks[k](v) for k, v in cond.items())

    def pick_rule(self, f, mat):
        for r in self.q("SELECT * FROM feature_operation_rules WHERE feature_type = %s ORDER BY priority", f["type"]):
            if self.holds(r["conditions"], f, mat):
                return r
        return None

    # ---------------- sizing ----------------------------------------------------------------
    def size(self, rule, param, f):
        D = f.get("D")
        if rule == "D": return D
        if rule == "D_MINUS_P": return f["tap_drill"]
        if rule == "D_MINUS_HALF_P": return f["form_drill"]
        if rule == "REAM_PREDRILL":
            a = self.q1("SELECT (allowance_min_mm + allowance_max_mm)/2 AS a FROM ream_allowances WHERE material_scope='general' AND %s > dia_over_mm AND %s <= dia_upto_mm", D, D)
            return math.floor((D - float(a["a"])) * 10 + 1e-9) / 10
        if rule == "BORE_PREDRILL": return round(D - 2 * float(param), 1)
        if rule == "CLEARANCE_MEDIUM":
            r = self.q1("SELECT clearance_medium_mm FROM fastener_holes WHERE thread = %s", f["thread"]); return float(r["clearance_medium_mm"])
        if rule == "CBORE_DIA":
            r = self.q1("SELECT cbore_dia_mm FROM fastener_holes WHERE thread = %s", f["thread"]); return f.get("cbore_diameter") or float(r["cbore_dia_mm"])
        if rule == "CSK_DIA": return f.get("csk_diameter")
        if rule == "WIDTH_FRACTION": return round(float(param) * f["width"], 2)
        if rule == "CORNER_RADIUS_LIMIT": return 2 * f["corner_radius"] * 0.8 if f.get("corner_radius") else None
        if rule == "CONCAVE_RADIUS_LIMIT": return 2 * f["min_concave_radius"] if f.get("min_concave_radius") else None
        if rule == "PARTOFF_WIDTH": return 2 if D <= 25 else 3 if D <= 50 else 4 if D <= 80 else 5
        return None   # ANY, SPOT_FOR_D, PITCH, WIDTH_LE, NOSE_RADIUS_LIMIT handled in tool search

    # ---------------- tool search -------------------------------------------------------------
    def candidates(self, ttype, size_rule, size, f, mat, op=None):
        base = """SELECT t.*, coalesce(s.rating, 'unrated') AS rating,
                         coalesce((SELECT sum(qty_available) FROM shop_tool_inventory i WHERE i.tool_code = t.tool_code AND i.shop_code = %s), 0) AS stock
                  FROM tools t LEFT JOIN tool_material_suitability s ON s.tool_code = t.tool_code AND s.iso_group = %s
                  WHERE t.tool_type = %s AND t.is_active AND coalesce(s.rating, 'unrated') <> 'not_recommended' """
        a = [self.shop, mat["iso_group"], ttype]
        D = f.get("D")
        if ttype.startswith("TAP"):
            base += " AND t.thread_designation = %s"; a.append(f["thread"])
        elif ttype == "THREAD_MILL":
            base += " AND t.tp_mm = %s AND t.min_thread_d_mm <= %s"; a += [f["P"], D]
        elif ttype == "THREAD_INSERT":
            base += " AND t.tp_mm = %s"; a.append(f["P"])
        elif ttype == "BORING_HEAD":
            base += " AND t.dc_mm <= %s AND t.dc_max_mm >= %s"; a += [size, size]
            if op == "BORE_FINISH":
                base += " AND t.hole_tol_capability IN ('H5','H6','H7')"
        elif ttype == "COUNTERBORE":
            base += " AND t.thread_designation = %s"; a.append(f["thread"])
        elif ttype == "SPOT_DRILL":
            pass
        elif ttype == "COUNTERSINK" and size_rule in ("CSK_DIA", "D"):
            base += " AND t.dc_mm >= %s"; a.append(size or D)
        elif ttype == "GROOVE_PART_INSERT" and size_rule == "WIDTH_LE" and f.get("width"):
            base += " AND t.cw_mm <= %s"; a.append(f["width"])
        elif ttype == "GROOVE_PART_INSERT" and size_rule == "PARTOFF_WIDTH":
            base += " AND t.cw_mm = %s"; a.append(size)
        elif ttype == "END_MILL_SQUARE" and size_rule == "D" and f["type"] != "SLOT":   # helical interpolation / counterbore: smaller than the hole
            base += " AND t.dc_mm BETWEEN %s AND %s"; a += [0.5 * size, 0.8 * size]
        elif ttype in ("END_MILL_SQUARE", "END_MILL_ROUGHING", "END_MILL_BALL", "END_MILL_CORNER_RADIUS") and size_rule in ("CORNER_RADIUS_LIMIT", "WIDTH_FRACTION", "CONCAVE_RADIUS_LIMIT") and size:
            base += " AND t.dc_mm <= %s"; a.append(size)
        elif ttype == "DRILL_INDEXABLE" and size is not None:
            base += " AND t.dc_mm <= %s AND t.dc_mm >= %s"; a += [size, size - 3]
        elif ttype == "END_MILL_SQUARE" and f["type"] == "SLOT" and size_rule == "D":
            base += " AND t.dc_mm = %s"; a.append(size)
        elif size is not None and (ttype.startswith("DRILL") or ttype == "REAMER"):
            if size_rule in ("REAM_PREDRILL", "BORE_PREDRILL"):
                # pre-drills: largest standard drill not bigger than the computed size (within 1 mm)
                base += " AND t.dc_mm <= %s AND t.dc_mm >= %s"; a += [size, size - 1.0]
            else:
                base += " AND t.dc_mm = %s"; a.append(size)
            depth = f.get("depth")
            if f.get("_has_deep_step") and op == "DRILL":
                depth = 2 * (size or 0)          # pilot hole only needs ~2xD
            if depth:
                base += " AND (t.lu_mm IS NULL OR t.lu_mm >= %s)"; a.append(depth)
        order = " ORDER BY (x.stock > 0) DESC, (x.origin = 'generic_standard') DESC, CASE x.rating WHEN 'first_choice' THEN 0 WHEN 'unrated' THEN 1 ELSE 2 END"
        if ttype == "SPOT_DRILL":
            order += ", abs(x.dc_mm - %s)"; a.append(min((D or 6) + 1, 12))
        elif "dc_mm <=" in base:
            order += ", x.dc_mm DESC"
        else:
            order += ", x.dc_mm NULLS LAST"
        return self.q("SELECT * FROM (" + base + ") x" + order + " LIMIT 5", *a)

    HOLDER_FOR_OP = {"TURN_ID_ROUGH": ["BORING_BAR"], "TURN_ID_FINISH": ["BORING_BAR"], "GROOVE_ID": ["GROOVE_HOLDER_INT"],
                     "THREAD_TURN_ID": ["THREAD_TURN_BAR_INT"], "THREAD_TURN_OD": ["THREAD_TURN_HOLDER_EXT"],
                     "GROOVE_OD": ["GROOVE_PART_HOLDER"], "PART_OFF": ["GROOVE_PART_HOLDER"],
                     "TURN_FACE": ["TURN_HOLDER_EXT"], "TURN_OD_ROUGH": ["TURN_HOLDER_EXT"], "TURN_OD_FINISH": ["TURN_HOLDER_EXT"]}

    def partner(self, tool, op=None, f=None):
        """inserts need a holder with the same insert_interface (and vice versa); ID work needs a bar that fits the bore."""
        if not tool["insert_interface"]:
            return None
        tt = self.q1("SELECT is_insert, is_holder FROM tool_types WHERE tool_type = %s", tool["tool_type"])
        if not (tt["is_insert"] or tt["is_holder"]):
            return None
        want = "is_holder" if tt["is_insert"] else "is_insert"
        sql = f"""SELECT t.tool_code, t.name,
                    coalesce((SELECT sum(qty_available) FROM shop_tool_inventory i WHERE i.tool_code = t.tool_code AND i.shop_code = %s), 0) AS stock
                  FROM tools t JOIN tool_types tt USING (tool_type)
                  WHERE tt.{want} AND t.insert_interface = %s"""
        a = [self.shop, tool["insert_interface"]]
        if tt["is_insert"] and op in self.HOLDER_FOR_OP:
            sql += " AND t.tool_type = ANY(%s)"; a.append(self.HOLDER_FOR_OP[op])
            if op in ("TURN_ID_ROUGH", "TURN_ID_FINISH", "GROOVE_ID", "THREAD_TURN_ID") and f and f.get("D"):
                bore = f.get("tap_drill") or f["D"]
                sql += " AND (t.min_bore_mm IS NULL OR t.min_bore_mm <= %s)"; a.append(bore)
            if op == "THREAD_TURN_ID" and f and f.get("D"):
                sql += " AND (t.min_thread_d_mm IS NULL OR t.min_thread_d_mm <= %s)"; a.append(f["D"])
        return self.q1(sql + " ORDER BY stock DESC, (t.origin='generic_standard') DESC, t.min_bore_mm DESC NULLS LAST LIMIT 1", *a)

    def machines_for(self, op):
        return [r["machine_code"] for r in self.q("""SELECT sm.machine_code FROM shop_machines sm JOIN machines m USING (machine_code)
                    JOIN machine_type_operations mto ON mto.machine_type = m.machine_type
                    WHERE sm.shop_code = %s AND sm.qty_available > 0 AND mto.operation = %s ORDER BY 1""", self.shop, op)]

    # ---------------- main ----------------------------------------------------------------------
    def resolve(self, feature, material_text, hrc=None):
        mat = self.material(material_text, hrc)
        if not mat:
            return {"error": f"material '{material_text}' not recognised - ask the user (verification gate)"}
        f = dict(feature)
        if f.get("thread"):
            th = self.q1("SELECT * FROM metric_threads WHERE designation = %s", f["thread"])
            if not th:
                return {"error": f"thread {f['thread']} not in metric_threads"}
            f.update(D=float(th["nominal_d_mm"]), P=float(th["pitch_mm"]), series=th["series"],
                     tap_drill=float(th["tap_drill_cut_mm"]), form_drill=float(th["tap_drill_form_mm"]))
        else:
            f["D"] = f.get("diameter") or f.get("width")
        rule = self.pick_rule(f, mat)
        out = {"feature": feature, "material": {k: mat.get(k) for k in ("material_code", "common_name", "iso_group", "vdi_group", "note")},
               "rule": {"rule_id": rule["rule_id"], "description": rule["description"]} if rule else None, "steps": []}
        if not rule:
            out["steps"].append({"status": "manual_review"}); return out
        steps = self.q("""SELECT ro.*, o.machine_kind, o.outsourced_by_default FROM rule_operations ro JOIN operation_types o USING (operation)
                             WHERE rule_id = %s ORDER BY seq""", rule["rule_id"])
        f["_has_deep_step"] = any(s["operation"] == "DRILL_DEEP" for s in steps)
        for st in steps:
            size = self.size(st["size_rule"], st["size_param"], f)
            step = {"seq": st["seq"], "operation": st["operation"], "optional": st["optional"], "size_rule": st["size_rule"],
                    "size_mm": size, "note": st["note"]}
            if st["operation"] == "MANUAL_REVIEW":
                step["status"] = "manual_review"; out["steps"].append(step); continue
            if st["outsourced_by_default"]:
                step["status"] = "outsource_operation"; out["steps"].append(step); continue
            types = [st["preferred_tool_type"]] if st["preferred_tool_type"] else \
                [r["tool_type"] for r in self.q("SELECT tool_type FROM operation_tool_types WHERE operation = %s ORDER BY preference", st["operation"])]
            best, best_score = None, -1
            for t in types:
                for c in self.candidates(t, st["size_rule"], size, f, mat, st["operation"]):
                    pt = self.partner(c, st["operation"], f)
                    needs_partner = c["insert_interface"] is not None and self.q1("SELECT is_insert FROM tool_types WHERE tool_type=%s", c["tool_type"])["is_insert"]
                    if needs_partner and pt is None:
                        continue                                  # insert with no holder that fits this job
                    score = (c["stock"] > 0) * 2 + (pt is None or pt["stock"] > 0)
                    if score > best_score:
                        best, best_score = c, score
                if best_score == 3:
                    break
            if not best:
                step.update(status="catalog_gap", tool_types_tried=types)
            else:
                partner = self.partner(best, st["operation"], f)
                in_stock = best["stock"] > 0 and (partner is None or partner["stock"] > 0)
                step.update(tool_code=best["tool_code"], tool_name=best["name"], suitability=best["rating"],
                            partner=partner and {"tool_code": partner["tool_code"], "in_stock": partner["stock"] > 0},
                            status="available" if in_stock else "purchase_required")
            step["machines"] = self.machines_for(st["operation"])
            if not step["machines"] and step.get("status") not in ("catalog_gap",):
                step["status"] = "outsource_operation"; step["reason"] = "no machine in the shop can do this operation"
            out["steps"].append(step)
        return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True); ap.add_argument("--shop", default="DEMO-BLR-01")
    ap.add_argument("--material", required=True); ap.add_argument("--hrc", type=float)
    ap.add_argument("--feature", required=True, help="JSON, e.g. '{\"type\":\"HOLE\",\"diameter\":10,\"depth\":20,\"it_grade\":7}'")
    a = ap.parse_args()
    with psycopg.connect(a.dsn) as conn:
        print(json.dumps(Resolver(conn, a.shop).resolve(json.loads(a.feature), a.material, a.hrc), indent=2, default=float))
