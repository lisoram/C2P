"""Unit tests for the GD&T symbol re-check (Gemini mocked, real Pillow/pypdfium2)."""

import asyncio
import copy
import io
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image

from app.schemas.extraction import ExtractionResult, GdtRecheckResult
from app.services.extraction import recheck, service
from app.services.extraction.errors import ModelError
from tests.fakes import FakeRepo, FakeStorage, sample_extraction


# ── helpers ──────────────────────────────────────────────────────────────────
def _png(width=2000, height=1000) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buf, format="PNG")
    return buf.getvalue()


def _pdf(pages: int) -> bytes:
    imgs = [Image.new("RGB", (300, 200), "white") for _ in range(pages)]
    buf = io.BytesIO()
    imgs[0].save(buf, format="PDF", save_all=True, append_images=imgs[1:])
    return buf.getvalue()


def _frame(fid, symbol, box):
    f = {"id": fid, "kind": "frame", "symbol": symbol, "value": 0.1, "datums": ["A"],
         "raw_text": "x", "source": "drawing_area"}
    if box is not None:
        f["box_2d"] = box
    return f


# a 100 x 40 box (in the 0-1000 space) well inside the sheet
GOOD = [100, 200, 140, 300]


def _reply(*pairs):
    """Fake Gemini response for generate(): (frame_id, symbol) pairs."""
    text = GdtRecheckResult.model_validate(
        {"frames": [{"frame_id": i, "symbol": s} for i, s in pairs]}).model_dump_json()
    return SimpleNamespace(text=text), "test-model"


def _raw(*frames):
    return {"gdt": list(frames) + [{"id": "g99", "kind": "datum", "datum_label": "A",
                                   "raw_text": "A", "source": "drawing_area"}]}


def _checks():
    return {"rules_version": "3", "flags": []}


def _run_apply(checks, raw, data=None, mime="image/png", deadline=None):
    asyncio.run(recheck.apply(checks, raw, data or _png(), mime, deadline))


@pytest.fixture
def gen():
    """Patch the Gemini call used by the re-check."""
    with patch.object(recheck.gemini_extractor, "generate", AsyncMock()) as m:
        yield m


# ── box -> pixel conversion ──────────────────────────────────────────────────
def test_box_to_pixels_y_comes_first():
    # [ymin, xmin, ymax, xmax] on a 2000 wide x 1000 high image
    assert recheck.box_to_pixels([100, 200, 300, 600], 2000, 1000) == (400, 100, 1200, 300)


def test_box_to_pixels_full_range_edges():
    assert recheck.box_to_pixels([0, 0, 40, 100], 1000, 500) == (0, 0, 100, 20)
    assert recheck.box_to_pixels([960, 900, 1000, 1000], 1000, 500) == (900, 480, 1000, 500)


@pytest.mark.parametrize("box", [
    None, [], [1, 2, 3], [1, 2, 3, 4, 5], "abcd", [100, 200, 140, "x"], [True, 2, 3, 4],
    [-1, 200, 140, 300],           # outside the sheet
    [100, 200, 140, 1001],
    [140, 200, 100, 300],          # ymin > ymax
    [100, 300, 140, 300],          # xmin == xmax
    [100, 200, 101, 205],          # tiny
    [100, 200, 102, 300],          # too short (0.2% of the height)
    [0, 0, 900, 900],              # most of the sheet
])
def test_invalid_boxes_are_rejected(box):
    assert recheck.box_to_pixels(box, 2000, 1000) is None


# ── crop: margin, clamping, upscale ──────────────────────────────────────────
def test_crop_adds_margin_on_each_side():
    img = Image.new("RGB", (1000, 1000))
    crop = recheck.crop_frame(img, (400, 400, 600, 440), margin=0.15, min_height=1)
    assert crop.size == (260, 52)   # 200 + 2*30 wide, 40 + 2*6 high


def test_crop_margin_is_clamped_at_image_edges():
    img = Image.new("RGB", (1000, 1000))
    crop = recheck.crop_frame(img, (0, 0, 200, 40), margin=0.15, min_height=1)
    assert crop.size == (230, 46)   # nothing added left/top, margin kept right/bottom
    crop = recheck.crop_frame(img, (800, 960, 1000, 1000), margin=0.15, min_height=1)
    assert crop.size == (230, 46)


