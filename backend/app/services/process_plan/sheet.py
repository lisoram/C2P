"""
Module 4, Phase E: the process sheet PDF of an approved plan version (agreed 23 Dec 2026).

P1 ReportLab, P2 DejaVu Sans (bundled, app/assets/fonts), P3 the drawing as text, P8 the
statuses as approved with "tool status as of". A4 landscape. Every page repeats the header
(drawing, part model, plan version, approver and date, shop, tool status as of, page x of y),
the table's column row, and the line "Use together with the original drawing."
Then: the setups; the warnings and review items, all acknowledged at approval (numbered R1,
R2...; a step's notes point to the items of its feature and its own); the steps in the spec's
columns; the steps removed from the plan.

Only saved data is printed (the approved row, its approval and the confirmed part model's
feature labels), and there is no "generated at" time: every download is the same bytes
(ReportLab's invariant mode leaves out the creation date and the random document id).
No RPM / feed, cost or machining time (not in v1).

Wording (agreed 23 Dec 2026): the texts are the saved ones, as on the screen; a step in the
review list is named by its number and its feature ("Step 30 · F3 · bore Ø51"); a substitute
tool type by its name.

24 Dec 2026: no "N to check" beside the step numbers (the plan is approved: every item is
acknowledged; the step's notes keep "Review: R4"); under each tool code its short catalogue
name (no hole-type remark); the "choose HSS or carbide" note is not shown once a tool is
chosen. The saved plan is unchanged.

B4 (24 Dec 2026): an item of several features ("features:F5,F6") is named by their labels and
referred to from the steps of each of them.
"""

from datetime import datetime
from functools import cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer

from app.core.timeutils import to_ist
from app.schemas.process_plan import PlanStep, ProcessPlanOut
from app.services.process_plan.editing import group_fids
from app.services.process_plan.wording import short_tool_name, shown_note, with_article

FONTS = Path(__file__).resolve().parents[2] / "assets" / "fonts"
FONT, BOLD = "DejaVuSans", "DejaVuSans-Bold"
PAGE = landscape(A4)
MARGIN = 10 * mm
HEADER_H = 19 * mm
FOOTER_H = 9 * mm
ORIGINAL_DRAWING = "Use together with the original drawing."
COLUMNS = ("Step", "Setup", "Operation", "Feature", "Tool", "Tolerance to check", "Status",
           "Notes")  # fmt: skip
WIDTHS_MM = (20, 12, 36, 40, 52, 36, 21, 60)  # 277 mm: the page less the margins
STATUS_TEXT = {"ready": "ready", "waiting": "waiting", "outsource": "outsource",
               "needs_review": "NEEDS REVIEW"}  # fmt: skip


