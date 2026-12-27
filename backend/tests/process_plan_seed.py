"""
Module 4 tests: the tooling rule book and materials read straight from the seed CSVs
(data/tooling/seed), so unit tests use the real rules without Postgres. An integration
test (tests/integration/test_process_plan_db.py) checks the database gives the same book.
"""

import ast
import csv
import json
import re
from functools import cache
from pathlib import Path

from app.schemas.part_model import HeatTreatment
from app.services.process_plan.hardness import apply_hardness
from app.schemas.part_model import Feature, FeatureLocation, FeatureParams
from app.services.process_plan.rulebook import (
    FastenerHole,
    MaterialGroup,
    MetricThread,
    OperationToolType,
    OperationType,
    ReamAllowance,
    Rule,
    RuleBook,
    RuleStep,
)

REPO = Path(__file__).resolve().parents[2]
SEED = REPO / "data" / "tooling" / "seed"


def _rows(name: str) -> list[dict]:
    with open(SEED / name, encoding="utf-8", newline="") as f:
        # COPY ... (FORMAT csv) loads an empty cell as NULL
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(f)]


def _bool(value: str) -> bool:
    return {"true": True, "false": False}[value]


def seed_rules() -> list[Rule]:
    return [
        Rule(r["rule_id"], r["feature_type"], int(r["priority"]), json.loads(r["conditions"]),
             r["description"])
        for r in _rows("18_feature_operation_rules.csv")
    ]  # fmt: skip


def seed_steps() -> list[RuleStep]:
    return [
        RuleStep(
            s["rule_id"],
            int(s["seq"]),
            s["operation"],
            s["preferred_tool_type"],
            s["size_rule"],
            float(s["size_param"]) if s["size_param"] is not None else None,
            _bool(s["optional"]),
            s["note"],
        )
        for s in _rows("19_rule_operations.csv")
    ]


def seed_operation_types() -> list[OperationType]:
    return [
        OperationType(o["operation"], o["name"], o["machine_kind"],
                      _bool(o["outsourced_by_default"]))
        for o in _rows("15_operation_types.csv")
    ]  # fmt: skip


def _f(value: str | None) -> float | None:
    return float(value) if value is not None else None


def seed_threads() -> list[MetricThread]:
    return [
        MetricThread(t["designation"], float(t["nominal_d_mm"]), float(t["pitch_mm"]), t["series"],
                     _f(t["tap_drill_cut_mm"]), _f(t["tap_drill_form_mm"]))
        for t in _rows("07_metric_threads.csv")
    ]  # fmt: skip


def seed_fastener_holes() -> list[FastenerHole]:
    return [
        FastenerHole(h["thread"], _f(h["clearance_medium_mm"]), _f(h["cbore_dia_mm"]))
        for h in _rows("08_fastener_holes.csv")
    ]


def seed_ream_allowances() -> list[ReamAllowance]:
    return [
        ReamAllowance(float(r["dia_over_mm"]), float(r["dia_upto_mm"]), r["material_scope"],
                      float(r["allowance_min_mm"]), float(r["allowance_max_mm"]))
        for r in _rows("09_ream_allowances.csv")
    ]  # fmt: skip


def seed_operation_tool_types() -> list[OperationToolType]:
    return [
        OperationToolType(o["operation"], o["tool_type"], int(o["preference"]))
        for o in _rows("16_operation_tool_types.csv")
    ]


def seed_tool_type_kinds() -> dict[str, str]:
    return {t["tool_type"]: t["machine_kind"] for t in _rows("11_tool_types.csv")}


def seed_tool_type_names() -> dict[str, str]:
    return {t["tool_type"]: t["name"] for t in _rows("11_tool_types.csv")}


@cache
def seed_iso_group_names() -> dict[str, str]:
    return {g["iso_group"]: g["name"] for g in _rows("02_iso_material_groups.csv")}


@cache
def seed_book() -> RuleBook:
    return RuleBook(
        seed_rules(),
        seed_steps(),
        seed_operation_types(),
        seed_threads(),
        seed_fastener_holes(),
        seed_ream_allowances(),
        seed_operation_tool_types(),
        seed_tool_type_kinds(),
        seed_tool_type_names(),
        seed_iso_group_names(),
    )


@cache
def seed_materials() -> dict[str, MaterialGroup]:
    return {
        m["material_code"]: MaterialGroup(
            m["material_code"],
            m["iso_group"],
            int(m["hardness_hrc_typ"]) if m["hardness_hrc_typ"] is not None else None,
        )
        for m in _rows("04_materials.csv")
    }


def material_for_text(text: str) -> MaterialGroup:
    """A drawing's material text -> tooling material, as the reference resolver matches it
    (normalised alias lookup)."""
    aliases = {a["alias_normalized"]: a["material_code"] for a in _rows("05_material_aliases.csv")}
    return seed_materials()[aliases[re.sub(r"[\s\-\._/()]", "", text.upper())]]


def feat(type_, fid="F1", *, quantity=1, tolerances=(), finishes=(), **params) -> Feature:
    return Feature(
        id=fid,
        type=type_,
        params=FeatureParams(**params),
        tolerances=list(tolerances),
        surface_finishes=list(finishes),
        location=FeatureLocation(face="top"),
        quantity=quantity,
        confidence="high",
        origin="user",
    )


def reference_scenarios() -> list[tuple]:
    """SCENARIOS from tools/tooling_db/demo_scenarios.py, (title, material, hrc, feature,
    expected rule); read, not imported: the script parses its command line on import."""
    tree = ast.parse((REPO / "tools" / "tooling_db" / "demo_scenarios.py").read_text("utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "SCENARIOS":
            return ast.literal_eval(node.value)
    raise AssertionError("SCENARIOS not found")


def hardened_material(text: str, hrc: int | None) -> MaterialGroup:
    """The scenario's material as planned with the drawing's hardness."""
    treatment = (
        None if hrc is None else HeatTreatment(hardness_min=hrc, hardness_unit="HRC")
    )
    return apply_hardness(material_for_text(text), treatment)[0]


def scenario_feature(spec: dict, fid: str = "F1") -> Feature:
    """A reference scenario's feature dict as a part-model feature."""
    params = {k: v for k, v in spec.items() if k != "type"}
    if "thread" in params:
        params["thread_designation"] = params.pop("thread")
    return feat(spec["type"], fid, **params)
