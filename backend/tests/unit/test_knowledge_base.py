"""Embedding text and the Qdrant point. Gemini and Qdrant are mocked."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.verification import knowledge_base as kb_module
from app.services.verification.serialize import MAX_EMBED_CHARS, to_embedding_text
from tests.fakes import sample_extraction


def test_text_uses_corrected_values_and_skips_title_block_dimensions():
    doc = sample_extraction()
    doc["dimensions"][0]["value"] = 25  # corrected; raw_text still says 20
    doc["dimensions"][1]["source"] = "title_block"
    text = to_embedding_text(doc)
    assert text.startswith("Material: EN8 (material EN8 steel)")
    assert "diameter 25 mm" in text and "1x45" not in text
    assert "position 0.1 diameter zone datum A" in text


def test_text_is_capped():
    doc = sample_extraction()
    doc["unclassified"] = [{"raw_text": "x" * 50_000, "source": "notes_area"}]
    assert len(to_embedding_text(doc)) == MAX_EMBED_CHARS


def clients(vector):
    gemini = MagicMock()
    gemini.aio.models.embed_content = AsyncMock(
        return_value=SimpleNamespace(embeddings=[SimpleNamespace(values=vector)]))
    qdrant = AsyncMock()
    return gemini, qdrant


async def upsert(gemini, qdrant):
    point = uuid.uuid4()
    with (patch.object(kb_module, "get_gemini_client", return_value=gemini),
          patch.object(kb_module, "get_qdrant_client", return_value=qdrant)):
        await kb_module.KnowledgeBase().upsert_verified(
            verification_id=point, drawing_id=uuid.uuid4(), file_name="part.png",
            file_type="png", verified_at="2026-12-03T22:00:00+05:30",
            verified_json=sample_extraction())
    return point


async def test_point_id_payload_and_embedding_request():
    gemini, qdrant = clients([0.1] * 768)
    point = await upsert(gemini, qdrant)
    call = gemini.aio.models.embed_content.await_args.kwargs
    assert call["model"] == "gemini-embedding-2"
    assert call["contents"].startswith("title: part.png | text: Material:")
    assert call["config"].output_dimensionality == 768
    stored = qdrant.upsert.await_args.kwargs["points"][0]
    assert stored.id == str(point)
    assert stored.payload["kind"] == "verified_drawing"
    assert stored.payload["embedding_model"] == "gemini-embedding-2"
    assert stored.payload["embedding_dims"] == 768
    assert {"drawing_id", "verification_id", "file_name", "file_type", "verified_at",
            "verified_json"} <= set(stored.payload)
    assert qdrant.upsert.await_args.kwargs["wait"] is True


@pytest.mark.parametrize("failure", ["wrong_size", "gemini", "qdrant"])
async def test_every_failure_is_a_knowledge_base_error(failure):
    gemini, qdrant = clients([0.1] * (5 if failure == "wrong_size" else 768))
    if failure == "gemini":
        gemini.aio.models.embed_content.side_effect = RuntimeError("quota")
    if failure == "qdrant":
        qdrant.upsert.side_effect = ConnectionError("refused")
    with pytest.raises(kb_module.KnowledgeBaseError):
        await upsert(gemini, qdrant)
