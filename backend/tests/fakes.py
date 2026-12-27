"""In-memory stand-ins for Postgres, GridFS and the knowledge base."""

import copy
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

from app.core.timeutils import now_ist
from tests.logins import TEST_USER_ID


class FakeProjects:
    """The test user's one project, for tests that upload."""

    def __init__(self):
        self.id = uuid.uuid4()

    async def get(self, project_id):
        return SimpleNamespace(id=self.id, owner_id=TEST_USER_ID) if project_id == self.id else None


class FakeRepo:
    def __init__(self):
        self.drawings: dict[uuid.UUID, SimpleNamespace] = {}
        self.extractions: list[SimpleNamespace] = []

    def add(self, **fields) -> SimpleNamespace:
        d = SimpleNamespace(
            id=fields.get("id", uuid.uuid4()),
            owner_id=fields.get("owner_id", TEST_USER_ID),
            project_id=fields.get("project_id"),
            file_name=fields.get("file_name", "part.png"),
            file_type=fields.get("file_type", "png"),
            mongo_file_id=fields.get("mongo_file_id", "f" * 24),
            status=fields.get("status", "uploaded"),
            error_code=fields.get("error_code"),
            error_detail=fields.get("error_detail"),
            extracted_at=fields.get("extracted_at"),
            created_at=fields.get("created_at", now_ist()),
        )
        self.drawings[d.id] = d
        return d

    async def create(self, *, file_name, file_type, mongo_file_id, owner_id, project_id=None):
        return self.add(file_name=file_name, file_type=file_type, mongo_file_id=mongo_file_id,
                        owner_id=owner_id, project_id=project_id)

    async def list_owned(self, owner_id, project_id=None):
        mine = [d for d in self.drawings.values()
                if d.owner_id == owner_id and project_id in (None, d.project_id)]
        return sorted(mine, key=lambda d: d.created_at, reverse=True)

    async def get(self, drawing_id):
        return self.drawings.get(drawing_id)

    async def get_latest_extraction(self, drawing_id):
        rows = [e for e in self.extractions if e.drawing_id == drawing_id]
        return rows[-1] if rows else None

    async def save_extraction(self, drawing_id, raw_json, checks_json):
        d = self.drawings.get(drawing_id)
        if d is None or d.status != "uploaded":
            return False
        d.status, d.extracted_at = "extracted", now_ist()
        self.extractions.append(SimpleNamespace(
            id=uuid.uuid4(), drawing_id=drawing_id, raw_json=raw_json,
            checks_json=checks_json, extracted_at=d.extracted_at))
        return True

    async def mark_failed(self, drawing_id, error_code, error_detail):
        d = self.drawings.get(drawing_id)
        if d is None or d.status != "uploaded":
            return False
        d.status, d.error_code, d.error_detail = "failed", error_code, error_detail
        return True

    async def fail_stale_uploads(self, older_than: timedelta, error_detail):
        n = 0
        for d in self.drawings.values():
            if d.status == "uploaded" and d.created_at < now_ist() - older_than:
                d.status, d.error_code, d.error_detail = "failed", "INTERRUPTED", error_detail
                n += 1
        return n


class FakeStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    async def save(self, file_name, data, content_type):
        file_id = uuid.uuid4().hex[:24]
        self.files[file_id] = data
        return file_id

    async def read(self, file_id):
        return self.files[file_id]

    async def delete(self, file_id):
        self.files.pop(file_id, None)


