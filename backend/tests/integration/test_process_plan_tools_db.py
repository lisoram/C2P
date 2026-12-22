"""
Module 4, Phase B on the migrated + seeded test database: tools matched in a shop, status
from the shop's inventory, machine warnings, and the 24 Module 3 reference scenarios on
DEMO-BLR-01 compared step by step with the reference resolver (every difference listed).
Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import asyncio
import re

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.schemas.part_model import PartFeatures, PartMaterial
from app.services.process_plan.operations import part_operations
from app.services.process_plan.repository import ProcessPlanRepository
from app.services.process_plan.tooling import match_tools
from tests.process_plan_seed import (
    REPO,
    feat,
    material_for_text,
    reference_scenarios,
    scenario_feature,
)


def _plan(tooling_db, features, material_code, shop_code):
    async def go():
        engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
        try:
            repo = ProcessPlanRepository(async_sessionmaker(engine))
            book = await repo.rulebook()
            material = await repo.material(material_code)
            part = PartFeatures(
                material=PartMaterial(material_code=material_code), features=features
            )
            result = part_operations(part, book, material)
            return await match_tools(
                result,
                part,
                book,
                material,
                repo.shop_tools(shop_code),
                availability_as_of=await repo.availability_as_of(shop_code),
            )
        finally:
            await engine.dispose()

    return asyncio.run(go())


def _step(result, operation, feature=0):
    return next(o for o in result.features[feature].operations if o.operation == operation)


H7_HOLE = feat("HOLE", diameter=10, depth=20, through=True, it_grade=7)


# ── status from the shop's inventory ─────────────────────────────────────────
def test_owned_free_is_ready_busy_is_waiting_removed_is_outsource(tooling_db, db, shop):
    ream = _step(_plan(tooling_db, [H7_HOLE], "EN8_C40", shop), "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-HM-H7-10.00", "outsource")  # rated first

    db.execute(
        "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
        "VALUES (%s, 'REAM-HSSE-H7-10.00', 1, 1)",
        (shop,),
    )
    ream = _step(_plan(tooling_db, [H7_HOLE], "EN8_C40", shop), "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-HSSE-H7-10.00", "ready")

    db.execute(
        "UPDATE shop_tool_inventory SET qty_available = 0, unavailable_reason = 'in_use' "
        "WHERE shop_code = %s",
        (shop,),
    )
    result = _plan(tooling_db, [H7_HOLE], "EN8_C40", shop)
    ream = _step(result, "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-HSSE-H7-10.00", "waiting")
    assert result.shop_code == shop and result.availability_as_of is not None

    db.execute("DELETE FROM shop_tool_inventory WHERE shop_code = %s", (shop,))
    ream = _step(_plan(tooling_db, [H7_HOLE], "EN8_C40", shop), "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-HM-H7-10.00", "outsource")


def test_an_owned_tool_of_another_type_replaces_an_unowned_preferred_one(tooling_db, db, shop):
    """PK-010 pocket roughing prefers END_MILL_ROUGHING; an owned square end mill is used."""
    pocket = feat("POCKET", length=40, width=20, depth=8, corner_radius=5, ra=1.6)
    rough = _step(_plan(tooling_db, [pocket], "AL_6061_T6", shop), "POCKET_ROUGH")
    assert rough.tool.tool_type == "END_MILL_ROUGHING" and rough.status == "outsource"
    assert rough.tool.substitute_for is None

    db.execute(
        "INSERT INTO shop_tool_inventory (shop_code, tool_code) VALUES (%s, 'EM-HM-2F-08.00')",
        (shop,),
    )
    rough = _step(_plan(tooling_db, [pocket], "AL_6061_T6", shop), "POCKET_ROUGH")
    assert (rough.tool.tool_code, rough.status) == ("EM-HM-2F-08.00", "ready")
    assert rough.tool.substitute_for == "END_MILL_ROUGHING"


def test_hone_stays_outsource_whatever_the_shop_owns(tooling_db):
    bore = feat("HOLE", diameter=20, depth=30, through=True, it_grade=5)
    hone = _step(_plan(tooling_db, [bore], "EN19_QT", "DEMO-BLR-01"), "HONE")
    assert (hone.status, hone.tool, hone.size_mm) == ("outsource", None, 20)


# ── machine warnings ─────────────────────────────────────────────────────────
def test_no_owned_machine_gives_a_plan_warning(tooling_db, shop):
    result = _plan(tooling_db, [H7_HOLE], "EN8_C40", shop)
    ops = [o.operation for o in result.features[0].operations]
    assert len(result.warnings) == len(ops)
    for op, warning in zip(ops, result.warnings, strict=True):
        assert warning.startswith(f"no owned machine in {shop} can do {op} ")
        assert warning.endswith("F1 step " + str(ops.index(op) + 1))


def test_only_user_entered_machines_give_a_plan_warning(tooling_db, db, shop):
    db.execute(
        "INSERT INTO machines (machine_code, machine_type, origin, source_id) "
        "VALUES (%s, 'VMC_3AX', 'user_entered', 'USER-ENTERED')",
        (f"{shop}-VMC",),
    )
    db.execute(
        "INSERT INTO shop_machines (shop_code, machine_code) VALUES (%s, %s)",
        (shop, f"{shop}-VMC"),
    )
    result = _plan(tooling_db, [H7_HOLE], "EN8_C40", shop)
    assert result.warnings
    assert all("can only be done on user-entered machines" in w for w in result.warnings)

    db.execute("UPDATE shop_machines SET qty_available = 0 WHERE shop_code = %s", (shop,))
    busy = _plan(tooling_db, [H7_HOLE], "EN8_C40", shop)
    assert busy.warnings == result.warnings  # owned counts, not free


def test_a_catalogue_machine_gives_no_warning(tooling_db):
    assert _plan(tooling_db, [H7_HOLE], "EN8_C40", "DEMO-BLR-01").warnings == []


# ── the Module 3 reference scenarios on DEMO-BLR-01 ──────────────────────────
# Compared with the saved reference output, not a live run: the reference resolver leaves
# ties to the database's row order, so a live run can pick another of two equal tools.
REFERENCE_OUTPUT = REPO / "docs" / "modules" / "module3" / "example_resolver_output.txt"
REF_STATUS = {  # reference word -> the Module 4 statuses it can stand for
    "available": {"ready"},
    "purchase_required": {"waiting", "outsource"},  # the reference counts free tools only
    "catalog_gap": {"needs_review"},
    "outsource_operation": {"outsource"},
    "manual_review": {"needs_review"},
}
_STEP = re.compile(r"^\s+(\d+)\. (\S+)\s+(?:-|[\d.]+ mm)\s+(\S+)\s*(.*?)\s*$")


def saved_reference() -> dict[str, dict]:
    """title -> {"rule": rule_id, "steps": [(seq, operation, status, tool, partner)]}"""
    out: dict[str, dict] = {}
    current = None
    for line in REFERENCE_OUTPUT.read_text("utf-8").splitlines():
        if line.startswith("## "):
            current = out[line[3:].strip()] = {"rule": None, "steps": []}
        elif current is not None and (m := re.search(r"\brule (\S+):", line)):
            current["rule"] = m.group(1)
        elif current is not None and (m := _STEP.match(line)):
            rest = m.group(4).replace("(optional)", "").replace("(not stocked)", "").strip()
            tool, _, partner = (x.strip() for x in rest.partition(" + "))
            current["steps"].append(
                (int(m.group(1)), m.group(2), m.group(3), tool or None, partner or None)
            )
    return out


def scenario_differences(tooling_db) -> list[str]:
    saved = saved_reference()
    out = []
    for title, material, _hrc, spec, _ in reference_scenarios():
        ref = saved[title]
        code = material_for_text(material).material_code
        ours = _plan(tooling_db, [scenario_feature(spec)], code, "DEMO-BLR-01").features[0]
        if ours.rule_id != ref["rule"]:
            out.append(f"{title}: rule {ref['rule']} / ours {ours.rule_id}")
            continue
        for (seq, op, status, tool, partner), o in zip(ref["steps"], ours.operations, strict=True):
            our_partner = o.partner.tool_code if o.partner else None
            our_tool = o.tool.tool_code if o.tool else None
            if (tool, partner) != (our_tool, our_partner) or o.status not in REF_STATUS[status]:
                out.append(
                    f"{title}: step {seq} {op}: reference {tool}"
                    f"{' + ' + partner if partner else ''} ({status}) / ours "
                    f"{our_tool}{' + ' + our_partner if our_partner else ''} ({o.status})"
                )
    return out


EXPECTED_DIFFERENCES = sorted([
    # 3A: spot drill >= D + 0.4 (schema comment); the reference aims at D + 1 capped at 12
    'H7 dowel hole Ø10x20 through, EN8 block: step 1 SPOT_DRILL: reference SPOT-HM-90-10.00 (available) / ours SPOT-HM-90-12.00 (ready)',
    'Deep hole Ø6.8 x 50 (7.4xD) in C45: step 1 SPOT_DRILL: reference SPOT-HM-90-06.00 (available) / ours SPOT-HM-90-10.00 (ready)',
    'M6 through tapped hole in SS304: step 1 SPOT_DRILL: reference SPOT-HM-90-06.00 (available) / ours SPOT-HM-90-10.00 (ready)',
    'M10 tapped hole in grey cast iron FG260: step 1 SPOT_DRILL: reference SPOT-HM-90-10.00 (available) / ours SPOT-HM-90-12.00 (ready)',
    'M6 counterbored SHCS hole in 6082: step 1 SPOT_DRILL: reference SPOT-HM-90-06.00 (available) / ours SPOT-HM-90-10.00 (ready)',
    'Ti-6Al-4V M6 thread: step 1 SPOT_DRILL: reference SPOT-HM-90-06.00 (available) / ours SPOT-HM-90-10.00 (ready)',
    # 2A: pre-drill = the largest drill <= the computed size, before suitability
    'H7 dowel hole Ø10x20 through, EN8 block: step 2 DRILL: reference DRL-HM-5XD-09.00 (available) / ours DRL-HSSE-JOB-09.80 (ready)',
    # partner insert checked for the material (K20 first_choice for cast iron, ISO K)
    'Ø32 H7 bearing bore in SG 500/7: step 1 DRILL_INDEXABLE: reference UDRL-2XD-30 + INS-SPMG07T308-P25 (purchase_required) / ours UDRL-2XD-30 + INS-SPMG07T308-K20 (outsource)',
    # thread relief groove: no width on the feature, so needs review (no size input)
    'External thread M20x1.5 on EN8 shaft: step 2 GROOVE_OD: reference INS-MGMN200-P30 + GH-MGEHR2525-2 (available) / ours None (needs_review)',
    # ties (same status, type, origin, suitability) go to the lower tool code; the
    # reference leaves them to the database's row order
    'H7 dowel hole Ø10x20 through, EN8 block: step 3 REAM: reference REAM-HSSE-H7-10.00 (available) / ours REAM-HM-H7-10.00 (ready)',
    'H7 hole Ø16 in EN8 (reamer not stocked): step 3 REAM: reference REAM-HSSE-H7-16.00 (purchase_required) / ours REAM-HM-H7-16.00 (outsource)',
    '10 N9 keyway in EN8 shaft: step 1 SLOT_MILL: reference EM-HSSE-4F-06.00 (available) / ours EM-HM-4F-06.00 (ready)',
    '10 N9 keyway in EN8 shaft: step 2 SLOT_FINISH: reference EM-HSSE-4F-06.00 (available) / ours EM-HM-4F-06.00 (ready)',
    'Shaft OD Ø40 h6 Ra 0.8, EN19: step 1 TURN_OD_ROUGH: reference INS-CNMG120412-R-P25 + TH-PCLNR2525M12 (available) / ours INS-CNMG120404-F-P25 + TH-PCLNL2525M12 (ready)',
    'Shaft OD Ø40 h6 Ra 0.8, EN19: step 2 TURN_OD_FINISH: reference INS-DCMT11T304-F-P10-CERMET + TH-SDJCR2525M11 (available) / ours INS-CCMT09T304-F-P25 + TH-SCLCR2525M09 (ready)',
    'Shaft OD Ø25 IT5 (grind) EN19: step 1 TURN_OD_ROUGH: reference INS-CNMG120412-R-P25 + TH-PCLNR2525M12 (available) / ours INS-CNMG120404-F-P25 + TH-PCLNL2525M12 (ready)',
    'Shaft OD Ø25 IT5 (grind) EN19: step 2 TURN_OD_FINISH: reference INS-DCMT11T304-F-P10-CERMET + TH-SDJCR2525M11 (available) / ours INS-CCMT09T304-F-P25 + TH-SCLCR2525M09 (ready)',
    'Circlip groove 1.6 wide on Ø25, EN8: step 1 GROOVE_OD: reference SV-C2I-D2R-0150-1501-CS (purchase_required) / ours SV-C2I-D2L-0150-1501-CS (outsource)',
    'External thread M20x1.5 on EN8 shaft: step 1 TURN_OD_FINISH: reference INS-DCMT11T304-F-P10-CERMET + TH-SDJCR2525M11 (available) / ours INS-CCMT09T304-F-P25 + TH-SCLCR2525M09 (ready)',
    'Bore Ø30 H7 x 40 in EN8 (lathe): step 2 TURN_ID_ROUGH: reference INS-DCMT11T304-F-P10-CERMET + BB-S20R-SDUCR11 (available) / ours INS-CCMT09T304-F-P25 + BB-S16Q-SCLCR09 (ready)',
    'Bore Ø30 H7 x 40 in EN8 (lathe): step 3 TURN_ID_FINISH: reference INS-DCMT11T304-F-P10-CERMET + BB-S20R-SDUCR11 (available) / ours INS-CCMT09T304-F-P25 + BB-S16Q-SCLCR09 (ready)',
    # known gap: drawing hardness is not in the part model (Phase A open item)
    'M8 thread in EN24 hardened to 50 HRC: rule THR-010 / ours THR-050',
    'Hard-turned OD Ø30 on EN31 at 60 HRC: rule OD-018 / ours OD-020',
])  # fmt: skip


def test_reference_scenarios_differ_only_as_listed(tooling_db):
    assert sorted(scenario_differences(tooling_db)) == EXPECTED_DIFFERENCES
