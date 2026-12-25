"""
The confirmation gate and the reference warnings. Pure functions.

Two things must hold before a draft can be confirmed:

1. Required sections (REQUIRED_FIELDS) are filled. A section counts as filled if
   its list is non-empty, except:
     material    needs at least one base_material item (heat treatment alone is not enough)
     dimensions  items read from the title block don't count (Module 1 excludes them).
                 Judged on the CURRENT source, so a reviewer who corrects the source
                 makes the dimension count.

2. No P1 data is missing. Module 1's checks are re-run on the CURRENT draft (not
   the stored extraction flags), so a fix made by the reviewer clears its check at
   once. The codes in BLOCKING_CODES mean "P1 data is missing or unreadable" and
   block confirmation; the other checks (possible misreads, consistency) are shown
   as warnings only. Every blocking check can be cleared by an edit:

     MATERIAL_MISSING            add a base_material item
     MATERIAL_GRADE_MISSING      enter the grade (a family word like STEEL is not one)
     DIMENSIONS_MISSING          add a dimension
     TOLERANCE_MISSING           link a tolerance, add a general tolerance, or mark the
                                 dimension basic / reference
     TOLERANCE_UNLINKED          link a tolerance item to the dimension (dimension_ref)
     HEAT_TREATMENT_UNCONFIRMED  add a heat_treatment item, or state the supply condition
                                 on the base material ("condition", e.g. "as rolled")
     THREAD_PITCH_ASSUMED        enter the pitch
     DATUM_REFERENCE_MISSING     add the datum, or correct the frame's datums
     GDT_UNREADABLE              enter the symbol and value, or delete the frame
     CATEGORY_UNREADABLE         add the data to that section
     UNITS_ASSUMED_MM            add a metadata item with key "units"
     VALUE_NOT_IN_TEXT           correct the value, or the raw text, so they agree (a value
                                 converted inch <-> mm, µin <-> µm or from an N grade counts
                                 as agreeing)
     VALUE_OUTSIDE_TOLERANCE     correct the dimension's value or its tolerance limits
     GDT_SYMBOL_MISMATCH         the frame's symbol differs from the GD&T re-check's read
                                 (recheck_symbol): change the symbol, or mark the symbol as
                                 checked on the drawing (symbol_checked = the symbol). A
                                 re-check read "unknown" blocks too, until the frame is marked
                                 checked. Frames with no read (re-check off, failed or
                                 skipped) never block: a busy service must not block everything.
"""

from app.schemas.verification import DanglingReference, ReviewCheck
from app.services.extraction import checks

_COUNTS = {
    "material": lambda item: item.get("item_kind") == "base_material",
    "dimensions": lambda item: item.get("source") != "title_block",
}

BLOCKING_CODES = frozenset({
    "MATERIAL_MISSING", "MATERIAL_GRADE_MISSING", "DIMENSIONS_MISSING",
    "TOLERANCE_MISSING", "TOLERANCE_UNLINKED", "HEAT_TREATMENT_UNCONFIRMED",
    "THREAD_PITCH_ASSUMED", "DATUM_REFERENCE_MISSING", "GDT_UNREADABLE",
    "CATEGORY_UNREADABLE", "UNITS_ASSUMED_MM", "VALUE_NOT_IN_TEXT", "VALUE_OUTSIDE_TOLERANCE",
    "GDT_SYMBOL_MISMATCH",
})

# CATEGORY_UNREADABLE: p1_check is the extractor's own note and is never edited, so
# the category counts as resolved once the draft has data for it.
_CATEGORY_FILLED = {
    "material": lambda d: any(m.get("item_kind") == "base_material" for m in d.get("material", [])),
    "heat_treatment": lambda d: any(m.get("item_kind") == "heat_treatment"
                                    for m in d.get("material", [])),
    "manufacturing_notes": lambda d: any(n.get("note_type") == "manufacturing"
                                         for n in d.get("notes", [])),
    "features": lambda d: bool(d.get("features")),
    "dimensions": lambda d: bool(d.get("dimensions")),
    "tolerances": lambda d: bool(d.get("tolerances")),
    "gdt": lambda d: bool(d.get("gdt")),
    "threads": lambda d: bool(d.get("threads")),
}


def missing_fields(doc: dict, required: list[str]) -> list[str]:
    return [
        field for field in required
        if not any(_COUNTS.get(field, lambda _: True)(item) for item in doc.get(field) or [])
    ]


