"""
Module 4, B3, B5, B6 (24 Dec 2026): finishes as shown (the drawing's unit and its Ra), N grades
read through Module 2.5's ISO 1302 table, and the step that holds the tolerances to check is
never optional. Cases in neither test drawing; the seed rule book, no database.
"""

import asyncio

from app.schemas.part_model import FeatureFinish, FeatureTolerance, PartFeatures, PartMaterial
from app.services.process_plan.editing import build_document, tolerance_text
from app.services.process_plan.inputs import finish_ra, finish_text, required_ra
from app.services.process_plan.operations import part_operations
from app.services.process_plan.sequencing import sequence_plan
from app.services.process_plan.tooling import match_tools
from tests.process_plan_seed import feat
from tests.unit.test_process_plan_tooling import BOOK, EN8, FakeShop, _turned

N6_SAVED = FeatureFinish(parameter="Ra", value=0.8, unit="um", text="N6")  # Module 2.5 now
N6_BEFORE = FeatureFinish(parameter="N_grade", value=6, text="N6")  # a part model saved before
UIN_125 = FeatureFinish(parameter="Ra", value=3.2, unit="um", text="125", text_unit="uin")
PM_ID = "00000000-0000-0000-0000-000000000001"
N13 = FeatureFinish(parameter="N_grade", value=13, text="N13")  # not in ISO 1302's N1-N12


def test_a_finish_is_shown_in_the_drawings_unit_with_its_ra():
    assert finish_text(N6_SAVED) == finish_text(N6_BEFORE) == "N6 (Ra 0.8 µm)"
    assert finish_text(UIN_125) == "125 µin (Ra 3.2 µm)"
    um = FeatureFinish(parameter="Ra", value=0.8, unit="um", text="0.8", text_unit="um")
    assert finish_text(um) == "Ra 0.8 µm"
    assert finish_text(FeatureFinish(parameter="Rz", value=16, unit="um")) == "Rz 16 µm"
    assert finish_text(N13) == "N13"


def test_an_n_grade_is_its_ra_and_one_outside_the_table_is_not_read():
    assert finish_ra(N6_SAVED) == finish_ra(N6_BEFORE) == 0.8
    assert finish_ra(N13) is None
    bore = feat("ID_BORE", diameter=20, depth=10, finishes=[N13])
    assert required_ra(bore) == (None, [
        "Surface finish N13 is not an Ra value, and the methods read Ra only. Check the finish."
    ])  # fmt: skip


def plan(*features):
    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=list(features))
    result = part_operations(part, BOOK, EN8, part_model_id=PM_ID, part_model_version=1)
    matched = asyncio.run(match_tools(result, part, BOOK, EN8, FakeShop([])))
    return build_document(sequence_plan(matched, part), {f.id: tolerance_text(f) for f in features})


def steps(doc, fid):
    return [(s.operation, s.optional, s.tolerance, s.note) for s in doc.steps
            if s.feature_ids[0] == fid]  # fmt: skip


def test_an_n_grade_chooses_the_method_as_its_ra_does():
    """N6 = Ra 0.8 µm: the fine-finish method OD-025, for a part model saved before too."""
    for n6 in (N6_SAVED, N6_BEFORE):
        d = plan(_turned("OD_CYLINDER", "F1", "left", 0, diameter=40, length=30, finishes=[n6]))
        assert d.features[0].rule_id == "OD-025"
        assert steps(d, "F1")[-1][:3] == ("TURN_OD_FINISH", False, "N6 (Ra 0.8 µm)")


def test_the_step_with_the_tolerance_to_check_is_not_optional():
    """OD-030 makes the finish optional ("skip if roughing already meets IT/Ra"); h9 is on that
    step, so it is required and the skip note goes. A diameter with nothing to check keeps it."""
    h9 = FeatureTolerance(tol_type="fit", fit_code="h9", text="h9")
    d = plan(
        _turned("OD_CYLINDER", "F1", "left", 0, diameter=40, length=30, tolerances=[h9]),
        _turned("OD_CYLINDER", "F2", "left", 30, diameter=30, length=20),
    )
    assert [f.rule_id for f in d.features] == ["OD-030", "OD-030"]
    assert steps(d, "F1")[-1] == ("TURN_OD_FINISH", False, "h9", None)
    finish = steps(d, "F2")[-1]
    assert (finish[0], finish[1], finish[2]) == ("TURN_OD_FINISH", True, None)
    assert finish[3] is not None and finish[3].startswith("Skip if roughing")


def test_a_pocket_floor_finish_makes_the_pocket_finish_required():
    """PK-020 (no Ra limit in its conditions: Ra 3.2 is above PK-010's 1.6): finish optional."""
    ra = FeatureFinish(parameter="Ra", value=3.2, unit="um", text="3.2", text_unit="um")
    d = plan(feat("POCKET", length=40, width=20, depth=5, corner_radius=3, finishes=[ra]))
    assert d.features[0].rule_id == "PK-020"
    assert steps(d, "F1")[-1][:3] == ("POCKET_FINISH", False, "Ra 3.2 µm")