class _FakeLock:
    def __init__(self, repo, row):
        self.repo, self.row = repo, row

    async def confirm(self, *, verified_by, verified_at):
        version = (self.row.confirmed_version or 0) + 1
        self.repo.versions.setdefault(self.row.id, []).append(SimpleNamespace(
            version=version, verified_json=copy.deepcopy(self.row.verified_json),
            verified_by=verified_by, verified_at=verified_at))
        self.row.confirmed_version = version
        self.row.status, self.row.verified_by = "confirmed", verified_by
        self.row.verified_at = self.row.updated_at = verified_at
        self.repo.drawings.drawings[self.row.drawing_id].status = "verified"
        return version

    async def discard(self):
        latest = next(v for v in self.repo.versions[self.row.id]
                      if v.version == self.row.confirmed_version)
        self.row.verified_json = copy.deepcopy(latest.verified_json)
        self.row.verified_by, self.row.verified_at = latest.verified_by, latest.verified_at
        self.row.status, self.row.revision = "confirmed", self.row.revision + 1
        self.row.updated_at = now_ist()


class FakeVerificationRepo:
    """Rows are copied on the way in and out, so only repository calls change state."""

    def __init__(self, drawings: FakeRepo):
        self.drawings = drawings
        self.rows: dict[uuid.UUID, SimpleNamespace] = {}  # by drawing_id
        self.versions: dict[uuid.UUID, list[SimpleNamespace]] = {}  # by verification id
        self.writes = 0

    async def get_by_drawing(self, drawing_id):
        return copy.deepcopy(self.rows.get(drawing_id))

    async def create_if_absent(self, *, drawing_id, extraction_id, verified_json, status):
        if drawing_id not in self.rows:
            now = now_ist()
            self.writes += 1
            self.rows[drawing_id] = SimpleNamespace(
                id=uuid.uuid4(), drawing_id=drawing_id, extraction_id=extraction_id,
                verified_json=copy.deepcopy(verified_json), revision=1, status=status,
                confirmed_version=None, verified_by=None, verified_at=None,
                created_at=now, updated_at=now)
        return await self.get_by_drawing(drawing_id)

    async def update_draft(self, verification_id, *, expected_revision, verified_json, status):
        row = self._by_id(verification_id)
        if row.revision != expected_revision or row.status == "confirmed":
            return None
        self.writes += 1
        row.verified_json, row.status = copy.deepcopy(verified_json), status
        row.revision, row.updated_at = expected_revision + 1, now_ist()
        return copy.deepcopy(row)

    async def set_status(self, verification_id, revision, status):
        row = self._by_id(verification_id)
        if row.revision == revision and row.status != "confirmed":
            row.status = status

    async def reopen(self, verification_id, *, status, expected_revision):
        row = self._by_id(verification_id)
        if row.status != "confirmed" or (
                expected_revision is not None and row.revision != expected_revision):
            return None
        self.writes += 1
        row.status, row.revision, row.updated_at = status, row.revision + 1, now_ist()
        return copy.deepcopy(row)

    async def list_versions(self, verification_id):
        return copy.deepcopy(sorted(self.versions.get(verification_id, []),
                                    key=lambda v: -v.version))

    async def get_version(self, verification_id, version):
        return copy.deepcopy(next((v for v in self.versions.get(verification_id, [])
                                   if v.version == version), None))

    async def list_with_drawings(self, owner_id, project_id=None):
        mine = [r for r in self.rows.values()
                if self.drawings.drawings[r.drawing_id].owner_id == owner_id
                and project_id in (None, self.drawings.drawings[r.drawing_id].project_id)]
        rows = sorted(mine, key=lambda r: r.updated_at, reverse=True)
        return [(copy.deepcopy(r), self.drawings.drawings[r.drawing_id]) for r in rows]

    @asynccontextmanager
    async def locked(self, verification_id):
        row = self._by_id(verification_id)
        working = copy.deepcopy(row)
        drawing = self.drawings.drawings[row.drawing_id]
        status_before = drawing.status
        try:
            yield _FakeLock(self, working)
        except BaseException:
            drawing.status = status_before  # rollback
            raise
        self.rows[row.drawing_id] = working

    def _by_id(self, verification_id):
        return next(r for r in self.rows.values() if r.id == verification_id)


class FakeKnowledgeBase:
    def __init__(self):
        self.points: dict[uuid.UUID, dict] = {}
        self.calls = 0
        self.error: Exception | None = None

    async def upsert_verified(self, **point):
        self.calls += 1
        if self.error:
            raise self.error
        self.points[point["verification_id"]] = copy.deepcopy(point)


