"""
Module 2.5: applies a PATCH (RFC 6902 operations, as in Module 2) to a part-model draft.
Pure: nothing is stored here, the input is never modified; all or nothing (422 on any
problem).

The document edited is {material, bounding_box, features, stock, set_aside}. Rules:
- Features are edited one at a time: `add /features/-` (or /features/<n>),
  `replace /features/<n>`, `remove /features/<n>`, or a path inside one feature. Replacing
  or removing the whole list is refused.
- A feature's id, origin and user_edited are set here, never by the client:
  an added feature gets the next free id (F<max+1>) and origin 'user'; a replaced feature
  keeps its id and origin; a generated feature whose content changed gets
  user_edited = true (its values are now the user's).
- Stock changed in any way -> source 'user' (no longer the catalogue item that was
  suggested: catalog_id and allowance are cleared).
- unassigned_facts is recomputed from the verification snapshot, never edited; so are
  unassigned_required (the required facts among them, facts.required_refs) and each
  feature's tolerances and surface_finishes (built again from its source_refs).
- A feature's axial position basis / formula / extent_formula are the server's (Phase C):
  a position whose end and distance are unchanged keeps them, whatever the client sends; a
  new or changed position is the reviewer's (basis 'reviewer', no formula); a changed
  length / depth / width drops its extent_formula. recesses are recomputed (axis.recesses).
- set_aside ({ref, reason}: an unassigned fact the user does not use, and why) is edited
  like a list: add /set_aside/-, remove /set_aside/<n>. A fact added there must be
  unassigned; an entry whose fact is now assigned is removed automatically.
- Every source_ref must exist in the snapshot; every material code must be a tooling
  material.
- Values are validated strictly: "25" is not a number, extra keys are refused.
"""

import copy
import json
from typing import Any

import jsonpatch
import jsonpointer
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.errors import AppError
from app.schemas.part_model import CHECK_PARAMS_OF_TYPE, PartFeatures, SetAsideFact, Stock
from app.schemas.verification import PatchOperation
from app.services.part_model import axis, facts
from app.services.part_model.structuring import rebuild_from_facts

ROOTS = ("material", "bounding_box", "features", "stock", "set_aside")
_SET_ASIDE = TypeAdapter(list[SetAsideFact])
SERVER_FIELDS = ("id", "origin", "user_edited")


def _invalid(message: str, details: dict | None = None) -> AppError:
    return AppError(422, "INVALID_PATCH", message, details)


def _parts(op: PatchOperation, index: int) -> list[str]:
    try:
        parts = jsonpointer.JsonPointer(op.path).parts
    except jsonpointer.JsonPointerException as exc:
        raise _invalid(f"Invalid path '{op.path}': {exc}", {"operation_index": index}) from exc
    if not parts or parts[0] not in ROOTS:
        raise _invalid(
            f"Path '{op.path}' must start with one of: {', '.join('/' + r for r in ROOTS)}",
            {"operation_index": index, "path": op.path, "roots": list(ROOTS)},
        )
    if op.op != "remove" and "value" not in op.model_fields_set:
        raise _invalid(f"'{op.op}' needs a value", {"operation_index": index, "path": op.path})
    if parts[0] == "features":
        if len(parts) == 1:
            raise _invalid(
                "Edit features one at a time: add /features/-, replace or remove "
                "/features/<n>, or change a value inside one feature",
                {"operation_index": index, "path": op.path},
            )
        if len(parts) >= 3 and parts[2] in SERVER_FIELDS:
            raise _invalid(
                f"A feature's {parts[2]} is set by the server and cannot be edited",
                {"operation_index": index, "path": op.path},
            )
    return parts


def _id_number(feature: Any) -> int:
    fid = feature.get("id") if isinstance(feature, dict) else None
    if isinstance(fid, str) and fid[1:].isdigit():
        return int(fid[1:])
    return 0


def _without_server_fields(value: dict) -> dict:
    return {k: v for k, v in value.items() if k not in SERVER_FIELDS}


