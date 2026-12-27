"""
Module 2.5, Step 1: the stock_catalog and part_models tables (migration 0006) on the
migrated + seeded test database. Run with RUN_LIVE_POSTGRES=1.
"""

import importlib.util
import json
import uuid
from pathlib import Path

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

import app.models.drawing  # noqa: F401  registers the app's models on Base.metadata
import app.models.part_model  # noqa: F401
import app.models.verification  # noqa: F401
from app.core.db import Base
from app.db.tooling import include_object

pytestmark = pytest.mark.usefixtures("tooling_db")

PART_TABLES = {"stock_catalog", "part_models"}


# ── stock_catalog ────────────────────────────────────────────────────────────
def test_stock_catalog_has_the_sample_sizes(db):
    rows = db.execute(
        "SELECT shape, material_code, count(*) FROM stock_catalog GROUP BY 1, 2 ORDER BY 2, 1"
    ).fetchall()
    assert rows == [
        ("block", "AL_6061_T6", 4),
        ("plate", "AL_6061_T6", 2),
        ("round_bar", "AL_6061_T6", 3),
        ("block", "AL_6082_T6", 1),
        ("round_bar", "AL_6082_T6", 1),
        ("round_bar", "EN3B_C20", 2),
        ("round_bar", "EN8_C40", 2),
        ("block", "MS_E250", 3),
        ("plate", "MS_E250", 2),
    ]
    assert db.execute("SELECT bool_and(available) FROM stock_catalog").fetchone()[0]


def test_every_stock_material_is_a_tooling_material(db):
    """No foreign key (see migration 0006), so this test is the check."""
    missing = db.execute(
        "SELECT DISTINCT material_code FROM stock_catalog s "
        "WHERE NOT EXISTS (SELECT 1 FROM materials m WHERE m.material_code = s.material_code)"
    ).fetchall()
    assert missing == []


def test_stock_ids_are_the_same_in_every_database(db):
    """Ids come from the row content (uuid5), not from random UUIDs."""
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "0006_m2_5_part_model.py"
    spec = importlib.util.spec_from_file_location("m0006", path)  # name starts with a digit
    m0006 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m0006)
    expected = {m0006.stock_id(s, c, d) for s, c, d in m0006.SAMPLE_STOCK}
    actual = {row[0] for row in db.execute("SELECT id FROM stock_catalog")}
    assert actual == expected


@pytest.mark.parametrize(
    "shape, dimensions",
    [
        ("block", {"x": 10, "y": 10}),  # z missing
        ("block", {"x": 10, "y": 10, "z": 0}),  # not positive
        ("block", {"x": 10, "y": 10, "z": "5"}),  # not a number
        ("plate", {"x": 10, "y": 10, "z": 5, "unit": "mm"}),  # extra key
        ("round_bar", {"x": 10, "y": 10, "z": 5}),  # bar needs diameter + length
        ("round_bar", {"diameter": 20}),
        ("block", {"diameter": 20, "length": 50}),
        ("sheet", {"x": 10, "y": 10, "z": 1}),  # unknown shape
    ],
)
def test_stock_catalog_rejects_bad_rows(db, shape, dimensions):
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(
            "INSERT INTO stock_catalog (id, shape, material_code, dimensions) "
            "VALUES (gen_random_uuid(), %s, 'AL_6061_T6', %s)",
            (shape, json.dumps(dimensions)),
        )


def test_stock_catalog_rejects_a_duplicate_size(db):
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute(
            "INSERT INTO stock_catalog (id, shape, material_code, dimensions) VALUES "
            "(gen_random_uuid(), 'block', 'AL_6061_T6', '{\"z\": 30, \"x\": 75, \"y\": 50}')"
        )


def test_tooling_reset_leaves_the_stock_catalog_alone(tooling_db, db):
    from scripts.tooling_db import run

    before = db.execute("SELECT count(*) FROM stock_catalog").fetchone()[0]
    assert run("load", ["--reset"], dsn=tooling_db.dsn) == 0
    assert db.execute("SELECT count(*) FROM stock_catalog").fetchone()[0] == before > 0


# ── part_models ──────────────────────────────────────────────────────────────
FEATURES = {"material": "AL_6061_T6", "bounding_box": None, "features": [], "unassigned_facts": []}
STOCK = {
    "shape": "block",
    "dimensions": {"x": 66, "y": 46, "z": 26, "unit": "mm"},
    "material": "AL_6061_T6",
    "source": "suggested",
    "allowance_per_side_mm": 3,
}