def _resolved(flag: dict, doc: dict) -> bool:
    """Checks the reviewer has answered in a way Module 1's rules can't see."""
    if flag["code"] == "HEAT_TREATMENT_UNCONFIRMED":
        item = next((m for m in doc.get("material", []) if m.get("id") == flag["item_id"]), {})
        return bool((item.get("condition") or "").strip())
    if flag["code"] == "CATEGORY_UNREADABLE":
        category = next((c for c in checks.P1_CHECK_CATEGORIES
                         if flag["message"].startswith(f"{c} ")), None)
        return category is not None and _CATEGORY_FILLED[category](doc)
    return False


def with_recheck_reads(raw_json: dict, checks_json: dict | None) -> dict:
    """The draft a verification starts from: the extraction, with each frame's GD&T re-check
    read (when there is one) as recheck_symbol. raw_json itself is not changed."""
    reads = {r["frame_id"]: r["recheck"]
             for r in ((checks_json or {}).get("gdt_recheck") or {}).get("results", [])
             if r.get("recheck")}
    if not reads:
        return raw_json
    gdt = [{**g, "recheck_symbol": reads[g["id"]]}
           if g.get("kind") == "frame" and g.get("id") in reads else g
           for g in raw_json.get("gdt", [])]
    return {**raw_json, "gdt": gdt}


def symbol_mismatches(doc: dict) -> list[dict]:
    """Frames whose symbol differs from the GD&T re-check's read, or that the re-check could
    not read ("unknown"), not marked as checked with their current symbol."""
    flags = []
    for g in doc.get("gdt", []):
        again = g.get("recheck_symbol")
        if g.get("kind") != "frame" or again is None:
            continue
        now = g.get("symbol")
        if now in (None, "unknown"):
            continue  # GDT_UNREADABLE asks for the symbol first
        if (now == again and again != "unknown") or g.get("symbol_checked") == now:
            continue
        label = g.get("raw_text") or g["id"]
        if again == "unknown":
            message = (f"GD&T frame '{label}': the re-check could not read its symbol, so "
                       f"{now} was read only once. Check it on the drawing and mark it as "
                       "checked, or change it.")
        else:
            message = (f"GD&T frame '{label}' was read twice with different symbols: {now} now, "
                       f"{again} in the re-check. Check the drawing: change the symbol, or mark "
                       "it as checked.")
        flags.append({"code": "GDT_SYMBOL_MISMATCH", "priority": "P1", "item_id": g["id"],
                      "message": message})
    return flags


def review_checks(doc: dict) -> list[ReviewCheck]:
    """Module 1's checks on the current draft, minus those already resolved, and the GD&T
    symbols the re-check read differently."""
    flags = [f for f in checks.run_checks(doc)["flags"] if not _resolved(f, doc)]
    flags += symbol_mismatches(doc)
    return [ReviewCheck(code=f["code"], priority=f["priority"], item_id=f["item_id"],
                        message=f["message"], blocking=f["code"] in BLOCKING_CODES)
            for f in flags]


def blocking_checks(doc: dict) -> list[ReviewCheck]:
    return [c for c in review_checks(doc) if c.blocking]


def draft_status(doc: dict, required: list[str]) -> str:
    blocked = missing_fields(doc, required) or blocking_checks(doc)
    return "blocked_missing_fields" if blocked else "pending"


def dangling_references(doc: dict) -> list[DanglingReference]:
    """feature_ref / dimension_ref values that point to no item. Warnings, not errors."""
    targets = {
        "feature_ref": ({f["id"] for f in doc.get("features", [])}, "feature"),
        "dimension_ref": ({d["id"] for d in doc.get("dimensions", [])}, "dimension"),
    }
    found = []
    for section, field in (("dimensions", "feature_ref"), ("tolerances", "dimension_ref"),
                           ("gdt", "feature_ref"), ("threads", "feature_ref"),
                           ("surface_finish", "feature_ref")):
        ids, kind = targets[field]
        for item in doc.get(section, []):
            ref = item.get(field)
            if ref and ref not in ids:
                found.append(DanglingReference(
                    code="DANGLING_REFERENCE", section=section, item_id=item["id"], field=field,
                    ref=ref, message=f"{item['id']} points to {kind} '{ref}', which does not exist.",
                ))
    return found