def add_extracted(repo: FakeRepo, raw_json: dict | None = None) -> SimpleNamespace:
    """A drawing with a stored extraction, ready to be verified."""
    drawing = repo.add(status="extracted", extracted_at=now_ist())
    repo.extractions.append(SimpleNamespace(
        id=uuid.uuid4(), drawing_id=drawing.id,
        raw_json=sample_extraction() if raw_json is None else raw_json,
        checks_json={"rules_version": "3", "priorities": {}, "flags": [], "excluded_items": []},
        extracted_at=drawing.extracted_at))
    return drawing


def sample_extraction() -> dict:
    """A clean, fully-specified extraction (should produce no flags except none)."""
    return {
        "metadata": [{"key": "units", "raw_text": "ALL DIMENSIONS IN mm", "source": "title_block"}],
        "material": [
            {"id": "m1", "item_kind": "base_material", "family": "steel", "grade": "EN8",
             "raw_text": "EN8", "source": "title_block"},
            {"id": "m2", "item_kind": "heat_treatment", "process": "harden_and_temper",
             "hardness_min": 28, "hardness_max": 32, "hardness_unit": "HRC",
             "raw_text": "HARDEN & TEMPER 28-32 HRC", "source": "title_block"},
        ],
        "notes": [
            {"id": "n1", "note_type": "manufacturing", "raw_text": "DEBURR", "source": "notes_area"},
            {"id": "n2", "note_type": "marking", "raw_text": "MARK PART NO.", "source": "notes_area"},
        ],
        "features": [
            {"id": "f1", "feature_type": "bore", "count": 1, "raw_text": "Ø20 H7",
             "source": "drawing_area"},
            {"id": "f2", "feature_type": "threaded_hole", "count": 4, "raw_text": "4X M8x1.25",
             "source": "drawing_area"},
        ],
        "dimensions": [
            {"id": "d1", "dim_type": "diameter", "value": 20, "unit": "mm", "feature_ref": "f1",
             "raw_text": "Ø20 H7", "source": "drawing_area"},
            {"id": "d2", "dim_type": "chamfer", "value": 1, "secondary_value": 45, "unit": "mm",
             "raw_text": "1x45°", "source": "drawing_area"},
        ],
        "tolerances": [
            {"id": "t1", "tol_type": "fit", "fit_code": "H7", "dimension_ref": "d1",
             "raw_text": "H7", "source": "drawing_area"},
            {"id": "t2", "tol_type": "general", "standard": "ISO 2768-m",
             "raw_text": "ISO 2768-m", "source": "title_block"},
        ],
        "gdt": [
            {"id": "g1", "kind": "frame", "symbol": "position", "value": 0.1,
             "diameter_zone": True, "datums": ["A"], "feature_ref": "f2",
             "raw_text": "⌖ Ø0.1 A", "source": "drawing_area"},
            {"id": "g2", "kind": "datum", "datum_label": "A", "raw_text": "A",
             "source": "drawing_area"},
        ],
        "threads": [
            {"id": "th1", "standard": "metric", "kind": "internal", "nominal_diameter": 8,
             "pitch": 1.25, "feature_ref": "f2", "raw_text": "4X M8x1.25-6H",
             "source": "drawing_area"},
        ],
        "surface_finish": [
            {"id": "s1", "scope": "surface", "parameter": "Ra", "value": 0.8, "unit": "um",
             "feature_ref": "f1", "raw_text": "Ra 0.8", "source": "drawing_area"},
            {"id": "s2", "scope": "general", "parameter": "Ra", "value": 3.2, "unit": "um",
             "raw_text": "Ra 3.2", "source": "title_block"},
        ],
        "unclassified": [],
        "p1_check": {k: "found" for k in (
            "material", "heat_treatment", "manufacturing_notes", "features",
            "dimensions", "tolerances", "gdt", "threads")},
    }