@pytest.fixture
def verified_drawing(db):
    """A drawing with a confirmed verification snapshot (version 1). Removed afterwards."""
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


def insert_part_model(
    db, drawing, version=1, *, verification_version=1, status="draft", stock=None, confirmed=False
):
    drawing_id, verification_id = drawing
    return db.execute(
        "INSERT INTO part_models (id, drawing_id, verification_id, verification_version, "
        "version, features_json, stock_json, status, generated_by, created_at, updated_at, "
        "confirmed_at) VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s, %s, 'gemini', "
        "now(), now(), CASE WHEN %s THEN now() END) RETURNING id",
        (
            drawing_id,
            verification_id,
            verification_version,
            version,
            json.dumps(FEATURES),
            json.dumps(stock) if stock else None,
            status,
            confirmed,
        ),
    ).fetchone()[0]


def test_part_model_versions_are_unique_per_drawing(db, verified_drawing):
    insert_part_model(db, verified_drawing, 1)
    insert_part_model(db, verified_drawing, 2)
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert_part_model(db, verified_drawing, 2)
    with pytest.raises(psycopg.errors.CheckViolation):
        insert_part_model(db, verified_drawing, 0)


def test_part_model_needs_a_confirmed_verification_snapshot(db, verified_drawing):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        insert_part_model(db, verified_drawing, verification_version=2)


def test_part_model_status_values(db, verified_drawing):
    with pytest.raises(psycopg.errors.CheckViolation):
        insert_part_model(db, verified_drawing, status="pending")
    insert_part_model(db, verified_drawing, 1, status="blocked_missing_fields")


def test_confirmed_needs_confirmed_at_and_stock(db, verified_drawing):
    with pytest.raises(psycopg.errors.CheckViolation):  # confirmed_at missing
        insert_part_model(db, verified_drawing, status="confirmed", stock=STOCK)
    with pytest.raises(psycopg.errors.CheckViolation):  # confirmed_at on a draft
        insert_part_model(db, verified_drawing, status="draft", confirmed=True)
    with pytest.raises(psycopg.errors.CheckViolation):  # no stock
        insert_part_model(db, verified_drawing, status="confirmed", confirmed=True)
    insert_part_model(db, verified_drawing, status="confirmed", stock=STOCK, confirmed=True)


def test_a_draft_can_be_edited_and_then_confirmed(db, verified_drawing):
    part_id = insert_part_model(db, verified_drawing)
    db.execute(
        "UPDATE part_models SET stock_json = %s, revision = revision + 1 WHERE id = %s",
        (json.dumps(STOCK), part_id),
    )
    db.execute(
        "UPDATE part_models SET status = 'confirmed', confirmed_at = now() WHERE id = %s",
        (part_id,),
    )
    assert db.execute(
        "SELECT status, revision FROM part_models WHERE id = %s", (part_id,)
    ).fetchone() == ("confirmed", 2)


@pytest.mark.parametrize(
    "change",
    [
        "status = 'draft', confirmed_at = NULL",
        "features_json = '{}'",
        "stock_json = NULL",
        "revision = revision",
    ],  # even a no-op update is refused
)
def test_a_confirmed_part_model_cannot_be_changed(db, verified_drawing, change):
    part_id = insert_part_model(
        db, verified_drawing, status="confirmed", stock=STOCK, confirmed=True
    )
    with pytest.raises(psycopg.errors.IntegrityConstraintViolation, match="cannot be changed"):
        db.execute(f"UPDATE part_models SET {change} WHERE id = %s", (part_id,))


def test_deleting_the_drawing_removes_its_part_models(db, verified_drawing):
    insert_part_model(db, verified_drawing, status="confirmed", stock=STOCK, confirmed=True)
    insert_part_model(db, verified_drawing, 2)
    db.execute("DELETE FROM drawings WHERE id = %s", (verified_drawing[0],))
    assert (
        db.execute(
            "SELECT count(*) FROM part_models WHERE drawing_id = %s", (verified_drawing[0],)
        ).fetchone()[0]
        == 0
    )


def test_part_model_times_are_stored_with_time_zone(db):
    rows = db.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'part_models' "
        "AND data_type = 'timestamp with time zone' ORDER BY column_name"
    ).fetchall()
    assert [r[0] for r in rows] == ["confirmed_at", "created_at", "updated_at"]


