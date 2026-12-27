"""
Migrations and the real SQL (insert-if-absent, revision check, row lock) against a
REAL Postgres. Creates a temporary database and drops it afterwards; the
application database is not touched.

    RUN_LIVE_POSTGRES=1 LIVE_POSTGRES_PORT=5433 uv run pytest -m live_postgres
"""

import asyncio
import os
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.timeutils import now_ist
from app.schemas.verification import PatchOperation, PatchRequest
from app.services import drawing_repository
from app.services.verification import repository
from app.services.verification.service import VerificationService
from tests.fakes import FakeKnowledgeBase, sample_extraction

pytestmark = [
    pytest.mark.live_postgres,
    pytest.mark.skipif(os.getenv("RUN_LIVE_POSTGRES") != "1", reason="needs a running Postgres"),
]

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def database():
    name = f"c2p_test_{uuid.uuid4().hex[:8]}"
    port = int(os.getenv("LIVE_POSTGRES_PORT", "5432"))
    with patch.object(settings, "POSTGRES_PORT", port):
        with patch.object(settings, "POSTGRES_DB", "postgres"):
            admin = create_engine(settings.postgres_dsn_sync, isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        try:
            # alembic/env.py calls fileConfig, which would silence the app loggers for
            # every later test
            with patch.object(settings, "POSTGRES_DB", name), patch("logging.config.fileConfig"):
                config = Config(str(BACKEND / "alembic.ini"))
                config.set_main_option("script_location", str(BACKEND / "alembic"))
                command.upgrade(config, "head")
                command.downgrade(config, "0002")
                command.upgrade(config, "head")
                yield settings.postgres_dsn_async
        finally:
            with admin.connect() as conn:
                conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
            admin.dispose()


async def test_repository_against_real_postgres(database):
    engine = create_async_engine(database, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    with (patch.object(drawing_repository, "AsyncSessionLocal", sessions),
          patch.object(repository, "AsyncSessionLocal", sessions)):
        drawings = drawing_repository.DrawingRepository()
        repo = repository.VerificationRepository()
        drawing = await drawings.create(file_name="a.png", file_type="png", mongo_file_id="x",
                                       owner_id=None)
        await drawings.save_extraction(drawing.id, {"dimensions": []}, {})
        extraction = await drawings.get_latest_extraction(drawing.id)

        # two first GETs at once -> one row
        created = await asyncio.gather(*[
            repo.create_if_absent(drawing_id=drawing.id, extraction_id=extraction.id,
                                  verified_json={"n": 0}, status="pending")
            for _ in range(2)])
        row = created[0]
        assert created[1].id == row.id and row.revision == 1

        # two edits from the same revision -> exactly one wins
        edits = await asyncio.gather(*[
            repo.update_draft(row.id, expected_revision=1, verified_json={"n": n},
                              status="pending")
            for n in (1, 2)])
        assert sum(e is not None for e in edits) == 1
        assert (await repo.get_by_drawing(drawing.id)).revision == 2

        # a failed confirm rolls everything back
        with pytest.raises(RuntimeError):
            async with repo.locked(row.id) as lock:
                await lock.confirm(verified_by="anonymous", verified_at=now_ist())
                raise RuntimeError("knowledge base down")
        assert (await repo.get_by_drawing(drawing.id)).status == "pending"
        assert (await drawings.get(drawing.id)).status == "extracted"

        # an edit arriving during a confirm waits for the lock, then changes nothing
        async with repo.locked(row.id) as lock:
            late = asyncio.create_task(repo.update_draft(
                row.id, expected_revision=2, verified_json={"n": 9}, status="pending"))
            await asyncio.sleep(0.5)
            assert not late.done()
            await lock.confirm(verified_by="anonymous", verified_at=now_ist())
        assert await late is None
        final = await repo.get_by_drawing(drawing.id)
        assert final.status == "confirmed" and final.revision == 2
        assert (await drawings.get(drawing.id)).status == "verified"

        # the service on real rows: seed, edit, confirm, confirm again
        second = await drawings.create(file_name="b.png", file_type="png", mongo_file_id="y",
                                      owner_id=None)
        await drawings.save_extraction(second.id, sample_extraction(), {})
        service, kb = VerificationService(drawings, repo), FakeKnowledgeBase()
        assert (await service.get(second.id)).revision == 1
        edited = await service.patch(second.id, PatchRequest(expected_revision=1, operations=[
            PatchOperation(op="replace", path="/dimensions/0/value", value=25)]))
        assert edited.revision == 2 and edited.verified_json["dimensions"][0]["value"] == 25
        confirmed = await service.confirm(second.id, 2, kb, verified_by="Test User")
        again = await service.confirm(second.id, None, kb, verified_by="Test User")
        assert confirmed.model_dump(mode="json") == again.model_dump(mode="json")
        assert confirmed.status == "confirmed" and kb.calls == 1
        assert confirmed.model_dump(mode="json")["verified_at"].endswith("+05:30")
        assert (await drawings.get_latest_extraction(second.id)).raw_json == sample_extraction()
    await engine.dispose()
