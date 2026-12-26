"""Service rules: revision conflicts, idempotent confirm, rollback."""

from unittest.mock import patch

import pytest

from app.core.config import settings
from app.core.errors import AppError
from app.schemas.verification import PatchOperation, PatchRequest
from app.services.verification.knowledge_base import KnowledgeBaseError
from app.services.verification.service import VerificationService
from tests.fakes import FakeKnowledgeBase, FakeRepo, FakeVerificationRepo, add_extracted


@pytest.fixture
def env():
    drawings = FakeRepo()
    rows = FakeVerificationRepo(drawings)
    return VerificationService(drawings, rows), drawings, rows, add_extracted(drawings)


def edit(revision, value):
    return PatchRequest(expected_revision=revision, operations=[
        PatchOperation(op="replace", path="/dimensions/0/value", value=value)])


async def test_stale_revision_reports_current_state_and_writes_nothing(env):
    service, _, rows, drawing = env
    await service.patch(drawing.id, edit(1, 21))
    writes = rows.writes
    with pytest.raises(AppError) as caught:
        await service.patch(drawing.id, edit(1, 99))
    assert caught.value.code == "STALE_REVISION"
    assert caught.value.details["current"]["revision"] == 2
    assert rows.writes == writes
    assert rows.rows[drawing.id].verified_json["dimensions"][0]["value"] == 21


async def test_write_lost_between_read_and_update_is_stale(env):
    service, _, rows, drawing = env
    await service.get(drawing.id)

    async def someone_else_won(*args, **kwargs):
        return None

    with patch.object(rows, "update_draft", someone_else_won):
        with pytest.raises(AppError) as caught:
            await service.patch(drawing.id, edit(1, 21))
    assert caught.value.code == "STALE_REVISION"


async def test_confirm_twice_embeds_once(env):
    service, drawings, rows, drawing = env
    kb = FakeKnowledgeBase()
    first = await service.confirm(drawing.id, None, kb, verified_by="Asha")
    second = await service.confirm(drawing.id, None, kb, verified_by="Asha")
    assert first == second
    assert (kb.calls, len(kb.points), len(rows.rows)) == (1, 1, 1)
    assert drawings.drawings[drawing.id].status == "verified"
    assert first.verified_by == "Asha" and first.can_confirm is False
    assert list(kb.points) == [first.verification_id]


async def test_knowledge_base_failure_rolls_back(env):
    service, drawings, rows, drawing = env
    kb = FakeKnowledgeBase()
    kb.error = KnowledgeBaseError("down")
    with pytest.raises(AppError) as caught:
        await service.confirm(drawing.id, None, kb, verified_by="Asha")
    assert (caught.value.status_code, caught.value.code) == (503, "KNOWLEDGE_BASE_UNAVAILABLE")
    assert rows.rows[drawing.id].status == "pending"
    assert rows.rows[drawing.id].verified_at is None
    assert drawings.drawings[drawing.id].status == "extracted"
    kb.error = None
    assert (await service.confirm(drawing.id, None, kb, verified_by="Asha")).status == "confirmed"


async def test_confirm_with_old_revision_is_stale(env):
    service, _, _, drawing = env
    await service.patch(drawing.id, edit(1, 21))
    kb = FakeKnowledgeBase()
    with pytest.raises(AppError) as caught:
        await service.confirm(drawing.id, 1, kb, verified_by="Asha")
    assert caught.value.code == "STALE_REVISION" and kb.calls == 0


async def test_get_stores_status_after_required_fields_change(env):
    service, _, rows, drawing = env
    await service.get(drawing.id)
    with patch.object(settings, "REQUIRED_FIELDS", ["unclassified"]):
        out = await service.get(drawing.id)
    assert out.status == "blocked_missing_fields" and out.revision == 1
    assert rows.rows[drawing.id].status == "blocked_missing_fields"


# ── GD&T re-check reads: copied into a new draft; a disagreement blocks confirm ──
async def test_a_re_check_disagreement_blocks_confirm_until_checked(env):
    service, drawings, _, _ = env
    drawing = add_extracted(drawings)
    drawings.extractions[-1].checks_json["gdt_recheck"] = {"results": [
        {"frame_id": "g1", "first_read": "position", "recheck": "concentricity", "agree": False}]}
    draft = await service.get(drawing.id)
    assert draft.verified_json["gdt"][0]["recheck_symbol"] == "concentricity"
    assert "recheck_symbol" not in drawings.extractions[-1].raw_json["gdt"][0]
    assert draft.status == "blocked_missing_fields" and draft.can_confirm is False
    assert [c.code for c in draft.checks if c.blocking] == ["GDT_SYMBOL_MISMATCH"]
    kb = FakeKnowledgeBase()
    with pytest.raises(AppError) as caught:
        await service.confirm(drawing.id, None, kb, verified_by="Asha")
    assert caught.value.code == "P1_DATA_MISSING" and kb.calls == 0
    assert [c["code"] for c in caught.value.details["checks"]] == ["GDT_SYMBOL_MISMATCH"]
    # the reviewer checks the first read on the drawing: no longer blocked
    out = await service.patch(drawing.id, PatchRequest(expected_revision=1, operations=[
        PatchOperation(op="add", path="/gdt/0/symbol_checked", value="position")]))
    assert out.status == "pending" and out.can_confirm is True
    confirmed = await service.confirm(drawing.id, None, kb, verified_by="Asha")
    assert confirmed.status == "confirmed" and kb.calls == 1
