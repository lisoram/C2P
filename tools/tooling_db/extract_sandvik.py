"""Usage: python -I scripts/extract_sandvik.py <catalogue.pdf> reference/sandvik_2026_02_raw.jsonl   (then gzip -9 it)

Extract metric ordering-code tables from the Sandvik Coromant 'Latest cutting tools 2026.02' PDF.
Output: raw JSON lines, one per tool row, with family title, page, ISO-group suitability, grade and ISO 13399 params."""
import json, re, sys
import pdfplumber

PDF, OUT = sys.argv[1], sys.argv[2]
ISO = set("PMKNSH")
FAMILY_RE = re.compile(r"(Coro\w*®?|T-Max®?|Coromant®?|Silent Tools™?|Insert for|Adaptor|HSK|Slide adapter)", re.I)

def clean_hdr(h):
    if h is None: return None
    h = h.replace("\n", "")
    m = re.match(r"^(.*?)(\[(mm|deg|inch|°)\])?$", h)
    name = m.group(1).strip()
    unit = m.group(3)
    return name, unit

def page_title(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    section = lines[0] if lines else ""
    title = ""
    for l in lines[1:6]:
        if FAMILY_RE.search(l):
            title = l.replace("​", "").strip()
            # titles can wrap to a second line
            idx = lines.index(l)
            if idx + 1 < len(lines) and not lines[idx+1].startswith(("Metric", "Imperial", "Nominal", "Thread", "C-style", "Optimised")) and len(lines[idx+1]) < 60 and lines[idx+1][0].islower():
                title += " " + lines[idx+1]
            break
    return section, title

rows_out = []
unit_state = "metric"
last_title, last_section = "", ""
with pdfplumber.open(PDF) as pdf:
    for pno, page in enumerate(pdf.pages, start=1):
        text = page.extract_text() or ""
        section, title = page_title(text)
        if title: last_title, last_section = title, section
        else: title, section = last_title, last_section
        words = page.extract_words()
        labels = sorted([(w["top"], "metric" if w["text"] == "Metric" else "imperial")
                         for w in words if w["text"] in ("Metric", "Imperial")])
        for tbl in page.find_tables():
            top = tbl.bbox[1]
            governing = [lab for y, lab in labels if y < top]
            unit = governing[-1] if governing else unit_state
            data = tbl.extract()
            hdr_i = next((i for i, r in enumerate(data) if r and any((c or "").strip() == "Ordering code" for c in r)), None)
            if hdr_i is None: continue
            hdr = data[hdr_i]
            code_col = next(i for i, c in enumerate(hdr) if (c or "").strip() == "Ordering code")
            body = [r for r in data[hdr_i+1:] if r]
            letters = {}
            for r in data[:hdr_i]:
                for i, c in enumerate(r or []):
                    if (c or "").strip() in ISO: letters[i] = c.strip()
            def is_mark_col(i):
                vals = {(r[i] or "").strip() for r in body if i < len(r)}
                return vals <= {"●", "○", ""} and ({"●", "○"} & vals)
            grade_cols = {}
            for i, c in enumerate(hdr):
                if i == code_col: continue
                h = (c or "").replace("\n", "").strip()
                if is_mark_col(i) and "[" not in h:
                    left = [j for j in letters if j <= i]
                    grp = letters[max(left)] if left else None
                    grade_cols[i] = (h[::-1] if h else "", grp)   # vertical grade text is read reversed
            params = {}
            for i, c in enumerate(hdr):
                if i == code_col or i in grade_cols or not c: continue
                name, u = clean_hdr(c)
                if " " in name or "[" in name or "]" in name: continue   # merged/garbled header cell -> drop
                params[i] = (name, u)
            for r in body:
                code = (r[code_col] or "").strip() if code_col < len(r) else ""
                if not code or len(code) < 5 or code.startswith(("●", "○")): continue
                suit, per_grade = {}, {}
                rank = {"first_choice": 2, "good_choice": 1}
                for i, (g, grp) in grade_cols.items():
                    v = (r[i] or "").strip() if i < len(r) else ""
                    rating = "first_choice" if v == "●" else "good_choice" if v == "○" else None
                    if not rating: continue
                    per_grade[f"{g or i}|{grp}"] = {"grade": g, "iso_group": grp, "rating": rating}
                    if grp and rank[rating] > rank.get(suit.get(grp), 0): suit[grp] = rating
                p = {}
                for i, (name, u) in params.items():
                    v = (r[i] or "").strip() if i < len(r) else ""
                    if v and " " not in v: p[name] = {"v": v, "unit": u}
                extra = [ (c or "").strip() for i, c in enumerate(r) if i < code_col and (c or "").strip() ]
                rows_out.append({"page_pdf": pno, "page_printed": pno - 4, "section": section, "family": title,
                                 "unit_system": unit, "ordering_code": code, "suitability": suit,
                                 "grades": per_grade,
                                 "params": p, "row_labels": extra})
        if labels: unit_state = labels[-1][1]
with open(OUT, "w") as f:
    for r in rows_out: f.write(json.dumps(r, ensure_ascii=False) + "\n")
print("rows:", len(rows_out))