def _resolve(op: PatchOperation, parts: list[str], doc: dict, next_id: list[int]) -> dict:
    """The operation as a plain dict, with the server-owned feature fields filled in."""
    out: dict[str, Any] = {"op": op.op, "path": op.path}
    if op.op == "remove":
        return out
    value = copy.deepcopy(op.value)
    if parts[0] == "features" and len(parts) == 2 and isinstance(value, dict):
        if op.op == "add":
            value = {
                "id": f"F{next_id[0]}",
                **_without_server_fields(value),
                "origin": "user",
                "user_edited": False,
            }
            next_id[0] += 1
        else:  # replace /features/<n>: the feature keeps who it is
            features = doc.get("features") or []
            target = (
                features[int(parts[1])]
                if parts[1].isdigit() and int(parts[1]) < len(features)
                else None
            )
            if isinstance(target, dict):
                value = {
                    "id": target.get("id"),
                    **_without_server_fields(value),
                    **{k: target[k] for k in ("origin", "user_edited") if k in target},
                }
    out["value"] = value
    return out


def _validation_failed(exc: ValidationError, root: str) -> AppError:
    errors = [
        {"path": "/" + "/".join(str(p) for p in (root, *e["loc"]) if p != ""), "problem": e["msg"]}
        for e in exc.errors()
    ]
    return AppError(
        422,
        "SCHEMA_VALIDATION_FAILED",
        "The edited part model is not valid",
        {"errors": errors},
    )


def _strict(model: type[BaseModel], data: Any, root: str):
    try:
        # new data: a feature may only use its type's params (like an unknown key)
        return model.model_validate_json(
            json.dumps(data), strict=True, context=CHECK_PARAMS_OF_TYPE
        )
    except ValidationError as exc:
        raise _validation_failed(exc, root) from exc


def _mark_user_edits(features: list, before: dict[str, dict]) -> None:
    def content(f: dict) -> dict:
        return {k: v for k, v in f.items() if k != "user_edited"}

    for f in features:
        if not isinstance(f, dict) or f.get("origin", "generated") != "generated":
            continue
        old = before.get(f.get("id"))
        if old is not None and content(old) != content(f):
            f["user_edited"] = True


_POSITION_SERVER_FIELDS = ("basis", "formula", "extent_formula")


def _mark_reviewer_positions(features: list, before: dict[str, dict]) -> None:
    """Keep the server's basis / formulas on an unchanged axial position; a new or changed
    one was entered by the reviewer."""
    for f in features:
        location = f.get("location") if isinstance(f, dict) else None
        new = location.get("axial_position") if isinstance(location, dict) else None
        if not isinstance(new, dict):
            continue
        old_f = before.get(f.get("id")) or {}
        old = (old_f.get("location") or {}).get("axial_position") or {}
        same = (
            old
            and new.get("from_end") == old.get("from_end")
            and new.get("distance_mm") == old.get("distance_mm")
        )
        param = axis.EXTENT_PARAM.get(f.get("type"))
        extent_same = (
            old_f.get("type") == f.get("type")
            and param is not None
            and (f.get("params") or {}).get(param) == (old_f.get("params") or {}).get(param)
        )
        if same:
            new.update({k: old.get(k) for k in _POSITION_SERVER_FIELDS})
            new["basis"] = old.get("basis", "model")
        else:
            new.update({"basis": "reviewer", "formula": None, "extent_formula": None})
            if extent_same:
                new["extent_formula"] = old.get("extent_formula")
        if not extent_same:
            new["extent_formula"] = None


def _all_refs_of(part: PartFeatures) -> set[str]:
    refs = part.used_refs()
    for f in part.features:
        refs.update(t.source_ref for t in f.tolerances if t.source_ref)
        refs.update(s.source_ref for s in f.surface_finishes if s.source_ref)
    return refs


