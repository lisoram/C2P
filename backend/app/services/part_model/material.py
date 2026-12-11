"""
Module 2.5: the part's material, from the verified `material` section - no Gemini involved.

The base material's grade (with and without its condition) and raw text are looked up in the
tooling `material_aliases` (normalised exactly like tools/tooling_db/resolve_feature.py).
Only an exact alias match counts; nothing is guessed. Unresolved or conflicting -> code null,
the drawing text kept, and the confirm gate asks the user to pick the material.

All material facts (base material and heat treatment) are the material's source_refs.
"""

import re
from collections.abc import Mapping

from app.schemas.part_model import PartMaterial

_NORMALISE = re.compile(r"[\s\-\._/()]")


def normalise_alias(text: str) -> str:
    """Same as `norm` in tools/tooling_db/resolve_feature.py (how aliases are stored)."""
    return _NORMALISE.sub("", text.upper())


def _candidates(item: dict) -> list[str]:
    grade, condition, raw = item.get("grade"), item.get("condition"), item.get("raw_text")
    texts = []
    if grade and condition:
        texts.append(f"{grade}{condition}")
    if grade:
        texts.append(grade)
    if raw:
        texts.append(raw)
    return [t for t in (normalise_alias(x) for x in texts) if t]


def resolve_material(verified: dict, aliases: Mapping[str, str]) -> PartMaterial:
    """`aliases`: alias_normalized -> material_code (the whole material_aliases table)."""
    items = verified.get("material") or []
    refs = [f"material[{i}]" for i in range(len(items))]
    bases = [it for it in items if isinstance(it, dict) and it.get("item_kind") == "base_material"]
    raw_text = "; ".join(t for t in (b.get("raw_text") for b in bases) if t) or None

    codes = set()
    for base in bases:
        code = next((aliases[c] for c in _candidates(base) if c in aliases), None)
        codes.add(code)
    material_code = codes.pop() if len(codes) == 1 else None
    return PartMaterial(
        material_code=material_code,
        raw_text=raw_text[:200] if raw_text else None,
        source_refs=refs,
    )
