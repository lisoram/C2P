"""
Confirm a drawing, then find it in a REAL Qdrant by similarity search.
Gemini embeddings are faked (word-hash vectors); Postgres is in memory. A
temporary collection is used and deleted afterwards.

    RUN_LIVE_QDRANT=1 uv run pytest -m live_qdrant
"""

import hashlib
import os
import uuid
from unittest.mock import patch

import httpx
import pytest

from app.core import qdrant as qdrant_module
from app.services.verification.knowledge_base import KnowledgeBase
from tests.fakes import FakeRepo, FakeVerificationRepo, add_extracted, sample_extraction

pytestmark = [
    pytest.mark.live_qdrant,
    pytest.mark.skipif(os.getenv("RUN_LIVE_QDRANT") != "1", reason="needs a running Qdrant"),
]


async def fake_embed(self, text: str) -> list[float]:
    vector = [0.0] * 768
    for word in text.lower().split():
        vector[int(hashlib.sha256(word.strip(";,.()").encode()).hexdigest(), 16) % 768] += 1.0
    return vector


async def test_confirmed_drawing_is_found_by_similarity_search():
    from app.main import app
    from app.services.drawing_repository import get_drawing_repository
    from app.services.verification.knowledge_base import get_knowledge_base
    from app.services.verification.repository import get_verification_repository

    drawings = FakeRepo()
    rows = FakeVerificationRepo(drawings)
    kb = KnowledgeBase(collection=f"c2p_test_{uuid.uuid4().hex[:8]}")
    steel = add_extracted(drawings)
    other_doc = sample_extraction()
    other_doc["material"] = [{"id": "m1", "item_kind": "base_material", "grade": "AL6061",
                              "raw_text": "AL6061", "source": "title_block"}]
    other_doc["threads"], other_doc["gdt"], other_doc["notes"] = [], [], []
    other = add_extracted(drawings, other_doc)

    app.dependency_overrides[get_drawing_repository] = lambda: drawings
    app.dependency_overrides[get_verification_repository] = lambda: rows
    app.dependency_overrides[get_knowledge_base] = lambda: kb
    qdrant_module._client = None  # bind a client to this test's event loop
    try:
        with patch.object(KnowledgeBase, "_embed", fake_embed):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://test") as client:
                for drawing in (steel, other, steel):  # the repeat must not add a point
                    resp = await client.post(f"/api/v1/drawings/{drawing.id}/verification/confirm")
                    assert resp.status_code == 200, resp.text
            found = await kb.search("EN8 harden and temper M8 threads deburr",
                                    steel.owner_id)
        assert found[0]["payload"]["drawing_id"] == str(steel.id)
        assert found[0]["payload"]["verified_json"] == sample_extraction()
        count = await qdrant_module.get_qdrant_client().count(kb.collection)
        assert count.count == 2
    finally:
        await qdrant_module.get_qdrant_client().delete_collection(kb.collection)
        qdrant_module._client = None
        app.dependency_overrides.clear()
