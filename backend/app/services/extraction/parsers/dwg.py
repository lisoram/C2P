"""
DWG / DWT -> DXF via ODA File Converter (external program, installed separately).

ODA CLI (folder based):
    ODAFileConverter <in_dir> <out_dir> <out_version> <out_type> <recurse> <audit> [filter]
e.g. ODAFileConverter in out ACAD2018 DXF 0 1 "*.DWG"

A .dwt template uses the same binary format as .dwg, so it is copied in as
input.DWG and converted the same way.

Every failure (converter not configured, missing, timed out, produced nothing)
raises ConversionError -> drawings.error_code = DWG_CONVERSION_FAILED. It never
crashes the service.
"""

import subprocess
import tempfile
from pathlib import Path

from app.services.extraction.errors import ConversionError

ODA_TIMEOUT_S = 120
OUTPUT_VERSION = "ACAD2018"


def convert_to_dxf(data: bytes, oda_path: str | None, timeout_s: int = ODA_TIMEOUT_S) -> bytes:
    if not oda_path:
        raise ConversionError(
            "ODA File Converter is not configured. Set ODA_CONVERTER_PATH in backend/.env."
        )
    exe = Path(oda_path)
    if not exe.is_file():
        raise ConversionError(f"ODA File Converter not found at ODA_CONVERTER_PATH={oda_path}")

    with tempfile.TemporaryDirectory(prefix="c2p_oda_") as tmp:
        in_dir, out_dir = Path(tmp, "in"), Path(tmp, "out")
        in_dir.mkdir()
        out_dir.mkdir()
        (in_dir / "input.DWG").write_bytes(data)

        cmd = [str(exe), str(in_dir), str(out_dir), OUTPUT_VERSION, "DXF", "0", "1", "*.DWG"]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout_s, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ConversionError(f"ODA File Converter timed out after {timeout_s}s") from exc
        except OSError as exc:
            raise ConversionError(f"Could not start ODA File Converter: {exc}") from exc

        dxf_files = list(out_dir.glob("*.dxf")) + list(out_dir.glob("*.DXF"))
        if not dxf_files:
            # ODA writes per-file problems to <name>.err in the output folder
            err_text = " ".join(
                p.read_text(errors="replace").strip() for p in out_dir.glob("*.err")
            )
            stderr = proc.stderr.decode(errors="replace").strip()
            detail = err_text or stderr or f"exit code {proc.returncode}, no output"
            raise ConversionError(f"ODA File Converter produced no DXF: {detail[:500]}")
        return dxf_files[0].read_bytes()