def test_crop_is_upscaled_to_min_height_keeping_aspect():
    img = Image.new("RGB", (1000, 1000))
    crop = recheck.crop_frame(img, (400, 400, 600, 440), margin=0.15, min_height=300)
    assert crop.height == 300
    assert crop.width == pytest.approx(260 * 300 / 52, abs=1)


def test_crop_already_tall_enough_is_not_resized():
    img = Image.new("RGB", (2000, 2000))
    crop = recheck.crop_frame(img, (100, 100, 700, 500), margin=0.0, min_height=300)
    assert crop.size == (600, 400)


def test_prepare_crops_skips_invalid_boxes_and_reports_them():
    frames = [_frame("g1", "position", GOOD), _frame("g2", "position", None),
              _frame("g3", "position", [0, 0, 900, 900])]
    prepared = recheck.prepare_crops(_png(), "image/png", frames, min_height=300)
    assert [c.frame_id for c in prepared.crops] == ["g1"]
    assert [fid for fid, _ in prepared.invalid] == ["g2", "g3"]
    assert prepared.crops[0].image.height >= 300


# ── request building ─────────────────────────────────────────────────────────
def test_contents_label_every_crop_and_are_one_request():
    crops = [recheck.Crop("g1", Image.new("RGB", (50, 20))),
             recheck.Crop("g3", Image.new("RGB", (60, 20)))]
    contents = recheck.build_contents(crops)
    assert contents[0] == "Frame g1:" and contents[2] == "Frame g3:"
    for part in (contents[1], contents[3]):
        assert part.inline_data.mime_type == "image/png"
        assert part.media_resolution is not None          # crops are sent at high resolution
    assert len(contents) == 5                              # 2 x (label + image) + closing line


def test_all_crops_go_in_one_gemini_call(gen):
    gen.return_value = _reply(("g1", "position"), ("g2", "total_runout"))
    raw = _raw(_frame("g1", "position", GOOD), _frame("g2", "perpendicularity", GOOD))
    out = asyncio.run(recheck.run(raw, _png(), "image/png", time.monotonic() + 400))
    assert gen.await_count == 1
    kwargs = gen.await_args.kwargs
    assert kwargs["schema"] is GdtRecheckResult and kwargs["purpose"] == "gdt_recheck"
    assert kwargs["system_prompt"] == recheck.load_recheck_prompt()
    assert out.block["recheck_prompt_version"] == "1"


def test_recheck_prompt_names_all_14_symbols():
    prompt = recheck.load_recheck_prompt()
    from app.schemas.extraction import GdtSymbol
    for symbol in GdtSymbol.__args__:
        assert symbol in prompt


# ── merge logic ──────────────────────────────────────────────────────────────
def test_merge_agree_disagree_and_missing():
    frames = [{"id": "g1", "symbol": "position"}, {"id": "g2", "symbol": "perpendicularity"},
              {"id": "g3", "symbol": "flatness"}, {"id": "g4"}]
    reads = {"g1": "position", "g2": "total_runout", "g4": "symmetry"}
    assert recheck.merge_reads(frames, reads) == [
        {"frame_id": "g1", "first_read": "position", "recheck": "position", "agree": True},
        {"frame_id": "g2", "first_read": "perpendicularity", "recheck": "total_runout",
         "agree": False},
        {"frame_id": "g3", "first_read": "flatness", "recheck": None, "agree": None},
        {"frame_id": "g4", "first_read": None, "recheck": "symmetry", "agree": False},
    ]


def test_apply_stores_block_and_flags_without_touching_raw_json(gen):
    gen.return_value = _reply(("g1", "position"), ("g2", "total_runout"), ("zz", "flatness"))
    raw = _raw(_frame("g1", "position", GOOD), _frame("g2", "perpendicularity", GOOD),
               {**_frame("g3", "flatness", GOOD), "datums": []}, _frame("g4", "position", None))
    before = copy.deepcopy(raw)
    checks = _checks()
    _run_apply(checks, raw, deadline=time.monotonic() + 400)

    assert raw == before                                   # raw_json untouched
    block = checks["gdt_recheck"]
    assert block["recheck_prompt_version"] == "1"
    by_id = {r["frame_id"]: r for r in block["results"]}
    assert by_id["g1"]["agree"] is True
    assert by_id["g2"] == {"frame_id": "g2", "first_read": "perpendicularity",
                           "recheck": "total_runout", "agree": False}
    assert by_id["g3"]["recheck"] is None and by_id["g3"]["agree"] is None   # missing in reply
    assert "g4" not in by_id and "zz" not in by_id        # no box / not asked for
    flags = {(f["code"], f["item_id"]): f for f in checks["flags"]}
    assert set(flags) == {("GDT_SYMBOL_MISMATCH", "g2"), ("GDT_BOX_INVALID", "g4"),
                     ("GDT_RECHECK_FAILED", "g3")}
    assert flags[("GDT_SYMBOL_MISMATCH", "g2")]["priority"] == "P1"
    assert flags[("GDT_BOX_INVALID", "g4")]["priority"] == "P1"
    # a frame missing from the reply is never silent; per frame, P2
    assert flags[("GDT_RECHECK_FAILED", "g3")]["priority"] == "P2"
    # both readings are kept
    assert "perpendicularity" in flags[("GDT_SYMBOL_MISMATCH", "g2")]["message"]
    assert "total_runout" in flags[("GDT_SYMBOL_MISMATCH", "g2")]["message"]


