"""
The Part model page's lookups and its one editing lookup. They read one part model, the
verification snapshot it was built from, the stock catalogue and the tooling vocabulary,
all loaded before the message; nothing here touches the database.

A proposal is tried on a copy with the same function a hand edit uses (apply_part_patch),
so the server's rules hold. A feature is named by its id and a drawing value by its item id
(d4), never by a list index.
"""

import json
import re
from dataclasses import dataclass, field
from typing import get_args

from app.core.config import settings
from app.core.errors import AppError
from app.schemas.assistant import PartProposal, ProposedChange
from app.schemas.part_model import (
    FEATURE_TYPE_NAMES,
    FEATURE_TYPES,
    OPTIONAL_PARAMS,
    PARAM_NAMES,
    REQUIRED_PARAMS,
    Face,
    Feature,
    GateIssue,
    PartFeatures,
    Stock,
)
from app.schemas.verification import PatchOperation
from app.services.assistant.core import Fact, Found, Lookup
from app.services.drawing_assistant.propose import Shown
from app.services.drawing_assistant.terms import EXPLAIN_TERM
from app.services.drawing_assistant.verification import item_line, items_of
from app.services.part_model.gate import gate_issues, overlap_warnings
from app.services.part_model.patching import apply_part_patch
from app.services.part_model.stock import is_round_part, stock_fits, suggest_stock

LISTED = 40
STOCK_SIZES = 8
REF = re.compile(r"\b([a-z_]+\[\d+\])")
LENGTHS = {"diameter", "depth", "length", "width", "size", "max_diameter", "corner_radius",
           "min_concave_radius", "hole_diameter", "cbore_diameter", "cbore_depth",
           "hole_depth", "csk_diameter", "flatness", "position_tol"}  # fmt: skip
TEXT_FIELDS = {"thread_designation", "thread_class", "face", "note", "material_code",
               "turning_axis", "type", "from_end", "view"}  # fmt: skip
ACTIONS = ("set", "clear", "add_feature", "remove_feature", "set_stock", "suggested_stock",
           "set_aside", "use_again")  # fmt: skip


@dataclass(frozen=True)
class PartData:
    """Everything a message about one part model may look at."""

    features_json: dict
    stock_json: dict | None
    version: int
    revision: int
    confirmed: bool
    verification_version: int
    verified: dict  # the snapshot the model was built from
    latest_verification: int | None  # confirmed and not reopened; None: being edited
    rejected: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    materials: list[dict] = field(default_factory=list)
    catalog: list = field(default_factory=list)

    @property
    def part(self) -> PartFeatures:
        return PartFeatures.model_validate(self.features_json)

    @property
    def stock(self) -> Stock | None:
        return Stock.model_validate(self.stock_json) if self.stock_json else None


def _refs(verified: dict) -> dict[str, object]:
    """ "dimensions[3]" -> the item, named by its id."""
    counts: dict[str, int] = {}
    out = {}
    for item in items_of(verified):
        i = counts.get(item.section, 0)
        counts[item.section] = i + 1
        out[f"{item.section}[{i}]"] = item
    return out


def known_ids(data: PartData) -> set[str]:
    return {f["id"] for f in data.features_json.get("features", [])} | {
        i.key for i in items_of(data.verified)
    }


def _g(x: float) -> str:
    return f"{round(x, 4):g}"