@cache
def _fonts() -> None:
    pdfmetrics.registerFont(TTFont(FONT, str(FONTS / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD, str(FONTS / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def when(dt: datetime | None) -> str:
    return to_ist(dt).strftime("%d %b %Y %H:%M IST") if dt else "not known"


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


class _Styles:
    def __init__(self) -> None:
        self.cell = ParagraphStyle("cell", fontName=FONT, fontSize=7.5, leading=9)
        self.head = ParagraphStyle("head", parent=self.cell, fontName=BOLD)
        self.body = ParagraphStyle("body", fontName=FONT, fontSize=8.5, leading=11)
        self.title = ParagraphStyle("title", parent=self.body, fontName=BOLD, fontSize=10,
                                    leading=13, spaceBefore=4, spaceAfter=3)  # fmt: skip


def _where(where: str, plan: ProcessPlanOut, numbers: dict[str, int]) -> str:
    kind, _, ref = where.partition(":")
    if kind in ("feature", "features"):  # features: B4, several features' reasons as one
        return ", ".join(plan.feature_labels.get(fid, fid) for fid in group_fids(where))
    if kind == "setup":
        return f"Setup {ref}"
    if kind == "step":
        label = plan.feature_labels.get(ref.split(".")[0], ref.split(".")[0])
        return f"Step {numbers[ref]} · {label}" if ref in numbers else label
    return {"plan": "Plan", "part_model": "Part model", "edit": "Edit"}.get(kind, where)


def _refs(step: PlanStep, refs: dict[str, list[str]]) -> list[str]:
    out = [r for fid in step.feature_ids for r in refs.get(f"feature:{fid}", [])]
    return out + refs.get(f"step:{step.step_key}", [])


def _tool(step: PlanStep) -> str:
    if step.tool is None:
        return "—"
    text = f"{step.tool.tool_code}\n{short_tool_name(step.tool.name)}"
    if step.partner is not None:
        text += f"\n+ {step.partner.tool_code}\n{short_tool_name(step.partner.name)}"
    replaced = step.tool.substitute_name or step.tool.substitute_for  # a plan saved before: code
    if replaced:
        text += f"\n(in place of {with_article(replaced)})"
    return text


def _notes(step: PlanStep, refs: list[str]) -> str:
    parts = [p for p in (shown_note(step), step.hint) if p]
    if step.optional:
        parts.append("optional step")
    if step.edited:
        parts.append("edited by hand")
    if refs:
        parts.append("Review: " + ", ".join(refs))
    return "\n".join(parts)


class _Sheet:
    def __init__(self, plan: ProcessPlanOut, file_name: str) -> None:
        self.plan, self.file_name, self.s = plan, file_name, _Styles()
        approval = plan.approval
        assert approval is not None, "only an approved version has a process sheet"
        self.approval = approval
        self.numbers = {s.step_key: s.step_no for s in plan.plan.steps}
        self.items = [(f"R{i}", a) for i, a in enumerate(approval.acknowledged, 1)]
        self.refs: dict[str, list[str]] = {}
        for ref, a in self.items:
            for key in [f"feature:{fid}" for fid in group_fids(a.where)] or [a.where]:
                self.refs.setdefault(key, []).append(ref)

    # every page: header and footer, drawn on the canvas
    def header_lines(self) -> tuple[str, str, str]:
        p, doc = self.plan, self.plan.plan
        material = doc.material_code or "not known"
        if doc.iso_group:
            material += f" (ISO {doc.iso_group})"
        return (
            f"PROCESS SHEET   Drawing {self.file_name}   Plan v{p.version}",
            (
                f"Approved by {self.approval.approved_by} on {when(self.approval.approved_at)}"
                f"   ·   Part model v{p.part_model_version}   ·   Material {material}"
                f"   ·   Shop {p.shop_code}"
            ),
            f"Drawing id {p.drawing_id}   ·   Tool status as of {when(p.availability_as_of)}",
        )

    def story(self) -> list:
        s, doc = self.s, self.plan.plan
        out: list = []
        setups = "   ·   ".join(f"{u.number} {u.kind} – {u.label}" for u in doc.setups)
        out.append(_p(f"Setups: {setups or 'none'}", s.body))
        out.append(Spacer(0, 2 * mm))
        out.append(_p(
            f"Warnings and review items – all acknowledged by {self.approval.approved_by} on "
            f"{when(self.approval.approved_at)}", s.title,
        ))  # fmt: skip
        if self.items:
            rows = [[_p("No.", s.head), _p("Where", s.head), _p("Item", s.head)]]
            rows += [[_p(ref, s.cell), _p(_where(a.where, self.plan, self.numbers), s.cell),
                      _p(a.text, s.cell)] for ref, a in self.items]  # fmt: skip
            out.append(self._table(rows, (12 * mm, 52 * mm, 213 * mm)))
        else:
            out.append(_p("None: the plan had no warnings or review items.", s.body))
        out.append(Spacer(0, 3 * mm))
        out.append(_p("Steps", s.title))
        rows = [[_p(c, s.head) for c in COLUMNS]]
        review_rows: list[int] = []
        for step in doc.steps:
            feature = ", ".join(self.plan.feature_labels.get(f, f) for f in step.feature_ids)
            status = STATUS_TEXT.get(step.status or "", step.status or "—")
            if step.status == "needs_review":
                review_rows.append(len(rows))
            refs = _refs(step, self.refs)
            rows.append([
                _p(str(step.step_no), s.cell),
                _p(str(step.setup_no) if step.setup_no is not None else "—", s.cell),
                _p(step.operation_name, s.cell),
                _p(feature, s.cell),
                _p(_tool(step), s.cell),
                _p(step.tolerance or "", s.cell),
                _p(status, s.head if step.status == "needs_review" else s.cell),
                _p(_notes(step, refs), s.cell),
            ])  # fmt: skip
        out.append(self._table(rows, tuple(w * mm for w in WIDTHS_MM), review_rows))
        if doc.deleted_steps:
            out.append(Spacer(0, 3 * mm))
            out.append(_p("Removed from the plan", s.title))
            for d in doc.deleted_steps:
                g = d.step
                feature = ", ".join(self.plan.feature_labels.get(f, f) for f in g.feature_ids)
                by = f" by {d.deleted_by}" if d.deleted_by else ""
                out.append(_p(
                    f"{g.operation_name} – {feature} (deleted{by}, "
                    f"{when(d.deleted_at)})", s.body,
                ))  # fmt: skip
        return out

    @staticmethod
    def _table(rows: list, widths: tuple, highlight: list[int] = ()) -> LongTable:
        table = LongTable(rows, colWidths=widths, repeatRows=1)
        style = [
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]
        style += [("BACKGROUND", (0, r), (-1, r), colors.HexColor("#FEE2E2")) for r in highlight]
        table.setStyle(style)
        return table


def _canvas_class(sheet: _Sheet):
    """Draws the header and footer on every page once the page count is known."""

    class SheetCanvas(Canvas):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            self._pages: list[dict] = []

        def showPage(self) -> None:  # ReportLab's name
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            for state in self._pages:
                self.__dict__.update(state)
                self._decorate(len(self._pages))
                super().showPage()
            super().save()

        def _decorate(self, total: int) -> None:
            width, height = PAGE
            top = height - MARGIN
            lines = sheet.header_lines()
            self.setFont(BOLD, 11)
            self.drawString(MARGIN, top - 4 * mm, lines[0])
            self.setFont(FONT, 8.5)
            self.drawString(MARGIN, top - 9 * mm, lines[1])
            self.drawString(MARGIN, top - 13.5 * mm, lines[2])
            self.drawRightString(
                width - MARGIN, top - 4 * mm, f"Page {self._pageNumber} of {total}"
            )
            self.setStrokeColor(colors.grey)
            self.line(MARGIN, top - HEADER_H + 2 * mm, width - MARGIN, top - HEADER_H + 2 * mm)
            self.line(
                MARGIN, MARGIN + FOOTER_H - 3 * mm, width - MARGIN, MARGIN + FOOTER_H - 3 * mm
            )
            self.setFont(BOLD, 9)
            self.drawString(MARGIN, MARGIN + 1 * mm, ORIGINAL_DRAWING)
            self.setFont(FONT, 8)
            self.drawRightString(
                width - MARGIN, MARGIN + 1 * mm,
                f"{sheet.file_name} · plan v{sheet.plan.version} (valid for this version only)",
            )  # fmt: skip

    return SheetCanvas


def process_sheet_pdf(plan: ProcessPlanOut, file_name: str) -> bytes:
    """The process sheet of an approved plan version; the same input gives the same bytes."""
    _fonts()
    sheet = _Sheet(plan, file_name)
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=PAGE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + HEADER_H,
        bottomMargin=MARGIN + FOOTER_H,
        title=f"Process sheet {file_name} v{plan.version}",
        author=sheet.approval.approved_by,
        subject=f"Process plan v{plan.version} of drawing {plan.drawing_id}",
        creator="C2P",
        invariant=1,
    )
    doc.build(sheet.story(), canvasmaker=_canvas_class(sheet))
    return buffer.getvalue()