def apply_part_patch(
    features_json: dict,
    stock_json: dict | None,
    operations: list[PatchOperation],
    *,
    verified: dict,
    material_codes: set[str],
) -> tuple[PartFeatures, Stock | None]:
    """The edited (features, stock), validated. Raises AppError 422."""
    before_features = PartFeatures.model_validate(features_json).model_dump(mode="json")
    before_stock = Stock.model_validate(stock_json).model_dump(mode="json") if stock_json else None
    doc: dict[str, Any] = {
        "material": before_features["material"],
        "bounding_box": before_features["bounding_box"],
        "features": before_features["features"],
        "set_aside": before_features["set_aside"],
    }
    if before_stock is not None:
        doc["stock"] = before_stock
    old_by_id = {f["id"]: f for f in before_features["features"]}
    next_id = [max((_id_number(f) for f in doc["features"]), default=0) + 1]

    doc = copy.deepcopy(doc)
    for index, op in enumerate(operations):
        resolved = _resolve(op, _parts(op, index), doc, next_id)
        try:
            doc = jsonpatch.apply_patch(doc, [resolved])
        except (
            jsonpatch.JsonPatchException,
            jsonpointer.JsonPointerException,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
        ) as exc:
            raise _invalid(
                f"Operation {index} ({op.op} {op.path}) can't be applied: {exc}",
                {"operation_index": index, "path": op.path},
            ) from exc

    features = doc.get("features")
    if isinstance(features, list):
        _mark_reviewer_positions(features, old_by_id)
        _mark_user_edits(features, old_by_id)

    new_stock = doc.get("stock")
    if isinstance(new_stock, dict) and new_stock != before_stock:
        new_stock = {
            **new_stock,
            "source": "user",
            "allowance_per_side_mm": None,
            "catalog_id": None,
        }

    part = _strict(
        PartFeatures,
        {
            "material": doc.get("material", {}),
            "bounding_box": doc.get("bounding_box"),
            "features": features if features is not None else [],
            "unassigned_facts": [],
        },
        "",
    )
    stock = _strict(Stock, new_stock, "stock") if new_stock is not None else None
    try:
        set_aside = _SET_ASIDE.validate_json(json.dumps(doc.get("set_aside", [])), strict=True)
    except ValidationError as exc:
        raise _validation_failed(exc, "set_aside") from exc

    aside_refs = [a.ref for a in set_aside]
    unknown_refs = sorted(
        r for r in _all_refs_of(part) | set(aside_refs) if facts.fact_at(verified, r) is None
    )
    if unknown_refs:
        raise AppError(
            422,
            "UNKNOWN_SOURCE_REF",
            f"Not in the verified data this part model is built from: {', '.join(unknown_refs)}",
            {"source_refs": unknown_refs},
        )
    unknown_materials = sorted(
        {c for c in (part.material.material_code, stock and stock.material_code) if c}
        - material_codes
    )
    if unknown_materials:
        raise AppError(
            422,
            "UNKNOWN_MATERIAL",
            f"Not a tooling material code: {', '.join(unknown_materials)}",
            {"material_codes": unknown_materials},
        )

    mm = facts.in_mm(verified)
    part.features = [rebuild_from_facts(f, verified, mm) for f in part.features]
    used = _all_refs_of(part)
    unassigned = [r for r in facts.all_refs(verified) if r not in used]
    was_aside = {a["ref"] for a in before_features["set_aside"]}
    if len(set(aside_refs)) != len(aside_refs):
        raise _invalid("A fact is set aside twice", {"set_aside": aside_refs})
    assigned = [r for r in aside_refs if r not in unassigned and r not in was_aside]
    if assigned:
        raise AppError(
            422,
            "SET_ASIDE_NOT_UNASSIGNED",
            f"Only an unassigned fact can be set aside; used by the part model: "
            f"{', '.join(assigned)}",
            {"source_refs": assigned},
        )
    set_aside = [a for a in set_aside if a.ref in unassigned]  # assigned since: removed
    aside = {a.ref for a in set_aside}
    required = facts.required_refs(verified)
    part = PartFeatures.model_validate(
        {
            **part.model_dump(mode="json"),
            "unassigned_facts": unassigned,
            "unassigned_required": [r for r in unassigned if r in required and r not in aside],
            "set_aside": [a.model_dump(mode="json") for a in set_aside],
        },
        context=CHECK_PARAMS_OF_TYPE,
    )
    part.recesses = axis.recesses(part)
    return part, stock
