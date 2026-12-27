"""
Module 4, Phase A on the migrated + seeded test database: the rule book read from the
tooling tables is the seed's, and a drawing's confirmed part model gives its operations.
Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import asyncio
import json
import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.errors import AppError
from app.services.process_plan.repository import ProcessPlanRepository
from app.services.process_plan.service import operations_for_drawing, plan_for_drawing
from tests.process_plan_seed import seed_book

PART = {
    "material": {"material_code": "EN8_C40", "raw_text": "EN8", "source_refs": []},
    "bounding_box": {"x": 60, "y": 40, "z": 20},
    "features": [
        {
            "id": "F1",
            "type": "THREADED_HOLE",
            "params": {"thread_designation": "M8x1.25-6H", "depth": 16, "through": False},
            "location": {"face": "top"},
            "quantity": 2,
            "confidence": "high",
            "origin": "user",
        }
    ],
}
STOCK = {
    "shape": "block",
    "dimensions": {"x": 66, "y": 46, "z": 26},
    "material_code": "EN8_C40",
    "source": "user",
}


def _call(tooling_db, fn):
    async def go():
        engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
        try:
            return await fn(ProcessPlanRepository(async_sessionmaker(engine)))
        finally:
            await engine.dispose()

    return asyncio.run(go())


@pytest.fixture
def drawing(db):
    """A drawing with a confirmed verification snapshot; removed afterwards."""
    drawing_id, extraction_id, verification_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.execute(
        "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at) "
        "VALUES (%s, 'part.png', 'png', 'test', 'verified', now())",
        (drawing_id,),
    )
    db.execute(
        "INSERT INTO extractions (id, drawing_id, raw_json, checks_json, extracted_at) "
        "VALUES (%s, %s, '{}', '{}', now())",
        (extraction_id, drawing_id),
    )
    db.execute(
        "INSERT INTO verifications (id, drawing_id, extraction_id, verified_json, status, "
        "confirmed_version, verified_at, created_at, updated_at) "
        "VALUES (%s, %s, %s, '{}', 'confirmed', 1, now(), now(), now())",
        (verification_id, drawing_id, extraction_id),
    )
    db.execute(
        "INSERT INTO verification_versions (id, verification_id, version, verified_json, "
        "verified_at) VALUES (gen_random_uuid(), %s, 1, '{}', now())",
        (verification_id,),
    )
    yield drawing_id, verification_id
    db.execute("DELETE FROM drawings WHERE id = %s", (drawing_id,))


def _insert(db, drawing, version, *, confirmed, features=PART):
    drawing_id, verification_id = drawing
    db.execute(
        "INSERT INTO part_models (id, drawing_id, verification_id, verification_version, "
        "version, features_json, stock_json, status, generated_by, created_at, updated_at, "
        "confirmed_at) VALUES (gen_random_uuid(), %s, %s, 1, %s, %s, %s, %s, 'gemini', now(), "
        "now(), CASE WHEN %s THEN now() END)",
        (drawing_id, verification_id, version, json.dumps(features), json.dumps(STOCK),
         "confirmed" if confirmed else "draft", confirmed),
    )  # fmt: skip


def test_rule_book_from_the_database_is_the_seed(tooling_db):
    book = _call(tooling_db, lambda repo: repo.rulebook())
    assert book.key() == seed_book().key()


def test_material_group_from_the_database(tooling_db):
    m = _call(tooling_db, lambda repo: repo.material("EN8_C40"))
    assert (m.material_code, m.iso_group) == ("EN8_C40", "P")
    assert _call(tooling_db, lambda repo: repo.material("NOT_A_MATERIAL")) is None


def test_tapped_hole_from_a_confirmed_part_model(tooling_db, db, drawing):
    _insert(db, drawing, 1, confirmed=True)
    result = _call(tooling_db, lambda repo: operations_for_drawing(repo, drawing[0]))
    assert (result.part_model_version, result.iso_group) == (1, "P")
    f1 = result.features[0]
    assert (f1.rule_id, f1.quantity, f1.needs_review) == ("THR-050", 2, False)
    assert [o.operation for o in f1.operations] == ["SPOT_DRILL", "DRILL", "COUNTERSINK", "TAP"]


def test_a_newer_draft_is_not_used(tooling_db, db, drawing):
    _insert(db, drawing, 1, confirmed=True)
    draft = {**PART, "features": [{**PART["features"][0], "type": "HOLE",
                                   "params": {"diameter": 10}}]}  # fmt: skip
    _insert(db, drawing, 2, confirmed=False, features=draft)
    result = _call(tooling_db, lambda repo: operations_for_drawing(repo, drawing[0]))
    assert result.part_model_version == 1
    assert result.features[0].feature_type == "THREADED_HOLE"


def test_only_a_draft_is_409(tooling_db, db, drawing):
    _insert(db, drawing, 1, confirmed=False)
    with pytest.raises(AppError) as err:
        _call(tooling_db, lambda repo: operations_for_drawing(repo, drawing[0]))
    assert (err.value.status_code, err.value.code) == (409, "PART_MODEL_NOT_CONFIRMED")


def test_no_part_model_is_404(tooling_db, drawing):
    with pytest.raises(AppError) as err:
        _call(tooling_db, lambda repo: operations_for_drawing(repo, drawing[0]))
    assert (err.value.status_code, err.value.code) == (404, "PART_MODEL_NOT_FOUND")


def test_plan_for_a_drawing_has_setups_and_step_numbers(tooling_db, db, drawing):
    """Phases A-C through the service, in the default shop (DEV-SHARED: empty in the test
    database, so every step is outsource and every operation has a machine warning)."""
    _insert(db, drawing, 1, confirmed=True)
    plan = _call(tooling_db, lambda repo: plan_for_drawing(repo, drawing[0]))
    assert plan.shop_code == "DEV-SHARED"
    assert [(s.number, s.kind, s.label, s.feature_ids) for s in plan.setups] == [
        (1, "milling", "top face", ["F1"])
    ]
    steps = plan.features[0].operations
    assert [(o.step_no, o.setup_no, o.operation) for o in steps] == [
        (10, 1, "SPOT_DRILL"), (20, 1, "DRILL"), (30, 1, "COUNTERSINK"), (40, 1, "TAP"),
    ]  # fmt: skip
    assert {o.status for o in steps} == {"outsource"}
    assert plan.warnings[-1].startswith("Stock preparation is not in the part model")
    assert sum(w.startswith("No machine owned in shop DEV-SHARED") for w in plan.warnings) == 4


def test_plan_in_an_unknown_shop_is_404(tooling_db, db, drawing):
    _insert(db, drawing, 1, confirmed=True)
    with pytest.raises(AppError) as err:
        _call(tooling_db, lambda repo: plan_for_drawing(repo, drawing[0], "NO-SUCH-SHOP"))
    assert (err.value.status_code, err.value.code) == (404, "SHOP_NOT_FOUND")


def test_a_hardened_part_is_planned_in_group_h(tooling_db, db, drawing):
    hard = {
        **PART,
        "material": {
            **PART["material"],
            "heat_treatment": {"hardness_min": 50, "hardness_unit": "HRC"},
        },
    }
    _insert(db, drawing, 1, confirmed=True, features=hard)
    plan = _call(tooling_db, lambda repo: plan_for_drawing(repo, drawing[0]))
    assert (plan.material_code, plan.iso_group) == ("EN8_C40", "H")
    assert sum("planned as hardened steel" in w for w in plan.warnings) == 1
