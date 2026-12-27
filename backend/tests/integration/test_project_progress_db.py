"""
The status and next step a project's table shows, and its "updated" time, from real rows:
verification, then part model, then plan. Skipped when Postgres cannot be reached.
"""

import asyncio
import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.v1.projects import stage_of
from app.services import project_repository


@pytest.mark.parametrize(
    "status, model, plan, expected",
    [
        ("uploaded", False, False, ("reading", "wait")),
        ("failed", False, False, ("failed", "upload_again")),
        ("extracted", False, False, ("to_verify", "verify")),
        ("verified", False, False, ("verified", "part_model")),
        ("verified", True, False, ("verified", "process_plan")),
        ("verified", True, True, ("planned", "see_reports")),
    ],
)
def test_stage(status, model, plan, expected):
    assert stage_of(status, model, plan) == expected


@pytest.fixture
def world(db, tooling_db, monkeypatch):
    """A user with a project holding one verified drawing, all dated 2026-01-01."""
    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    monkeypatch.setattr(project_repository, "AsyncSessionLocal",
                        async_sessionmaker(engine, expire_on_commit=False))
    ids = {k: uuid.uuid4() for k in ("user", "project", "drawing", "extraction", "verification")}
    old = "2026-01-01T10:00:00+05:30"
    db.execute("INSERT INTO users (id, name, email, password_hash) VALUES (%s, 'p', %s, 'x')",
               (ids["user"], f"{ids['user'].hex}@example.com"))
    db.execute("INSERT INTO projects (id, owner_id, name, created_at, updated_at)"
               " VALUES (%s, %s, 'Pump', %s, %s)", (ids["project"], ids["user"], old, old))
    db.execute(
        "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at,"
        " owner_id, project_id) VALUES (%s, 'a.png', 'png', 'x', 'verified', %s, %s, %s)",
        (ids["drawing"], old, ids["user"], ids["project"]))
    db.execute("INSERT INTO extractions (id, drawing_id, raw_json, checks_json, extracted_at)"
               " VALUES (%s, %s, '{}', '{}', %s)", (ids["extraction"], ids["drawing"], old))
    db.execute(
        "INSERT INTO verifications (id, drawing_id, extraction_id, verified_json, status,"
        " confirmed_version, created_at, updated_at)"
        " VALUES (%s, %s, %s, '{}', 'confirmed', 1, %s, %s)",
        (ids["verification"], ids["drawing"], ids["extraction"], old, old))
    db.execute("INSERT INTO verification_versions (id, verification_id, version, verified_json,"
               " verified_at) VALUES (gen_random_uuid(), %s, 1, '{}', %s)",
               (ids["verification"], old))
    yield ids
    with db.transaction():  # finished plans refuse deletion, even through their drawing
        db.execute("ALTER TABLE process_plans DISABLE TRIGGER process_plans_final_is_final")
        db.execute("DELETE FROM drawings WHERE id = %s", (ids["drawing"],))
        db.execute("ALTER TABLE process_plans ENABLE TRIGGER process_plans_final_is_final")
    db.execute("DELETE FROM projects WHERE id = %s", (ids["project"],))
    db.execute("DELETE FROM users WHERE id = %s", (ids["user"],))
    asyncio.run(engine.dispose())


def _read(world):
    repo = project_repository.ProjectRepository()

    async def go():
        return await repo.drawings(world["project"]), await repo.list_owned(world["user"])

    (row,), (found,) = asyncio.run(go())
    stage = stage_of(row.drawing.status, row.part_model_confirmed, row.plan_approved)
    return stage, found.drawing_count, found.updated_at.astimezone().date().isoformat()


def test_a_drawing_moves_along_and_the_project_is_updated(db, world):
    def part_model(version, confirmed, when):
        model = uuid.uuid4()
        db.execute(
            "INSERT INTO part_models (id, drawing_id, verification_id, verification_version,"
            " version, features_json, stock_json, status, generated_by, created_at, updated_at,"
            " confirmed_at) VALUES (%s, %s, %s, 1, %s, '{}', '{}', %s, 'gemini', %s, %s, %s)",
            (model, world["drawing"], world["verification"], version,
             "confirmed" if confirmed else "draft", when, when, when if confirmed else None))
        return model

    assert _read(world) == (("verified", "part_model"), 1, "2026-01-01")
    part_model(1, False, "2026-02-01T12:00:00+05:30")
    assert _read(world) == (("verified", "part_model"), 1, "2026-02-01")
    model = part_model(2, True, "2026-03-01T12:00:00+05:30")
    assert _read(world) == (("verified", "process_plan"), 1, "2026-03-01")

    def plan(version, status, when):
        approved, discarded = status == "approved", status == "discarded"
        db.execute(
            "INSERT INTO process_plans (id, drawing_id, version, status, part_model_id,"
            " part_model_version, shop_code, planned_at, generated_json, plan_json, approved_at,"
            " approval_json, discarded_at, created_at, updated_at) VALUES"
            " (gen_random_uuid(), %s, %s, %s, %s, 2, 'DEV-SHARED', %s, '{}', '{}', %s, %s, %s,"
            " %s, %s)",
            (world["drawing"], version, status, model, when, when if approved else None,
             "{}" if approved else None, when if discarded else None, when, when))

    plan(1, "discarded", "2026-04-01T12:00:00+05:30")
    plan(2, "draft", "2026-04-02T12:00:00+05:30")
    assert _read(world) == (("verified", "process_plan"), 1, "2026-04-02")
    plan(3, "approved", "2026-05-01T12:00:00+05:30")
    assert _read(world) == (("planned", "see_reports"), 1, "2026-05-01")