# ── Step 2: the schema vocabularies match the tooling database ───────────────
def test_feature_types_and_required_params_match_the_tooling_db(db):
    from app.schemas.part_model import FEATURE_TYPES, REQUIRED_PARAMS

    rows = db.execute("SELECT feature_type, required_attributes FROM feature_types").fetchall()
    assert set(FEATURE_TYPES) == {r[0] for r in rows}
    assert {t: set(req) for t, req in REQUIRED_PARAMS.items()} == {r[0]: set(r[1]) for r in rows}


def test_optional_params_and_names_match_the_tooling_db(db):
    from app.schemas.part_model import FEATURE_TYPE_NAMES, OPTIONAL_PARAMS

    rows = db.execute("SELECT feature_type, name, optional_attributes FROM feature_types")
    rows = rows.fetchall()
    assert {t: set(o) for t, o in OPTIONAL_PARAMS.items()} == {r[0]: set(r[2]) for r in rows}
    assert FEATURE_TYPE_NAMES == {r[0]: r[1] for r in rows}


def test_params_are_exactly_the_tooling_attributes(db):
    from app.schemas.part_model import PARAM_NAMES

    attributes = db.execute(
        "SELECT DISTINCT unnest(required_attributes || optional_attributes) FROM feature_types"
    ).fetchall()
    assert set(PARAM_NAMES) == {r[0] for r in attributes}


def test_every_material_code_fits_the_schema_pattern(db):
    from pydantic import TypeAdapter

    from app.schemas.part_model import MaterialCode

    adapter = TypeAdapter(MaterialCode)
    for (code,) in db.execute("SELECT material_code FROM materials"):
        adapter.validate_python(code)


def test_rotational_types_are_the_tooling_rotational_domain(db):
    from app.schemas.part_model import ROTATIONAL_TYPES

    rows = db.execute("SELECT feature_type FROM feature_types WHERE domain = 'rotational'")
    assert ROTATIONAL_TYPES == {r[0] for r in rows}


# ── Step 3: the suggestion on the seeded catalogue ───────────────────────────
def seeded_catalog(db) -> list[dict]:
    rows = db.execute(
        "SELECT id, shape, material_code, dimensions, available FROM stock_catalog"
    ).fetchall()
    return [dict(zip(("id", "shape", "material_code", "dimensions", "available"), r)) for r in rows]


@pytest.mark.parametrize(
    "bbox, material, round_part, expected",
    [
        ((60, 40, 20), "AL_6061_T6", False, ("block", {"x": 75, "y": 50, "z": 30})),  # spec
        ((180, 120, 5), "AL_6061_T6", False, ("plate", {"x": 200, "y": 150, "z": 12})),
        ((30, 30, 90), "AL_6061_T6", True, ("round_bar", {"diameter": 40, "length": 150})),
        ((80, 60, 30), "MS_E250", False, ("block", {"x": 100, "y": 75, "z": 40})),
        ((40, 40, 180), "EN8_C40", True, ("round_bar", {"diameter": 63, "length": 250})),
    ],
)
def test_suggestion_from_the_seeded_catalogue(db, bbox, material, round_part, expected):
    from app.core.config import settings
    from app.schemas.part_model import BoundingBox
    from app.services.part_model.stock import suggest_stock

    s = suggest_stock(
        BoundingBox(x=bbox[0], y=bbox[1], z=bbox[2]),
        material,
        seeded_catalog(db),
        settings.STOCK_ALLOWANCE_PER_SIDE_MM,
        round_part=round_part,
    )
    assert s.status == "suggested"
    assert (s.stock.shape, s.stock.dimensions.model_dump(exclude={"unit"})) == expected
    row = db.execute(
        "SELECT material_code, available FROM stock_catalog WHERE id = %s", (s.stock.catalog_id,)
    ).fetchone()
    assert row == (material, True)


def test_seeded_catalogue_flags(db):
    from app.schemas.part_model import BoundingBox
    from app.services.part_model.stock import suggest_stock

    catalog = seeded_catalog(db)
    big = suggest_stock(BoundingBox(x=500, y=40, z=20), "AL_6061_T6", catalog, 3, round_part=False)
    assert big.status == "no_stock_fits"
    other = suggest_stock(BoundingBox(x=10, y=10, z=10), "AL_7075_T6", catalog, 3, round_part=False)
    assert other.status == "no_stock_fits" and "no block or plate of AL_7075_T6" in other.reason


# ── ORM models match the migration ──────────────────────────────────────────
def test_models_match_the_migration(tooling_db):
    engine = create_engine(tooling_db.dsn.replace("postgresql://", "postgresql+psycopg2://", 1))
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"include_object": include_object})
            diffs = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()

    assert [d for d in diffs if any(t in repr(d) for t in PART_TABLES)] == []
