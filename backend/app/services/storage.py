"""
Raw drawing files in MongoDB GridFS (bucket "drawings").
Postgres keeps only the GridFS ObjectId (as a string) in drawings.mongo_file_id.
Reuses the shared Motor client from app.core.mongo.
"""

import io

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorGridFSBucket

from app.core.mongo import get_db

BUCKET_NAME = "drawings"


class FileStorage:
    def _bucket(self) -> AsyncIOMotorGridFSBucket:
        return AsyncIOMotorGridFSBucket(get_db(), bucket_name=BUCKET_NAME)

    async def save(self, file_name: str, data: bytes, content_type: str | None) -> str:
        file_id = await self._bucket().upload_from_stream(
            file_name,
            io.BytesIO(data),
            metadata={"content_type": content_type},
        )
        return str(file_id)

    async def read(self, file_id: str) -> bytes:
        buf = io.BytesIO()
        await self._bucket().download_to_stream(ObjectId(file_id), buf)
        return buf.getvalue()

    async def delete(self, file_id: str) -> None:
        await self._bucket().delete(ObjectId(file_id))


def get_file_storage() -> FileStorage:
    """FastAPI dependency (overridden in tests)."""
    return FileStorage()
