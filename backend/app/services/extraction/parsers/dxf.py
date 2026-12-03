"""
DXF -> JSON summary for Gemini (text input, not vision).

ezdxf reads the CAD entities that carry manufacturing data:
  - TEXT / MTEXT (notes, title-block text, callouts), incl. text inside blocks
  - DIMENSION (measured value, text override, tolerance settings)
  - TOLERANCE (GD&T feature control frames, raw DXF content string)
  - INSERT attributes (title blocks are usually blocks with tag/value attributes)
  - CIRCLE diameters with counts (hole patterns)
from every layout (model space + paper space, where title blocks often live).
Gemini then sorts this into the extraction schema.
"""

import io
import math
import re
from collections import Counter
from typing import Any

import ezdxf
from ezdxf import recover

from app.services.extraction.errors import CadParseError

MAX_ITEMS_PER_LIST = 1500  # keeps very large drawings within Gemini's input budget

# $INSUNITS codes (subset). https://ezdxf.readthedocs.io/en/stable/concepts/units.html
_INSUNITS = {0: "unitless", 1: "inch", 2: "foot", 4: "mm", 5: "cm", 6: "m"}
# DXF special codes as they appear in plain TEXT entities
_SPECIAL = {"%%c": "Ø", "%%C": "Ø", "%%d": "°", "%%D": "°", "%%p": "±", "%%P": "±"}


# AutoCAD GDT font letters used inside TOLERANCE entities ({\Fgdt;j} = position, ...)
_GDT_FONT = {
    "a": "angularity", "b": "perpendicularity", "c": "flatness", "d": "profile_of_surface",
    "e": "circularity", "f": "parallelism", "g": "cylindricity", "h": "circular_runout",
    "i": "symmetry", "j": "position", "k": "profile_of_line", "r": "concentricity",
    "t": "total_runout", "u": "straightness", "n": "Ø", "m": "(MMC)", "l": "(LMC)",
    "s": "(RFS)", "p": "(projected)",
}
_GDT_CODE = re.compile(r"\{\\Fgdt;([a-z])\}")


def _clean(text: str) -> str:
    """Replace DXF special codes; collapse spaces but keep line breaks (one note per line)."""
    for code, char in _SPECIAL.items():
        text = text.replace(code, char)
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def decode_gdt_content(content: str) -> str:
    """'{\\Fgdt;j}%%v{\\Fgdt;n}0.1%%vA' -> 'position | Ø0.1 | A' (raw content is kept too)."""
    out = _GDT_CODE.sub(lambda m: _GDT_FONT.get(m.group(1), f"gdt:{m.group(1)}"), content)
    out = out.replace("%%v", " | ").replace("^J", " / ")
    return _clean(out)


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 4) if math.isfinite(f) else None


def _entity_text(e) -> str:
    kind = e.dxftype()
    if kind == "MTEXT":
        return _clean(e.plain_text())
    if kind in ("TEXT", "ATTRIB", "ATTDEF"):
        return _clean(e.dxf.get("text", ""))
    return ""


def _dimension(d, layout_name: str) -> dict:
    out: dict[str, Any] = {"layout": layout_name, "layer": d.dxf.layer}
    try:
        m = d.get_measurement()
        out["measured"] = _num(m) if not hasattr(m, "x") else None
    except Exception:  # some dimension types can't be measured by ezdxf
        out["measured"] = None
    override = d.dxf.get("text", "")
    if override and override != "<>":
        out["text_override"] = _clean(override)
    try:
        ds = d.override()  # effective dimstyle incl. per-entity overrides
        prefix = ds.get("dimpost", "")
        if prefix:
            out["prefix_suffix"] = _clean(prefix)
        if ds.get("dimtol", 0):
            out["tol_plus"] = _num(ds.get("dimtp", 0))
            out["tol_minus"] = _num(ds.get("dimtm", 0))
        if ds.get("dimlim", 0):
            out["limits_display"] = True
    except Exception:
        pass
    out["dimtype"] = int(d.dimtype)
    return out


def _collect(doc) -> dict:
    texts: list[dict] = []
    dims: list[dict] = []
    gdt_frames: list[dict] = []
    block_attributes: list[dict] = []
    circles: Counter = Counter()

    for layout in doc.layouts:
        lname = layout.name
        for e in layout:
            kind = e.dxftype()
            if kind in ("TEXT", "MTEXT"):
                t = _entity_text(e)
                if t:
                    texts.append({"text": t, "layout": lname, "layer": e.dxf.layer})
            elif kind == "DIMENSION":
                dims.append(_dimension(e, lname))
            elif kind == "TOLERANCE":
                content = e.dxf.get("content", "")
                gdt_frames.append({"content": content, "decoded": decode_gdt_content(content),
                                   "layout": lname, "layer": e.dxf.layer})
            elif kind == "CIRCLE":
                circles[round(2 * e.dxf.radius, 4)] += 1
            elif kind == "INSERT":
                block = e.dxf.name
                attrs = {a.dxf.tag: _clean(a.dxf.text) for a in e.attribs if a.dxf.text}
                if attrs:
                    block_attributes.append({"block": block, "layout": lname, "attributes": attrs})
                # Plain text drawn inside the block (common for title blocks without attributes)
                try:
                    for ve in e.virtual_entities():
                        if ve.dxftype() in ("TEXT", "MTEXT"):
                            t = _entity_text(ve)
                            if t:
                                texts.append({"text": t, "layout": lname, "layer": ve.dxf.layer,
                                              "block": block})
                except Exception:
                    pass  # broken block references shouldn't stop the whole parse
            elif kind == "MULTILEADER":
                try:
                    for ve in e.virtual_entities():
                        if ve.dxftype() == "MTEXT":
                            t = _entity_text(ve)
                            if t:
                                texts.append({"text": t, "layout": lname, "layer": e.dxf.layer,
                                              "leader": True})
                except Exception:
                    pass

    def cap(items: list) -> tuple[list, bool]:
        return items[:MAX_ITEMS_PER_LIST], len(items) > MAX_ITEMS_PER_LIST

    texts, t_trunc = cap(texts)
    dims, d_trunc = cap(dims)
    gdt_frames, g_trunc = cap(gdt_frames)
    block_attributes, b_trunc = cap(block_attributes)

    insunits = doc.header.get("$INSUNITS", 0)
    return {
        "source_format": "DXF",
        "units": {
            "insunits": _INSUNITS.get(insunits, f"code_{insunits}"),
            "measurement": "metric" if doc.header.get("$MEASUREMENT", 1) == 1 else "imperial",
        },
        "texts": texts,
        "dimensions": dims,
        "gdt_frames": gdt_frames,
        "block_attributes": block_attributes,
        "circles": [{"diameter": d, "count": n} for d, n in sorted(circles.items())],
        "truncated": t_trunc or d_trunc or g_trunc or b_trunc,
    }


def summarize_dxf_bytes(data: bytes) -> dict:
    """Parse DXF bytes (ASCII or binary). Raises CadParseError if unreadable."""
    try:
        doc, auditor = recover.read(io.BytesIO(data))
    except (ezdxf.DXFStructureError, ezdxf.DXFError, OSError, UnicodeDecodeError) as exc:
        raise CadParseError(f"Could not read DXF file: {exc}") from exc
    if auditor.has_errors:
        # recover.read already fixed what it could; keep going but note it for Gemini/logs
        summary = _collect(doc)
        summary["parser_warnings"] = len(auditor.errors)
        return summary
    return _collect(doc)