def test_no_frames_means_no_call_and_no_block(gen):
    checks = _checks()
    _run_apply(checks, {"gdt": [{"id": "g1", "kind": "datum", "datum_label": "A",
                                 "raw_text": "A", "source": "drawing_area"}]})
    assert gen.await_count == 0 and "gdt_recheck" not in checks and checks["flags"] == []


def test_all_boxes_invalid_makes_no_call(gen):
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", None)))
    assert gen.await_count == 0
    assert [f["code"] for f in checks["flags"]] == ["GDT_BOX_INVALID"]
    assert checks["gdt_recheck"]["results"] == []


# ── failure isolation ────────────────────────────────────────────────────────
@pytest.mark.parametrize("exc", [ModelError("429 after retries"), RuntimeError("boom"),
                                 asyncio.TimeoutError()])
def test_gemini_failure_is_flagged_not_raised(gen, exc):
    gen.side_effect = exc
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", GOOD)), deadline=time.monotonic() + 400)
    assert [f["code"] for f in checks["flags"]] == ["GDT_RECHECK_FAILED"]
    assert checks["flags"][0]["item_id"] is None          # drawing level
    assert "gdt_recheck" not in checks


def test_bad_reply_is_flagged_not_raised(gen):
    gen.return_value = (SimpleNamespace(text="not json"), "m")
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", GOOD)), deadline=time.monotonic() + 400)
    assert [f["code"] for f in checks["flags"]] == ["GDT_RECHECK_FAILED"]


def test_corrupt_image_is_flagged_not_raised(gen):
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", GOOD)), data=b"not an image")
    assert [f["code"] for f in checks["flags"]] == ["GDT_RECHECK_FAILED"]
    assert gen.await_count == 0


def test_a_hung_call_is_cut_off_at_the_budget(gen):
    async def hang(*a, **k):
        await asyncio.sleep(60)
    gen.side_effect = hang
    checks = _checks()
    started = time.monotonic()
    # Shrink the minimum budget and the grace so a unit test doesn't wait a real minute.
    with patch.object(recheck, "RECHECK_MIN_BUDGET_S", 0.0),          patch.object(recheck, "CUTOFF_GRACE_S", 0.0):
        _run_apply(checks, _raw(_frame("g1", "position", GOOD)),
                   deadline=time.monotonic() + 0.5)         # cut off after ~1 s (floor)
    assert time.monotonic() - started < 10
    assert [f["code"] for f in checks["flags"]] == ["GDT_RECHECK_FAILED"]


def test_not_enough_budget_skips_and_flags(gen):
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", GOOD)), deadline=time.monotonic() + 30)
    assert gen.await_count == 0
    assert checks["gdt_recheck"]["recheck_skipped"] == "budget"
    assert [f["code"] for f in checks["flags"]] == ["GDT_RECHECK_FAILED"]


# ── PDFs ─────────────────────────────────────────────────────────────────────
def test_single_page_pdf_is_rendered_and_cropped(gen):
    gen.return_value = _reply(("g1", "position"))
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", GOOD)), data=_pdf(1),
               mime="application/pdf", deadline=time.monotonic() + 400)
    assert gen.await_count == 1
    assert checks["gdt_recheck"]["results"][0]["agree"] is True