def _shown(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return _g(value)
    if isinstance(value, dict):
        kept = {k: v for k, v in value.items()
                if v not in (None, [], "") and k not in ("unit", "basis", "formula",
                                                         "extent_formula", "origin",
                                                         "user_edited", "tolerances",
                                                         "surface_finishes", "catalog_id")}  # fmt: skip
        return "; ".join(f"{k.replace('_', ' ')} {_shown(v)}" for k, v in kept.items())
    if isinstance(value, list):
        return ", ".join(_shown(v) or "" for v in value) or "none"
    return str(value)


def _param(name: str, value) -> str:
    unit = " mm" if name in LENGTHS else " degrees" if name in ("angle", "csk_angle") else (
        " µm" if name in ("ra", "floor_ra") else ""
    )  # fmt: skip
    return f"{name.replace('_', ' ')} {_shown(value)}{unit}"


def feature_line(f: Feature) -> str:
    params = [_param(k, v) for k, v in f.params.model_dump().items() if v is not None]
    where = f"face {f.location.face}"
    if (at := f.location.axial_position) is not None:
        where += f", {_g(at.distance_mm)} mm from the {at.from_end} end"
    many = f"; quantity {f.quantity}" if f.quantity > 1 else ""
    return (
        f"{f.id} ({FEATURE_TYPE_NAMES[f.type]}, type {f.type}): "
        f"{'; '.join(params) or 'no sizes'}; {where}{many}."
    )


def _size(stock: Stock) -> str:
    d = stock.dimensions
    if stock.shape == "round_bar":
        return f"round bar, diameter {_g(d.diameter)} mm, length {_g(d.length)} mm"
    return f"{stock.shape}, {_g(d.x)} x {_g(d.y)} x {_g(d.z)} mm"


def _named(issue: GateIssue, refs: dict) -> str:
    """A gate message with the drawing values named by their ids."""
    return REF.sub(lambda m: refs[m[1]].key if m[1] in refs else m[1], issue.message)


def _suggestion(data: PartData, part: PartFeatures, allowance: float | None):
    return suggest_stock(
        part.bounding_box,
        part.material.material_code,
        data.catalog,
        settings.STOCK_ALLOWANCE_PER_SIDE_MM if allowance is None else allowance,
        round_part=is_round_part(part.features),
    )


def _state(data: PartData) -> list[Fact]:
    out = [Fact(
        f"Part model version {data.version} is "
        + ("confirmed and read-only; a change needs \"Generate new version\", which starts "
           "again from the drawing and does not keep hand edits." if data.confirmed
           else "a draft.")
        + f" It was built from verified version {data.verification_version}."
    )]  # fmt: skip
    if data.latest_verification is None:
        out.append(Fact("The drawing's verification is being edited: it is not confirmed now."))
    elif data.latest_verification != data.verification_version:
        out.append(Fact(
            f"The verification now has version {data.latest_verification}, newer than the one "
            "this part model was built from."
        ))  # fmt: skip
    return out


def done_by_hand(data: PartData) -> list[str]:
    """What a newly generated version would not keep. Names only: no sizes."""
    part, stock, refs = data.part, data.stock, _refs(data.verified)
    edited = [f.id for f in part.features if f.origin == "user" or f.user_edited]
    if stock and stock.source == "user":
        edited.append("the stock")
    return edited + [f"set-aside {refs[a.ref].key}" for a in part.set_aside if a.ref in refs]


def part_model_lookups(data: PartData) -> list[Lookup]:
    part, stock = data.part, data.stock
    refs = _refs(data.verified)
    issues = gate_issues(part, stock)
    by_id = {f.id: f for f in part.features}

    async def overview(args: dict) -> Found:
        facts = _state(data)
        material = part.material.material_code
        facts.append(Fact(f"Material: {material or 'not set'}"
                          + (f' (drawing text "{part.material.raw_text}")'
                             if part.material.raw_text else "") + "."))  # fmt: skip
        box = part.bounding_box
        facts.append(Fact(f"Overall size of the finished part: {_g(box.x)} x {_g(box.y)} x "
                          f"{_g(box.z)} mm." if box else "Overall size of the part: not set."))  # fmt: skip
        facts.append(Fact(f"Stock: {_size(stock)}." if stock else "Stock: not set."))
        facts.append(Fact("Features: " + (", ".join(
            f"{f.id} {FEATURE_TYPE_NAMES[f.type]}" for f in part.features) or "none") + "."))  # fmt: skip
        if not data.confirmed:
            facts.append(Fact(f"Problems that block confirming: {len(issues)}."))
        facts += [Fact(f"Generation note: {n}") for n in data.notes]
        facts += [Fact(f"Generation left out a {r.get('feature', {}).get('type', 'feature')}: "
                       + "; ".join(r.get("reasons", []))) for r in data.rejected]  # fmt: skip
        return Found(facts)

    async def blockers(args: dict) -> Found:
        facts = _state(data)
        if not data.confirmed:
            facts += [Fact(f"Blocks confirming{f' ({i.feature_id})' if i.feature_id else ''}: "
                           f"{_named(i, refs)}", i.feature_id) for i in issues]  # fmt: skip
            if not issues:
                facts.append(Fact("Nothing blocks confirming."))
        facts += [Fact(f"Warning, does not block: {_named(w, refs)}", w.feature_id)
                  for w in overlap_warnings(part)]  # fmt: skip
        return Found(facts)

    async def find_features(args: dict) -> Found:
        words = str(args.get("contains") or "").strip().lower()
        found = [f for f in part.features if not words or words in feature_line(f).lower()]
        if not found:
            return Found([Fact("No feature of this part model matches.")])
        return Found([Fact(feature_line(f), f.id) for f in found[:LISTED]])

    async def get_feature(args: dict) -> Found:
        wanted = str(args.get("feature_id") or "").strip().upper()
        f = by_id.get(wanted)
        if f is None:
            raise AppError(404, "FEATURE_NOT_FOUND",
                           f"This part model has no feature {wanted[:20]}.")  # fmt: skip
        facts = [Fact(feature_line(f), f.id)]
        need = [p for p in REQUIRED_PARAMS[f.type] if getattr(f.params, p) is None]
        if need:
            facts.append(Fact(f"Not given for {f.id} but needed: {', '.join(need)}.", f.id))
        how = "added by hand" if f.origin == "user" else (
            "generated, then changed by hand" if f.user_edited else "generated from the drawing"
        )  # fmt: skip
        facts.append(Fact(f"{f.id} was {how}; confidence {f.confidence}.", f.id))
        for t in f.tolerances:
            facts.append(Fact(f'Tolerance of {f.id}: drawing text "{t.text}"'
                              + (f", upper {_g(t.upper_mm)} mm, lower {_g(t.lower_mm)} mm"
                                 if t.upper_mm is not None and t.lower_mm is not None else "")
                              + ".", f.id))  # fmt: skip
        facts += [Fact(f'Surface finish of {f.id}: {s.parameter} {_shown(s.value)} '
                       f'(drawing text "{s.text}").', f.id) for s in f.surface_finishes]  # fmt: skip
        for ref in [*f.source_refs, *f.location.position_refs]:
            if ref in refs:
                facts.append(Fact(f"Drawing value behind {f.id}: {item_line(refs[ref])}", f.id))
        facts += [Fact(f"Problem on {f.id}: {_named(i, refs)}", f.id)
                  for i in issues if i.feature_id == f.id]  # fmt: skip
        return Found(facts)

    async def drawing_values(args: dict) -> Found:
        words = str(args.get("contains") or "").strip().lower()
        unused = bool(args.get("unused_only"))
        used_by: dict[str, list[str]] = {}
        for f in part.features:
            for ref in [*f.source_refs, *f.location.position_refs]:
                used_by.setdefault(ref, []).append(f.id)
        aside = {a.ref: a.reason for a in part.set_aside}
        facts = []
        for ref, item in refs.items():
            if unused and ref not in part.unassigned_facts:
                continue
            line = item_line(item)
            if words and words not in line.lower():
                continue
            if ref in used_by:
                line += f" Used by {', '.join(used_by[ref])}."
            elif ref in aside:
                line += f' Set aside: "{aside[ref]}".'
            elif ref in part.unassigned_required:
                line += " Not used by any feature; it must be used or set aside."
            facts.append(Fact(line, item.key))
        total = len(facts)
        if total > LISTED:
            facts = facts[:LISTED] + [Fact(f"{total - LISTED} more values match and are not "
                                           "listed; search for a word to narrow it.")]  # fmt: skip
        facts = facts or [Fact("No drawing value matches.")]
        # asked about a wrong drawing value, the model must not have to remember hand_edits.
        # Ids only: the sizes would make the asked-about number belong to two items
        edited = done_by_hand(data)
        facts.append(Fact("Done by hand, which a newly generated version would not keep: "
                          f"{', '.join(edited)}." if edited else
                          "The record shows nothing changed by hand."))  # fmt: skip
        return Found(facts)

    async def stock_info(args: dict) -> Found:
        facts = [Fact(f"Current stock: {_size(stock)}, material {stock.material_code}, "
                      f"{'entered or changed by hand' if stock.source == 'user' else 'suggested'}."
                      if stock else "Current stock: not set.")]  # fmt: skip
        s = _suggestion(data, part, None)
        allowance = _g(settings.STOCK_ALLOWANCE_PER_SIDE_MM)
        facts.append(Fact(f"Suggested from the catalogue with {allowance} mm extra per side: "
                          f"{_size(s.stock)}." if s.stock else
                          f"No stock can be suggested: {s.reason}"))  # fmt: skip
        material, box = part.material.material_code, part.bounding_box
        if material and box:
            fits = []
            for row in data.catalog:
                if row.material_code != material or not row.available:
                    continue
                candidate = Stock(shape=row.shape, dimensions=row.dimensions,
                                  material_code=material, source="user")  # fmt: skip
                try:
                    if stock_fits(box, candidate, round_part=is_round_part(part.features)):
                        fits.append(candidate)
                except ValueError:  # a round part whose turning axis is unclear
                    break
            facts += [Fact(f"Catalogue size that fits: {_size(c)}.") for c in fits[:STOCK_SIZES]]
        return Found(facts)

    async def feature_types(args: dict) -> Found:
        wanted = str(args.get("type") or "").strip().upper()
        codes = [wanted] if wanted in FEATURE_TYPES else list(FEATURE_TYPES)
        facts = [Fact(f"Type {c} ({FEATURE_TYPE_NAMES[c]}): needs "
                      f"{', '.join(REQUIRED_PARAMS[c]) or 'nothing'}; may have "
                      f"{', '.join(OPTIONAL_PARAMS[c]) or 'nothing'}.") for c in codes]  # fmt: skip
        facts.append(Fact(f"Faces: {', '.join(get_args(Face))}."))
        facts.append(Fact("Materials: " + ", ".join(
            f"{m['material_code']} ({m['common_name']})" for m in data.materials) + "."))  # fmt: skip
        return Found(facts)

    async def hand_edits(args: dict) -> Found:
        facts = [Fact(f"Added by hand: {feature_line(f)}", f.id)
                 for f in part.features if f.origin == "user"]  # fmt: skip
        facts += [Fact(f"Changed by hand: {feature_line(f)}", f.id)
                  for f in part.features if f.origin != "user" and f.user_edited]  # fmt: skip
        if stock and stock.source == "user":
            facts.append(Fact(f"Stock entered or changed by hand: {_size(stock)}."))
        facts += [Fact(f'Set aside: {refs[a.ref].key if a.ref in refs else a.ref}, "{a.reason}".')
                  for a in part.set_aside]  # fmt: skip
        return Found(facts or [Fact("The record shows no features, stock or set-aside values "
                                    "changed by hand.")])  # fmt: skip

    none = {"type": "object", "properties": {}}
    text = {"type": "string"}
    return [
        Lookup("overview", "The part model: version, draft or confirmed, material, part size, "
               "stock, the list of features, generation notes and rejected features.",
               none, overview, lambda a: "the overview"),
        Lookup("blockers", "What blocks confirming the part model, and warnings.", none,
               blockers, lambda a: "what blocks confirming"),
        Lookup("find_features", "The features, all or those containing a word, with sizes and "
               "location.", {"type": "object", "properties": {"contains": text}},
               find_features, lambda a: a.get("contains") or "the features"),
        Lookup("get_feature", "One feature by its id (e.g. F2): sizes, tolerances, the drawing "
               "values behind it and its problems.",
               {"type": "object", "properties": {"feature_id": text},
                "required": ["feature_id"]},
               get_feature, lambda a: str(a.get("feature_id", ""))[:20]),
        Lookup("drawing_values", "The verified values of the drawing (units as on the drawing) "
               "and which feature uses each; unused_only for those no feature uses.",
               {"type": "object", "properties": {"contains": text,
                                                 "unused_only": {"type": "boolean"}}},
               drawing_values, lambda a: "drawing values"),
        Lookup("stock", "The current stock, what the catalogue suggests and other sizes that "
               "fit.", none, stock_info, lambda a: "stock"),
        Lookup("feature_types", "The feature types with their size fields, the faces and the "
               "material codes.", {"type": "object", "properties": {"type": text}},
               feature_types, lambda a: "feature types"),
        Lookup("hand_edits", "What was added or changed by hand in this part model, which a "
               "newly generated version would not keep.", none, hand_edits,
               lambda a: "your hand edits"),
        EXPLAIN_TERM,
    ]  # fmt: skip


# ── proposals ────────────────────────────────────────────────────────────────
class Refused(Exception):
    pass


def _value(name: str, raw):
    if raw is None:
        raise Refused(f"What should {name.replace('_', ' ')} be?")
    if not isinstance(raw, str):
        return raw
    if name in TEXT_FIELDS:
        return raw
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _object(raw, what: str) -> dict:
    value = _value("value", raw)
    if not isinstance(value, dict):
        raise Refused(f"{what} is given as a JSON object in value.")
    return value


class _Draft:
    """Turns changes into patch operations, tracking how earlier ones move list items."""

    def __init__(self, data: PartData) -> None:
        part = data.features_json
        self.refs = _refs(data.verified)
        self.by_id = {item.key.lower(): ref for ref, item in self.refs.items()}
        self.features = [dict(f) for f in part.get("features", [])]
        self.aside = [a["ref"] for a in part.get("set_aside", [])]
        self.box = part.get("bounding_box")
        self.stock = data.stock_json
        self.ops: list[PatchOperation] = []
        self.labels: list[ProposedChange] = []

    def _ref(self, item_id) -> str:
        ref = self.by_id.get(str(item_id or "").strip().lower())
        if ref is None:
            raise Refused(f"There is no drawing value {str(item_id)[:40]} in the verified data.")
        return ref

    def _index(self, target: str) -> int:
        for i, f in enumerate(self.features):
            if f.get("id") == target.upper():
                return i
        raise Refused(f"This part model has no feature {target[:20]}.")

    def _add(self, op: str, path: str, label: str, before, after, key=None, value=None):
        fields = {"op": op, "path": path}
        if op != "remove":
            fields["value"] = value
        self.ops.append(PatchOperation(**fields))
        self.labels.append(ProposedChange(label=label, before=_shown(before),
                                          after=_shown(after), key=key))  # fmt: skip

    def change(self, c: dict) -> None:
        action = c.get("action")
        target = str(c.get("target") or "").strip()
        name = str(c.get("field") or "").strip()
        if action in ("set", "clear"):
            self._set(target, name, None if action == "clear" else c.get("value"),
                      clearing=action == "clear")  # fmt: skip
        elif action == "add_feature":
            feature = _object(c.get("value"), "A new feature")
            feature = {k: v for k, v in feature.items() if k not in ("id", "origin")}
            feature.setdefault("location", {"face": "unknown"})
            feature.setdefault("confidence", "high")
            feature["source_refs"] = [self._ref(i) for i in feature.get("source_refs", [])]
            self._add("add", "/features/-", "new feature", None, feature, value=feature)
            self.features.append({})
        elif action == "remove_feature":
            i = self._index(target)
            f = self.features.pop(i)
            self._add("remove", f"/features/{i}", f"{f.get('id')} (whole feature)", f, None,
                      key=f.get("id"))  # fmt: skip
        elif action == "set_stock":
            stock = {**_object(c.get("value"), "Stock"), "source": "user"}
            self._add("add", "/stock", "stock", self.stock, stock, key="stock", value=stock)
            self.stock = stock
        elif action == "set_aside":
            ref = self._ref(target)
            reason = str(c.get("value") or "").strip()
            if not reason:
                raise Refused("Why should it be set aside? A reason is needed.")
            self._add("add", "/set_aside/-", f"set aside {target}", None, reason,
                      value={"ref": ref, "reason": reason})  # fmt: skip
            self.aside.append(ref)
        elif action == "use_again":
            ref = self._ref(target)
            if ref not in self.aside:
                raise Refused(f"{target} is not set aside.")
            i = self.aside.index(ref)
            self._add("remove", f"/set_aside/{i}", f"{target} no longer set aside",
                      "set aside", None)  # fmt: skip
            self.aside.pop(i)
        else:
            raise Refused(f"action must be one of {', '.join(ACTIONS)}")

    def _set(self, target: str, name: str, raw, *, clearing: bool) -> None:
        if not name:
            raise Refused("Which field should change?")
        leaf = name.split(".")[-1]
        value = None if clearing else _value(leaf, raw)
        if target.lower() == "material":
            self._add("add", "/material/material_code", "material", None, value,
                      key="material", value=value)  # fmt: skip
        elif target.lower() in ("bounding_box", "part size"):
            if leaf not in ("x", "y", "z", "turning_axis"):
                raise Refused("The part size has x, y, z and turning_axis.")
            if self.box is None:
                raise Refused("The part size is not set yet: enter x, y and z on the page.")
            self._add("add", f"/bounding_box/{leaf}", f"part size {leaf}", self.box.get(leaf),
                      value, key="bounding_box", value=value)  # fmt: skip
        elif target.lower() == "stock":
            if self.stock is None:
                raise Refused("There is no stock yet: use set_stock with the whole stock.")
            node, path = self.stock, name.split(".")
            if path[0] in ("x", "y", "z", "diameter", "length"):
                path = ["dimensions", path[0]]
            for part_name in path[:-1]:
                node = node.get(part_name) or {}
            self._add("add", "/stock/" + "/".join(path), f"stock {leaf}", node.get(path[-1]),
                      value, key="stock", value=value)  # fmt: skip
        else:
            self._set_feature(target, name, leaf, value)

    def _set_feature(self, target: str, name: str, leaf: str, value) -> None:
        i = self._index(target)
        f = self.features[i]
        if leaf in PARAM_NAMES:
            path = ["params", leaf]
        elif leaf in ("face", "note", "face_acknowledged", "axial_position"):
            path = ["location", leaf]
        elif leaf in ("from_end", "distance_mm"):
            path = ["location", "axial_position", leaf]
        elif leaf in ("type", "quantity"):
            path = [leaf]
        else:
            raise Refused(f"A feature has no editable field {name[:40]}.")
        node = f
        for part_name in path[:-1]:
            node = node.get(part_name)
            if node is None:
                raise Refused(f"{f['id']} has no position yet: set axial_position with both "
                              "from_end and distance_mm.")  # fmt: skip
        self._add("add", f"/features/{i}/" + "/".join(path),
                  f"{f['id']} \u00b7 {leaf.replace('_', ' ')}", node.get(path[-1]), value,
                  key=f["id"], value=value)  # fmt: skip


def _problems(part: PartFeatures, stock: Stock | None, refs: dict) -> list[str]:
    return [f"{i.feature_id + ': ' if i.feature_id else ''}{_named(i, refs)}"
            for i in gate_issues(part, stock)]  # fmt: skip


def propose_lookup(data: PartData) -> Lookup:
    """A second call adds to the first one's changes, so a message has one proposal."""
    asked: list[dict] = []

    def proposal(operations, rows, lines, allowance=None) -> Found:
        facts = [Fact(f"Proposed, not saved: {r.label}: from {r.before or 'nothing'} to "
                      f"{r.after or 'removed'}.") for r in rows]  # fmt: skip
        facts += [Fact(line) for line in lines]
        out = PartProposal(operations=operations, changes=rows, based_on_revision=data.revision,
                           version=data.version, suggested_stock_allowance=allowance)  # fmt: skip
        return Found(facts, payload=Shown(out, lines))

    def outcome_lines(count: int, part, stock) -> list[str]:
        refs = _refs(data.verified)
        before, after = _problems(data.part, data.stock, refs), _problems(part, stock, refs)
        lines = [f"Proposed {count} change{'s' if count > 1 else ''}. Nothing changes until "
                 "you accept.",
                 f"After accepting, {len(after)} problem(s) would block confirming (now "
                 f"{len(before)})."]  # fmt: skip
        return lines + [f"New problem it would cause: {p}" for p in after if p not in before]

    async def propose(args: dict) -> Found:
        if data.confirmed:
            raise AppError(409, "CONFIRMED", "This part model is confirmed and read-only, so "
                           'nothing can be proposed. "Generate new version" starts a new draft '
                           "from the drawing; it does not keep hand edits.")  # fmt: skip
        changes = args.get("changes")
        if not isinstance(changes, list) or not changes:
            return Found(error="changes must be a list with at least one change")
        changes = [c for c in changes if isinstance(c, dict)]
        if any(c.get("action") == "suggested_stock" for c in changes):
            if len(changes) > 1 or asked:
                return Found(error="The suggested stock is its own proposal: propose the other "
                             "changes first, then ask for stock after accepting them.")  # fmt: skip
            raw = changes[0].get("value")
            try:
                allowance = None if raw in (None, "") else float(raw)
            except (TypeError, ValueError):
                return Found(error="The extra per side is a number of mm.")
            if allowance is not None and not 0 <= allowance <= 50:
                return Found(error="The extra per side is between 0 and 50 mm.")
            s = _suggestion(data, data.part, allowance)
            if s.stock is None:
                return Found(error=f"No stock can be suggested: {s.reason}")
            row = ProposedChange(label="stock",
                                 before=_size(data.stock) if data.stock else None,
                                 after=_size(s.stock), key="stock")  # fmt: skip
            used = settings.STOCK_ALLOWANCE_PER_SIDE_MM if allowance is None else allowance
            return proposal([], [row], outcome_lines(1, data.part, s.stock), used)
        draft = _Draft(data)
        try:
            for c in asked + changes:
                draft.change(c)
            part, stock = apply_part_patch(
                data.features_json, data.stock_json, draft.ops, verified=data.verified,
                material_codes={m["material_code"] for m in data.materials},
            )  # fmt: skip
        except Refused as exc:
            return Found(error=str(exc))
        except AppError as exc:
            problems = "; ".join(f"{e['path']}: {e['problem']}"
                                 for e in (exc.details or {}).get("errors", [])[:3])  # fmt: skip
            return Found(error=f"That change is not valid ({problems or exc.message}).")
        same = part.model_dump(mode="json") == data.part.model_dump(mode="json")
        if same and (stock and stock.model_dump(mode="json")) == (
            data.stock and data.stock.model_dump(mode="json")
        ):
            return Found(error="That would not change anything.")
        asked.extend(changes)
        return proposal(draft.ops, draft.labels, outcome_lines(len(draft.labels), part, stock))

    return Lookup(
        "propose_changes",
        "Propose changes to the part model for the user to accept (nothing is saved). Put "
        "every change in one call. set / clear: target is a feature id, 'material' (field "
        "material_code), 'bounding_box' (x, y, z, turning_axis) or 'stock' (x, y, z, "
        "diameter, length, shape_acknowledged); a feature field is a size name, face, note, "
        "quantity, type or axial_position. add_feature: value is a JSON object {type, params, "
        "location: {face}, quantity, source_refs: [drawing value ids]}. remove_feature: "
        "target. set_stock: value is {shape, dimensions, material_code}. suggested_stock: the "
        "catalogue's suggestion (value: extra mm per side, optional). set_aside: target is a "
        "drawing value id, value the reason. use_again: target.",
        {
            "type": "object",
            "properties": {
                "changes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": list(ACTIONS)},
                            "target": {"type": "string"},
                            "field": {"type": "string"},
                            "value": {"type": "string"},
                        },
                        "required": ["action"],
                    },
                }
            },
            "required": ["changes"],
        },
        propose,
        lambda a: "a proposed change",
    )
