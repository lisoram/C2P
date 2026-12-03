"""In-memory stand-ins for Postgres (DrawingRepository) and GridFS (FileStorage)."""

import uuid
from datetime import timedelta
from types import SimpleNamespace

from app.core.timeutils import now_ist


class FakeRepo:
    def __init__(self):
        self.drawings: dict[uuid.UUID, SimpleNamespace] = {}
        self.extractions: list[SimpleNamespace] = []

    def add(self, **fields) -> SimpleNamespace:
        d = SimpleNamespace(
            id=fields.get("id", uuid.uuid4()),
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

    async def create(self, *, file_name, file_type, mongo_file_id):
        return self.add(file_name=file_name, file_type=file_type, mongo_file_id=mongo_file_id)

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