def test_multi_page_pdf_is_skipped_with_reason(gen):
    checks = _checks()
    _run_apply(checks, _raw(_frame("g1", "position", GOOD)), data=_pdf(2),
               mime="application/pdf", deadline=time.monotonic() + 400)
    assert gen.await_count == 0
    assert checks["gdt_recheck"]["recheck_skipped"] == "multi_page"
    assert [f["code"] for f in checks["flags"]] == ["GDT_RECHECK_FAILED"]


# ── wiring in the extraction service ─────────────────────────────────────────
def _service_run(file_type, data, enabled, extraction=None):
    repo, storage = FakeRepo(), FakeStorage()
    file_id = asyncio.run(storage.save("f", data, None))
    d = repo.add(file_type=file_type, file_name=f"part.{file_type}", mongo_file_id=file_id)
    raw = extraction or sample_extraction()
    out = service.gemini_extractor.ExtractionOutput(
        result=ExtractionResult.model_validate(raw), model="m", deadline=time.monotonic() + 400)
    with patch.object(service.gemini_extractor, "extract", AsyncMock(return_value=out)), \
         patch.object(service, "build_model_input", AsyncMock(return_value=["x"])), \
         patch.object(service.settings, "GDT_RECHECK_ENABLED", enabled):
        asyncio.run(service.run_extraction(d.id, repo=repo, storage=storage))
    return d, repo


def test_recheck_on_by_default_and_skipped_when_switched_off():
    from app.core.config import Settings
    assert Settings.model_fields["GDT_RECHECK_ENABLED"].default is True  # since Phase B
    with patch.object(service.recheck, "apply", AsyncMock()) as apply:
        d, repo = _service_run("png", _png(), enabled=False)
    assert apply.await_count == 0 and d.status == "extracted"
    assert "gdt_recheck" not in repo.extractions[0].checks_json


@pytest.mark.parametrize("file_type", ["dxf", "dwg", "dwt", "step"])
def test_recheck_skipped_for_cad_inputs(file_type):
    with patch.object(service.recheck, "apply", AsyncMock()) as apply:
        d, _ = _service_run(file_type, b"cad", enabled=True)
    assert apply.await_count == 0 and d.status == "extracted"


@pytest.mark.parametrize("file_type", ["png", "jpeg", "pdf"])
def test_recheck_runs_for_images_and_pdfs_when_on(file_type):
    data = _pdf(1) if file_type == "pdf" else _png()
    with patch.object(service.recheck, "apply", AsyncMock()) as apply:
        _service_run(file_type, data, enabled=True)
    assert apply.await_count == 1
    assert apply.await_args.args[3] in ("image/png", "image/jpeg", "application/pdf")


def test_recheck_failure_never_fails_the_extraction(gen):
    gen.side_effect = ModelError("503 after retries")
    raw = sample_extraction()
    raw["gdt"][0]["box_2d"] = GOOD
    d, repo = _service_run("png", _png(), enabled=True, extraction=raw)
    assert d.status == "extracted" and d.error_code is None
    row = repo.extractions[0]
    assert row.raw_json["gdt"][0]["symbol"] == "position"          # first pass kept
    assert "GDT_RECHECK_FAILED" in [f["code"] for f in row.checks_json["flags"]]
    assert row.checks_json["rules_version"] == "5"


def test_recheck_crash_inside_apply_still_saves(gen):
    """Even a bug that escapes apply()'s own guard must not lose the extraction."""
    with patch.object(service.recheck, "apply", AsyncMock(side_effect=RuntimeError("bug"))):
        d, repo = _service_run("png", _png(), enabled=True)
    assert d.status == "extracted" and len(repo.extractions) == 1
    assert "GDT_RECHECK_FAILED" in [f["code"] for f in repo.extractions[0].checks_json["flags"]]


# ── lenient box parsing: a bad box never fails the first pass ────────────────
def _gdt_item(**extra):
    return {"id": "g1", "kind": "frame", "symbol": "position", "raw_text": "x",
            "source": "drawing_area", **extra}


def _parse_gdt(**extra):
    from app.schemas.extraction import GdtItem
    return GdtItem.model_validate(_gdt_item(**extra))


def test_float_boxes_are_rounded_not_rejected():
    assert _parse_gdt(box_2d=[100.4, 200.6, 140.0, 300.5]).box_2d == [100, 201, 140, 300]


@pytest.mark.parametrize("bad", ["12,34", 5, {"a": 1}, ["a", 1, 2, 3], [None, 1, 2, 3],
                                 [True, 1, 2, 3], [float("nan"), 1, 2, 3], [float("inf"), 1, 2, 3]])
