"""
Readable text form of a verified drawing, used as the embedding input.

Built from the structured fields as well as raw_text: a reviewer may correct a
value without rewriting the original text. The most important sections come
first, and the text is capped to stay within the model's input limit
(gemini-embedding-2: 8192 tokens). The full data is always in the point payload.
"""

MAX_EMBED_CHARS = 16_000


def _num(value) -> str:
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _words(*parts) -> str:
    return " ".join(str(p) for p in parts if p not in (None, ""))


def _with_raw(structured: str, item: dict) -> str:
    raw = item.get("raw_text", "")
    if not structured:
        return raw
    return f"{raw} ({structured})" if raw else structured


def _material(m: dict) -> str:
    if m.get("item_kind") == "heat_treatment":
        hardness = "-".join(_num(m[k]) for k in ("hardness_min", "hardness_max") if k in m)
        text = _words("heat treatment", m.get("process"),
                      _words(hardness, m.get("hardness_unit")) if hardness else None)
    else:
        text = _words("material", m.get("grade"), m.get("family"), m.get("condition"))
    return _with_raw(text, m)


def _feature(f: dict) -> str:
    return _with_raw(f"{f.get('count')}x {f.get('feature_type')}", f)


def _dimension(d: dict) -> str:
    value = _num(d["value"]) if "value" in d else None
    second = f"x {_num(d['secondary_value'])} deg" if "secondary_value" in d else None
    return _with_raw(_words(d.get("dim_type"), value, d.get("unit"), second), d)


def _tolerance(t: dict) -> str:
    limits = " ".join(f"{k} {_num(t[k])}" for k in ("upper", "lower") if k in t)
    return _with_raw(_words(t.get("tol_type"), t.get("fit_code"), t.get("standard"), limits), t)


def _gdt(g: dict) -> str:
    if g.get("kind") == "datum":
        return _with_raw(_words("datum", g.get("datum_label")), g)
    value = _num(g["value"]) if "value" in g else None
    zone = "diameter zone" if g.get("diameter_zone") else None
    modifier = g.get("modifier") if g.get("modifier") != "none" else None
    datums = "datum " + " ".join(g["datums"]) if g.get("datums") else None
    return _with_raw(_words(g.get("symbol"), value, zone, modifier, datums), g)


def _thread(t: dict) -> str:
    size = _num(t["nominal_diameter"]) if "nominal_diameter" in t else None
    pitch = f"pitch {_num(t['pitch'])}" if "pitch" in t else None
    tpi = f"{_num(t['tpi'])} tpi" if "tpi" in t else None
    return _with_raw(_words(t.get("standard"), t.get("kind"), size, pitch, tpi,
                            t.get("tol_class")), t)


def _finish(s: dict) -> str:
    value = _num(s["value"]) if "value" in s else None
    return _with_raw(_words(s.get("scope"), s.get("parameter"), value, s.get("unit"),
                            s.get("process")), s)


# (section, heading, formatter), most important first
_SECTIONS = (
    ("material", "Material", _material),
    ("features", "Features", _feature),
    ("dimensions", "Dimensions", _dimension),
    ("tolerances", "Tolerances", _tolerance),
    ("gdt", "GD&T", _gdt),
    ("threads", "Threads", _thread),
    ("surface_finish", "Surface finish", _finish),
    ("notes", "Notes", lambda n: _with_raw(n.get("note_type", ""), n)),
    ("metadata", "Title block", lambda m: _with_raw(m.get("key", ""), m)),
    ("unclassified", "Other", lambda u: u.get("raw_text", "")),
)


def to_embedding_text(verified_json: dict) -> str:
    lines = []
    for key, heading, fmt in _SECTIONS:
        items = verified_json.get(key) or []
        if key == "dimensions":  # title-block "dimensions" are not dimensions of the part
            items = [d for d in items if d.get("source") != "title_block"]
        if items:
            lines.append(f"{heading}: " + "; ".join(fmt(item) for item in items))
    return "\n".join(lines)[:MAX_EMBED_CHARS]
