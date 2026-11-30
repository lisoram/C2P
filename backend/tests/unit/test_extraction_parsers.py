"""Unit tests for file-type routing and the DXF / DWG / STEP parsers (no network)."""

import io
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from app.services.extraction.errors import CadParseError, ConversionError
from app.services.extraction.file_types import detect_file_type
from app.services.extraction.parsers import dwg, dxf, step


# ── File types ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name, file_type, route", [
    ("a.jpeg", "jpeg", "vision"), ("a.JPG", "jpeg", "vision"), ("a.png", "png", "vision"),
    ("a.pdf", "pdf", "vision"), ("a.dxf", "dxf", "dxf"), ("a.dwg", "dwg", "dwg"),
    ("a.dwt", "dwt", "dwg"), ("a.step", "step", "step"), ("a.STP", "step", "step"),
])
def test_detect_file_type(name, file_type, route):
    info = detect_file_type(name)
    assert (info.file_type, info.route) == (file_type, route)


@pytest.mark.parametrize("name", ["a.txt", "a.exe", "noext", "", "a.dxf.zip"])
def test_unsupported_file_types(name):
    assert detect_file_type(name) is None


# ── DXF ──────────────────────────────────────────────────────────────────────
def _make_dxf() -> bytes:
    import ezdxf
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_circle((10, 10), 4)
    msp.add_circle((30, 10), 4)
    msp.add_text("MATERIAL: EN8 %%c20 H7", dxfattribs={"layer": "NOTES"})
    msp.add_mtext("1. DEBURR ALL EDGES\\P2. ZINC PLATE")
    msp.add_linear_dim(base=(0, 20), p1=(0, 0), p2=(50, 0),
                       override={"dimtol": 1, "dimtp": 0.1, "dimtm": 0.1}).render()
    blk = doc.blocks.new("TITLE")
    blk.add_text("SHAFT ADAPTER")
    blk.add_attdef("DWGNO", (0, 0))
    msp.add_blockref("TITLE", (100, 0)).add_attrib("DWGNO", "C2P-0001")
    msp.new_entity("TOLERANCE", dxfattribs={"content": "{\\Fgdt;j}%%v{\\Fgdt;n}0.1%%vA"})
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode()


def test_dxf_summary_contains_manufacturing_data():
    s = dxf.summarize_dxf_bytes(_make_dxf())
    texts = [t["text"] for t in s["texts"]]
    assert s["units"]["insunits"] == "mm"
    assert "MATERIAL: EN8 Ø20 H7" in texts                     # %%c decoded
    assert "1. DEBURR ALL EDGES\n2. ZINC PLATE" in texts       # MTEXT lines kept
    assert any(t.get("block") == "TITLE" and t["text"] == "SHAFT ADAPTER" for t in s["texts"])
    assert s["block_attributes"][0]["attributes"] == {"DWGNO": "C2P-0001"}
    assert s["dimensions"][0]["measured"] == 50.0
    assert s["dimensions"][0]["tol_plus"] == 0.1
    assert s["gdt_frames"][0]["decoded"] == "position | Ø0.1 | A"
    assert s["circles"] == [{"diameter": 8.0, "count": 2}]
    assert s["truncated"] is False


def test_corrupt_dxf_raises_cad_parse_error():
    with pytest.raises(CadParseError):
        dxf.summarize_dxf_bytes(b"this is not a dxf")


# ── DWG (ODA converter mocked: it's an external program) ─────────────────────
def test_dwg_without_converter_configured():
    with pytest.raises(ConversionError, match="not configured"):
        dwg.convert_to_dxf(b"x", None)


def test_dwg_converter_path_missing(tmp_path):
    with pytest.raises(ConversionError, match="not found"):
        dwg.convert_to_dxf(b"x", str(tmp_path / "nope.exe"))


def test_dwg_conversion_success(tmp_path):
    exe = tmp_path / "ODAFileConverter.exe"
    exe.write_bytes(b"")

    def fake_run(cmd, **kwargs):
        assert cmd[3:8] == ["ACAD2018", "DXF", "0", "1", "*.DWG"]
        assert Path(cmd[1], "input.DWG").read_bytes() == b"dwg-bytes"
        Path(cmd[2], "input.dxf").write_bytes(b"dxf-bytes")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    with patch.object(dwg.subprocess, "run", side_effect=fake_run):
        assert dwg.convert_to_dxf(b"dwg-bytes", str(exe)) == b"dxf-bytes"


def test_dwg_conversion_no_output_reports_err_file(tmp_path):
    exe = tmp_path / "ODAFileConverter.exe"
    exe.write_bytes(b"")

    def fake_run(cmd, **kwargs):
        Path(cmd[2], "input.dwg.err").write_text("Unsupported file version")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    with patch.object(dwg.subprocess, "run", side_effect=fake_run):
        with pytest.raises(ConversionError, match="Unsupported file version"):
            dwg.convert_to_dxf(b"x", str(exe))


def test_dwg_conversion_timeout(tmp_path):
    exe = tmp_path / "ODAFileConverter.exe"
    exe.write_bytes(b"")
    with patch.object(dwg.subprocess, "run",
                      side_effect=subprocess.TimeoutExpired(cmd="oda", timeout=1)):
        with pytest.raises(ConversionError, match="timed out"):
            dwg.convert_to_dxf(b"x", str(exe), timeout_s=1)


# ── STEP (real OpenCascade) ──────────────────────────────────────────────────
def _make_step(tmp_path) -> bytes:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    box = BRepPrimAPI_MakeBox(50.0, 30.0, 10.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(25, 15, -1), gp_Dir(0, 0, 1)), 5.0, 12.0)
    part = BRepAlgoAPI_Cut(box, hole.Shape()).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(part, STEPControl_AsIs)
    path = tmp_path / "part.step"
    writer.Write(str(path))
    return path.read_bytes()


def test_step_summary_reads_geometry(tmp_path):
    s = step.summarize_step_bytes(_make_step(tmp_path))
    assert s["units"] == "mm"
    assert s["solids"] == 1
    assert s["bounding_box"] == {"x": 50.0, "y": 30.0, "z": 10.0}
    assert s["planar_faces"] == 6
    assert s["cylindrical_faces"] == [{"diameter": 10.0, "faces": 1}]


def test_corrupt_step_raises_cad_parse_error():
    with pytest.raises(CadParseError):
        step.summarize_step_bytes(b"ISO-10303-21; not really")


@pytest.mark.parametrize("data, expected", [
    (b"\x89PNG\r\n\x1a\n....", "image/png"),          # PNG renamed to .jpeg (sample 2.jpeg)
    (b"\xff\xd8\xff\xe0....", "image/jpeg"),
    (b"%PDF-1.7 ...", "application/pdf"),
    (b"unknown bytes", "image/jpeg"),                 # unrecognised -> extension's type
])
def test_sniff_vision_mime(data, expected):
    from app.services.extraction.file_types import sniff_vision_mime
    assert sniff_vision_mime(data, "image/jpeg") == expected


def test_renamed_png_is_sent_as_png():
    import asyncio
    from app.services.extraction import service
    part = asyncio.run(service.build_model_input("jpeg", "2.jpeg", b"\x89PNG\r\n\x1a\nxxxx"))[0]
    assert part.inline_data.mime_type == "image/png"
