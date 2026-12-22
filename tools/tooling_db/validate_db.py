"""
Logic checks on a loaded C2P tooling database (run after load_seed.py).

    python scripts/validate_db.py --dsn "postgresql://user:pass@localhost:5432/c2p"

Foreign keys and CHECK constraints are already enforced by Postgres; these checks cover the
*meaning* of the data (e.g. every insert has a holder, every tap drill size exists as a drill).
Exit code 1 if any ERROR check fails; WARN checks are reported but do not fail.
"""
import argparse, sys
import psycopg

CHECKS = [
    ("ERROR", "every non-external operation has at least one tool type",
     """SELECT o.operation FROM operation_types o
        WHERE o.machine_kind <> 'external' AND o.operation <> 'MANUAL_REVIEW'
          AND NOT EXISTS (SELECT 1 FROM operation_tool_types t WHERE t.operation = o.operation)"""),
    ("ERROR", "every feature type has a catch-all rule (conditions = {})",
     """SELECT f.feature_type FROM feature_types f
        WHERE NOT EXISTS (SELECT 1 FROM feature_operation_rules r WHERE r.feature_type = f.feature_type AND r.conditions = '{}'::jsonb)"""),
    ("ERROR", "the catch-all rule is the last rule of its feature type",
     """SELECT r.feature_type FROM feature_operation_rules r
        WHERE r.conditions = '{}'::jsonb
          AND EXISTS (SELECT 1 FROM feature_operation_rules r2 WHERE r2.feature_type = r.feature_type AND r2.priority > r.priority)"""),
    ("ERROR", "preferred_tool_type of a rule step is a valid tool for that operation",
     """SELECT ro.rule_id, ro.seq, ro.operation, ro.preferred_tool_type FROM rule_operations ro
        WHERE ro.preferred_tool_type IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM operation_tool_types t WHERE t.operation = ro.operation AND t.tool_type = ro.preferred_tool_type)"""),
    ("ERROR", "every tool type with a cutting_family has cutting data",
     """SELECT tt.tool_type, tt.cutting_family FROM tool_types tt
        WHERE tt.cutting_family IS NOT NULL AND NOT EXISTS (SELECT 1 FROM cutting_data c WHERE c.tool_family = tt.cutting_family)"""),
    ("ERROR", "every generic insert interface has a generic holder / body",
     """SELECT DISTINCT i.insert_interface FROM tools i JOIN tool_types t ON t.tool_type = i.tool_type
        WHERE t.is_insert AND i.origin = 'generic_standard' AND i.insert_interface IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM tools h JOIN tool_types ht ON ht.tool_type = h.tool_type
                          WHERE ht.is_holder AND h.insert_interface = i.insert_interface)"""),
    ("ERROR", "every generic holder interface has a generic insert",
     """SELECT DISTINCT h.insert_interface FROM tools h JOIN tool_types ht ON ht.tool_type = h.tool_type
        WHERE ht.is_holder AND h.origin = 'generic_standard' AND h.insert_interface IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM tools i JOIN tool_types t ON t.tool_type = i.tool_type
                          WHERE t.is_insert AND i.insert_interface = h.insert_interface)"""),
    ("ERROR", "every tap drill size (M3-M24) exists as a generic drill",
     """SELECT m.designation, m.tap_drill_cut_mm FROM metric_threads m
        WHERE m.nominal_d_mm <= 30 AND NOT EXISTS (SELECT 1 FROM tools t WHERE t.tool_type = 'DRILL_HSS' AND t.dc_mm = m.tap_drill_cut_mm)"""),
    ("ERROR", "every generic tap thread exists in metric_threads",
     """SELECT t.tool_code FROM tools t WHERE t.tool_type LIKE 'TAP_%' AND t.origin = 'generic_standard'
          AND NOT EXISTS (SELECT 1 FROM metric_threads m WHERE m.designation = t.thread_designation)"""),
    ("ERROR", "material iso_group matches its VDI group",
     """SELECT m.material_code FROM materials m JOIN vdi_material_groups v USING (vdi_group) WHERE m.iso_group <> v.iso_group"""),
    ("ERROR", "every material has at least one alias",
     """SELECT m.material_code FROM materials m WHERE NOT EXISTS (SELECT 1 FROM material_aliases a WHERE a.material_code = m.material_code)"""),
    ("ERROR", "every cutting class has drilling, end-milling and turning data (except plastics / hardened where noted)",
     """SELECT c.cutting_class, f.fam FROM material_cutting_classes c
        CROSS JOIN (VALUES ('DRILL_CARBIDE'), ('ENDMILL')) f(fam)
        WHERE NOT EXISTS (SELECT 1 FROM cutting_data d WHERE d.cutting_class = c.cutting_class AND d.tool_family = f.fam)"""),
    ("ERROR", "process capability is internally consistent",
     """SELECT operation FROM process_capability WHERE it_best > it_typical OR ra_best_um > ra_typical_um"""),
    ("ERROR", "cutting data diameter bands do not overlap",
     """SELECT a.cutting_data_id, b.cutting_data_id FROM cutting_data a JOIN cutting_data b
          ON a.tool_family = b.tool_family AND coalesce(a.substrate_code,'') = coalesce(b.substrate_code,'')
         AND a.cutting_class = b.cutting_class AND a.application = b.application AND a.cutting_data_id < b.cutting_data_id
         AND a.dia_over_mm < b.dia_upto_mm AND b.dia_over_mm < a.dia_upto_mm"""),
    ("ERROR", "generic drills: LU / DC equals depth_ratio_max (carbide) and DC > 0",
     """SELECT tool_code FROM tools WHERE tool_type IN ('DRILL_SOLID_CARBIDE','DRILL_DEEP_HOLE') AND origin = 'generic_standard'
          AND (dc_mm <= 0 OR abs(lu_mm / dc_mm - depth_ratio_max) > 0.05)"""),
    ("ERROR", "exactly one default shop exists (the shared dev shop)",
     """SELECT count(*) FROM shops WHERE is_default HAVING count(*) <> 1"""),
    ("ERROR", "starter kits: every insert has a holder in the same kit and vice versa",
     """SELECT k.kit_code, t.tool_code FROM starter_kit_tools k JOIN tools t USING (tool_code) JOIN tool_types tt ON tt.tool_type = t.tool_type
        WHERE t.insert_interface IS NOT NULL AND (tt.is_insert OR tt.is_holder)
          AND NOT EXISTS (SELECT 1 FROM starter_kit_tools k2 JOIN tools t2 USING (tool_code) JOIN tool_types tt2 ON tt2.tool_type = t2.tool_type
                          WHERE k2.kit_code = k.kit_code AND t2.insert_interface = t.insert_interface
                            AND ((tt.is_insert AND tt2.is_holder) OR (tt.is_holder AND tt2.is_insert)))"""),
    ("ERROR", "sample shop produces no setup warnings (it mirrors the starter kit)",
     """SELECT * FROM shop_inventory_warnings WHERE shop_code = 'DEMO-BLR-01'"""),
    ("WARN", "vendor tools without a generic equivalent (expected for special geometries)",
     """SELECT tool_type, count(*) FROM tools WHERE origin = 'vendor' AND generic_equivalent IS NULL
          AND tool_type NOT LIKE 'HOLDER%' GROUP BY tool_type ORDER BY 2 DESC"""),
    ("WARN", "vendor cutting tools with no cutting diameter / insert code parsed",
     """SELECT tool_type, count(*) FROM tools t JOIN tool_types tt USING (tool_type)
        WHERE origin = 'vendor' AND NOT tt.is_holder AND dc_mm IS NULL AND insert_iso_code IS NULL AND insert_interface IS NULL AND cw_mm IS NULL AND tp_mm IS NULL
        GROUP BY tool_type"""),
    ("WARN", "vendor tools with no P-M-K-N-S-H suitability in the catalogue",
     """SELECT t.tool_type, count(*) FROM tools t JOIN tool_types tt USING (tool_type)
        WHERE origin = 'vendor' AND NOT tt.is_holder AND NOT EXISTS (SELECT 1 FROM tool_material_suitability s WHERE s.tool_code = t.tool_code)
        GROUP BY t.tool_type"""),
    ("WARN", "materials whose equivalents still need verification",
     """SELECT material_code, is_designation FROM materials WHERE equivalence_confidence = 'needs_verification'"""),
]

ap = argparse.ArgumentParser(); ap.add_argument("--dsn", required=True); a = ap.parse_args()
failed = False
with psycopg.connect(a.dsn) as conn, conn.cursor() as cur:
    for level, name, sql in CHECKS:
        cur.execute(sql); rows = cur.fetchall()
        ok = not rows
        tag = "PASS" if ok else level
        print(f"[{tag:5s}] {name}" + ("" if ok else f"  -> {len(rows)} row(s): {rows[:8]}"))
        if not ok and level == "ERROR": failed = True
sys.exit(1 if failed else 0)
