"""
Completes /openapi.json for frontend type generation. Documentation only: it
changes no request or response.

`raw_json` and `verified_json` are plain objects at runtime (stored data is
returned untouched), but they are documented as ExtractionResult.
"""

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.schemas.extraction import ExtractionResult

_REF = "#/components/schemas/{model}"
_EXTRACTION_FIELDS = (("ExtractionOut", "raw_json"), ("VerificationOut", "verified_json"))


def build_openapi(app: FastAPI) -> dict:
    spec = get_openapi(title=app.title, version=app.version, description=app.description,
                       routes=app.routes)
    components = spec["components"]["schemas"]
    extraction = ExtractionResult.model_json_schema(ref_template=_REF)
    components.update(extraction.pop("$defs"))
    components["ExtractionResult"] = extraction
    for model, field in _EXTRACTION_FIELDS:
        components[model]["properties"][field] = {"$ref": _REF.format(model="ExtractionResult")}
    spec["components"]["schemas"] = dict(sorted(components.items()))
    return spec


def install_openapi(app: FastAPI) -> None:
    def custom_openapi() -> dict:
        if app.openapi_schema is None:
            app.openapi_schema = build_openapi(app)
        return app.openapi_schema

    app.openapi = custom_openapi
