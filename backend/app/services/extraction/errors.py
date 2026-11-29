"""
Extraction failure types. Each carries the error_code stored on drawings.error_code,
so a DWG conversion problem is never confused with a Gemini problem.
"""


class ExtractionError(Exception):
    code = "EXTRACTION_FAILED"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ConversionError(ExtractionError):
    """DWG/DWT -> DXF conversion via ODA File Converter failed (or converter missing)."""
    code = "DWG_CONVERSION_FAILED"


class CadParseError(ExtractionError):
    """The DXF or STEP file could not be read (corrupt or unsupported content)."""
    code = "CAD_PARSE_FAILED"


class ModelError(ExtractionError):
    """Gemini call failed, returned nothing, or returned JSON that fails the schema."""
    code = "EXTRACTION_FAILED"
