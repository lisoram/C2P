"""
The minimum-requirement gate and the reference warnings. Pure functions.

A required section counts as filled if its list is non-empty, except:
  material    needs at least one base_material item (heat treatment alone is not enough)
  dimensions  items read from the title block don't count (Module 1 excludes them).
              Judged on the CURRENT source, so a reviewer who corrects the source
              makes the dimension count.
"""

from app.schemas.verification import DanglingReference

_COUNTS = {
    "material": lambda item: item.get("item_kind") == "base_material",
    "dimensions": lambda item: item.get("source") != "title_block",
}


def missing_fields(doc: dict, required: list[str]) -> list[str]:
    return [
        field for field in required
        if not any(_COUNTS.get(field, lambda _: True)(item) for item in doc.get(field) or [])
    ]


def draft_status(doc: dict, required: list[str]) -> str:
    return "blocked_missing_fields" if missing_fields(doc, required) else "pending"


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
