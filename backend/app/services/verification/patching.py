"""
Applies RFC 6902 operations to a draft and checks the result against the
extraction schema. Manual edits (PATCH) and bot proposals use this same function.
Pure code: the input document is never modified, and nothing is stored here.

The schema alone is too forgiving for edits: it drops unknown keys, turns "25"
into 25 and a bad box_2d into null. So after validating, the validated document
is compared with the patched one, and any drop or conversion rejects the patch.
"""

import copy
import uuid
from collections import Counter
from typing import Any

import jsonpatch
import jsonpointer
from pydantic import ValidationError

from app.core.errors import AppError
from app.schemas.extraction import LIST_SECTIONS, VerifiedDocument
from app.schemas.verification import PatchOperation

# Prefix of backend-generated ids, per section whose items have ids
ID_PREFIXES = {
    "material": "m", "notes": "n", "features": "f", "dimensions": "d",
    "tolerances": "t", "gdt": "g", "threads": "th", "surface_finish": "s",
}


def _invalid(message: str, details: dict | None = None) -> AppError:
    return AppError(422, "INVALID_PATCH", message, details)


def _check_path(op: PatchOperation) -> list[str]:
    try:
        parts = jsonpointer.JsonPointer(op.path).parts
    except jsonpointer.JsonPointerException as exc:
        raise _invalid(f"Invalid path '{op.path}': {exc}", {"path": op.path}) from exc
    if not parts or parts[0] not in LIST_SECTIONS:
        raise _invalid(f"Path '{op.path}' must start with one of: {', '.join(LIST_SECTIONS)}",
                       {"path": op.path, "sections": list(LIST_SECTIONS)})
    if op.op == "remove" and len(parts) == 1:
        raise _invalid(f"Section '{parts[0]}' can't be removed; to clear it, replace it with []",
                       {"path": op.path})
    if op.op != "remove" and "value" not in op.model_fields_set:
        raise _invalid(f"'{op.op}' needs a value", {"path": op.path})
    return parts


def _with_id(section: str, item: Any) -> Any:
    if isinstance(item, dict) and not item.get("id"):
        # Random, not "next number": a reused id could silently re-attach a dangling
        # reference, or pick up an old check flag of a deleted item.
        new_id = f"{ID_PREFIXES[section]}-{uuid.uuid4().hex[:8]}"
        return {"id": new_id, **{k: v for k, v in item.items() if k != "id"}}
    return item


def _fill_ids(op: PatchOperation, parts: list[str]) -> dict:
    """The operation as a plain dict, with ids filled in on new items."""
    out: dict[str, Any] = {"op": op.op, "path": op.path}
    if op.op == "remove":
        return out
    value = copy.deepcopy(op.value)
    section = parts[0]
    if section in ID_PREFIXES:
        if op.op == "add" and len(parts) == 2:
            value = _with_id(section, value)
        elif len(parts) == 1 and isinstance(value, list):  # a whole new list
            value = [_with_id(section, item) for item in value]
    out["value"] = value
    return out


def _differences(patched: Any, validated: Any, path: str = "") -> list[dict]:
    """
    Where validation changed the document. `validated` is a full dump (unset
    optional fields appear as None), so a key it lacks was unknown and dropped,
    and a value that differs was converted. An explicit null in an optional field
    is fine: it just means "not set".
    """
    if isinstance(patched, dict) and isinstance(validated, dict):
        found = []
        for key, value in patched.items():
            where = f"{path}/{key}"
            if key not in validated:
                found.append({"path": where, "problem": "unknown field"})
            else:
                found.extend(_differences(value, validated[key], where))
        return found
    if isinstance(patched, list) and isinstance(validated, list) and len(patched) == len(validated):
        return [d for i, (a, b) in enumerate(zip(patched, validated))
                for d in _differences(a, b, f"{path}/{i}")]
    numbers = (int, float)
    same_kind = type(patched) is type(validated) or (
        isinstance(patched, numbers) and isinstance(validated, numbers)
        and not isinstance(patched, bool) and not isinstance(validated, bool))
    if same_kind and patched == validated:
        return []
    return [{"path": path, "problem": "value has the wrong type or format",
             "given": repr(patched)[:100]}]


def _id_counts(doc: dict) -> Counter:
    return Counter(
        item["id"] for section in ID_PREFIXES for item in doc.get(section, [])
        if isinstance(item, dict) and "id" in item
    )


def validate_document(doc: dict) -> dict:
    """Return `doc` in storage form (unset optional fields left out), or raise 422."""
    try:
        result = VerifiedDocument.model_validate(doc)
    except ValidationError as exc:
        errors = [{"path": "/" + "/".join(str(p) for p in e["loc"]), "problem": e["msg"]}
                  for e in exc.errors()]
        raise AppError(422, "SCHEMA_VALIDATION_FAILED",
                       "The edited data does not match the extraction schema",
                       {"errors": errors}) from exc
    changed = _differences(doc, result.model_dump(mode="json"))
    if changed:
        raise AppError(422, "SCHEMA_VALIDATION_FAILED",
                       "The edit contains unknown fields or values of the wrong type",
                       {"errors": changed})
    return result.to_storage()


def _recheck_reads(doc: dict) -> dict[str, str | None]:
    return {g["id"]: g.get("recheck_symbol") for g in doc.get("gdt", [])
            if isinstance(g, dict) and "id" in g}


def _keep_recheck_reads(before: dict, after: dict) -> None:
    """recheck_symbol is the GD&T re-check's read, copied by code: no edit may set, change
    or remove it (a frame kept under its id keeps its read; a new frame has none)."""
    old, new = _recheck_reads(before), _recheck_reads(after)
    changed = sorted(i for i, read in new.items() if read != old.get(i))
    if changed:
        raise AppError(422, "SCHEMA_VALIDATION_FAILED",
                       "recheck_symbol is the GD&T re-check's read and can't be edited: "
                       + ", ".join(changed), {"gdt_ids": changed})


def apply_operations(doc: dict, operations: list[PatchOperation]) -> tuple[dict, list[dict]]:
    """
    Apply `operations` in order to a copy of `doc`.
    Returns (new document, operations as applied: new items carry their ids).
    Raises AppError 422 (INVALID_PATCH | SCHEMA_VALIDATION_FAILED); all or nothing.
    """
    resolved = [_fill_ids(op, _check_path(op)) for op in operations]
    patched = copy.deepcopy(doc)
    for index, op in enumerate(resolved):
        try:
            patched = jsonpatch.apply_patch(patched, [copy.deepcopy(op)])
        except (jsonpatch.JsonPatchException, jsonpointer.JsonPointerException,
                KeyError, IndexError, TypeError, ValueError) as exc:
            raise _invalid(f"Operation {index} ({op['op']} {op['path']}) can't be applied: {exc}",
                           {"operation_index": index, "path": op["path"]}) from exc

    new_doc = validate_document(patched)
    _keep_recheck_reads(doc, new_doc)

    # Only duplicates this patch introduces: one already in the extraction must not
    # block every later edit.
    before, after = _id_counts(doc), _id_counts(new_doc)
    duplicates = sorted(i for i, n in after.items() if n > 1 and n > before[i])
    if duplicates:
        raise AppError(422, "SCHEMA_VALIDATION_FAILED",
                       f"Duplicate item id(s): {', '.join(duplicates)}",
                       {"duplicate_ids": duplicates})
    return new_doc, resolved