def test_unusable_boxes_become_none_without_failing_validation(bad):
    assert _parse_gdt(box_2d=bad).box_2d is None


def test_wrong_length_box_parses_but_is_flagged_by_the_recheck(gen):
    item = _parse_gdt(box_2d=[1, 2, 3]).model_dump(mode="json", exclude_none=True)
    checks = _checks()
    _run_apply(checks, {"gdt": [item]})
    assert [f["code"] for f in checks["flags"]] == ["GDT_BOX_INVALID"]
    assert checks["flags"][0]["item_id"] == "g1" and gen.await_count == 0


def test_whole_extraction_still_validates_with_a_garbage_box():
    raw = sample_extraction()
    raw["gdt"][0]["box_2d"] = "oops"
    result = ExtractionResult.model_validate(raw)
    assert "box_2d" not in result.to_storage()["gdt"][0]


# ── EXIF orientation is applied before cropping ──────────────────────────────
def test_exif_rotation_is_applied_before_cropping():
    img = Image.new("RGB", (400, 200), "white")
    exif = Image.Exif()
    exif[0x0112] = 6                      # "rotate 90 degrees clockwise to display"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    loaded = recheck.load_page_image(buf.getvalue(), "image/jpeg")
    assert loaded.size == (200, 400)


# ── latency is logged for each re-check call ─────────────────────────────────
def test_call_latency_is_logged(gen, caplog):
    import logging
    gen.return_value = _reply(("g1", "position"))
    with caplog.at_level(logging.INFO, logger=recheck.logger.name):
        asyncio.run(recheck.run(_raw(_frame("g1", "position", GOOD)), _png(), "image/png",
                                time.monotonic() + 400))
    rec = [r for r in caplog.records if r.getMessage() == "GD&T re-check call finished"]
    assert len(rec) == 1 and rec[0].latency_s >= 0 and rec[0].crops == 1
    assert 390 < rec[0].budget_left_at_start_s <= 400


# ── check 15 uses the re-checked symbol when there is one ────────────────────
def _form_case(first, again, datums=("C",)):
    frame = _frame("g1", first, GOOD)
    frame["datums"] = list(datums)
    checks = {"rules_version": "3", "flags": []}
    from app.services.extraction.checks import run_checks
    raw = {**sample_extraction(), "gdt": [frame, {"id": "g2", "kind": "datum", "datum_label": "C",
                                                  "raw_text": "C", "source": "drawing_area"}]}
    checks = run_checks(raw)
    return checks, raw, again


def _codes(checks):
    return [f["code"] for f in checks["flags"] if f["code"] == "GDT_FORM_WITH_DATUM"]


def test_corrected_misread_raises_no_form_flag(gen):
    # first pass read flatness+datum (would flag), re-check says it is really parallelism
    checks, raw, again = _form_case("flatness", "parallelism")
    assert _codes(checks) == ["GDT_FORM_WITH_DATUM"]
    gen.return_value = _reply(("g1", again))
    asyncio.run(recheck.apply(checks, raw, _png(), "image/png", time.monotonic() + 400))
    assert _codes(checks) == []
    assert "GDT_SYMBOL_MISMATCH" in [f["code"] for f in checks["flags"]]


def test_recheck_revealing_a_form_symbol_raises_the_flag(gen):
    checks, raw, again = _form_case("parallelism", "flatness")
    assert _codes(checks) == []
    gen.return_value = _reply(("g1", again))
    asyncio.run(recheck.apply(checks, raw, _png(), "image/png", time.monotonic() + 400))
    assert _codes(checks) == ["GDT_FORM_WITH_DATUM"]


def test_recheck_unknown_falls_back_to_first_pass_symbol(gen):
    checks, raw, again = _form_case("flatness", "unknown")
    gen.return_value = _reply(("g1", again))
    asyncio.run(recheck.apply(checks, raw, _png(), "image/png", time.monotonic() + 400))
    assert _codes(checks) == ["GDT_FORM_WITH_DATUM"]


def test_frame_missing_from_reply_keeps_first_pass_judgement(gen):
    checks, raw, _ = _form_case("flatness", None)
    gen.return_value = _reply()
    asyncio.run(recheck.apply(checks, raw, _png(), "image/png", time.monotonic() + 400))
    assert _codes(checks) == ["GDT_FORM_WITH_DATUM"]
