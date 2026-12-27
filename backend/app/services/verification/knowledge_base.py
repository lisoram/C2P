"""
The knowledge base: verified drawings as vectors in Qdrant.

One point per verification, with point id = verification id, so a retried confirm
overwrites instead of duplicating, and confirming an edited version replaces the
previous version's point (the payload's `version` says which one is stored).

Each point carries its drawing owner's `owner_id`, and search() returns only the points of
the owner it is given, so one user's drawings can't reach another's answers.

gemini-embedding-2 has no task_type field; the task is written into the text:
  stored document:  "title: {file name} | text: {content}"
  search query:     "task: search result | query: {question}"
"""

import uuid

from google.genai import types
from qdrant_client.models import FieldCondition, Filter, MatchValue, PointStruct

from app.core.config import settings
from app.core.gemini import get_gemini_client
from app.core.qdrant import ensure_collection, get_qdrant_client
from app.services.verification.serialize import to_embedding_text

POINT_KIND = "verified_drawing"
EMBED_TIMEOUT_MS = 30_000


class KnowledgeBaseError(Exception):
    """Embedding or Qdrant failed; nothing may be treated as stored."""


class KnowledgeBase:
    def __init__(self, collection: str | None = None) -> None:
        self.collection = collection or settings.QDRANT_COLLECTION

    async def _embed(self, text: str) -> list[float]:
        response = await get_gemini_client().aio.models.embed_content(
            model=settings.GEMINI_EMBEDDING_MODEL,
            contents=text,
            config=types.EmbedContentConfig(
                output_dimensionality=settings.QDRANT_VECTOR_SIZE,
                http_options=types.HttpOptions(timeout=EMBED_TIMEOUT_MS),
            ),
        )
        values = response.embeddings[0].values if response.embeddings else None
        if not values or len(values) != settings.QDRANT_VECTOR_SIZE:
            raise KnowledgeBaseError(
                f"Embedding model returned {len(values or [])} values, "
                f"expected {settings.QDRANT_VECTOR_SIZE}")
        return list(values)

    async def upsert_verified(
        self, *, verification_id: uuid.UUID, drawing_id: uuid.UUID, file_name: str,
        file_type: str, verified_at: str, verified_json: dict, owner_id: uuid.UUID | None,
        version: int = 1,
    ) -> None:
        try:
            text = f"title: {file_name} | text: {to_embedding_text(verified_json)}"
            vector = await self._embed(text)
            client = get_qdrant_client()
            await ensure_collection(client, self.collection)
            await client.upsert(
                collection_name=self.collection,
                wait=True,  # searchable as soon as confirm returns
                points=[PointStruct(
                    id=str(verification_id),
                    vector=vector,
                    payload={
                        "kind": POINT_KIND,
                        # None: a drawing nobody owns, which no search returns
                        "owner_id": str(owner_id) if owner_id else None,
                        "drawing_id": str(drawing_id),
                        "verification_id": str(verification_id),
                        "file_name": file_name,
                        "file_type": file_type,
                        "verified_at": verified_at,
                        "version": version,
                        "embedding_model": settings.GEMINI_EMBEDDING_MODEL,
                        "embedding_dims": settings.QDRANT_VECTOR_SIZE,
                        "verified_json": verified_json,
                    },
                )],
            )
        except KnowledgeBaseError:
            raise
        except Exception as exc:
            raise KnowledgeBaseError(f"{type(exc).__name__}: {exc}") from exc

    async def search(self, question: str, owner_id: uuid.UUID, limit: int = 5) -> list[dict]:
        """This owner's verified drawings most similar to `question`: [{score, payload}]."""
        if owner_id is None:
            raise ValueError("search() needs the owner whose drawings may be returned")
        try:
            vector = await self._embed(f"task: search result | query: {question}")
            found = await get_qdrant_client().query_points(
                collection_name=self.collection,
                query=vector,
                limit=limit,
                query_filter=Filter(must=[
                    FieldCondition(key="kind", match=MatchValue(value=POINT_KIND)),
                    FieldCondition(key="owner_id", match=MatchValue(value=str(owner_id))),
                ]),
                with_payload=True,
            )
        except KnowledgeBaseError:
            raise
        except Exception as exc:
            raise KnowledgeBaseError(f"{type(exc).__name__}: {exc}") from exc
        return [{"score": p.score, "payload": p.payload} for p in found.points]


def get_knowledge_base() -> KnowledgeBase:
    """FastAPI dependency (overridden in tests)."""
    return KnowledgeBase()
