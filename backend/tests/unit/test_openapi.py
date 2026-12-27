"""The committed openapi.json (used to generate frontend types) must be current."""

import json
from pathlib import Path

COMMITTED = Path(__file__).resolve().parents[3] / "frontend" / "lib" / "api" / "openapi.json"


def spec():
    from app.main import app

    return app.openapi()


def test_committed_openapi_matches_a_fresh_export():
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(spec())), (
        "frontend/lib/api/openapi.json is out of date. "
        "Run: cd backend && uv run python scripts/export_openapi.py")


def test_stored_json_is_documented_as_extraction_result():
    schemas = spec()["components"]["schemas"]
    ref = {"$ref": "#/components/schemas/ExtractionResult"}
    assert schemas["ExtractionOut"]["properties"]["raw_json"] == ref
    assert schemas["VerificationOut"]["properties"]["verified_json"] == ref
    assert "DimensionItem" in schemas


def test_every_route_has_a_response_model_and_the_error_envelope():
    envelope = {"$ref": "#/components/schemas/ErrorEnvelope"}
    for path, methods in spec()["paths"].items():
        for method, operation in methods.items():
            responses = operation["responses"]
            code, success = next((c, r) for c, r in responses.items() if c.startswith("2"))
            if code == "204":                                 # No Content: no body by definition
                assert "content" not in success, (method, path)
            elif path.endswith("/pdf"):                       # Module 4 process sheet: a file
                assert list(success["content"]) == ["application/pdf"], (method, path)
            elif path.endswith("/preview/pages/{page}"):      # a drawing page: a picture
                assert sorted(success["content"]) == ["image/jpeg", "image/png"], (method, path)
            else:
                assert success["content"]["application/json"]["schema"], (method, path)
            for code, response in responses.items():
                if not code.startswith("2"):
                    assert response["content"]["application/json"]["schema"] == envelope, (
                        method, path, code)
    assert "HTTPValidationError" not in spec()["components"]["schemas"]


def test_every_ref_resolves():
    full = spec()
    names = set(full["components"]["schemas"])
    refs = [part.split('"')[0] for part in json.dumps(full).split("#/components/schemas/")[1:]]
    assert set(refs) <= names


def test_status_phrases_do_not_depend_on_python_version():
    descriptions = {r["description"] for path in spec()["paths"].values()
                    for op in path.values() for r in op["responses"].values()}
    assert "Unprocessable Content" in descriptions
    assert not descriptions & {"Unprocessable Entity", "Request Entity Too Large"}
