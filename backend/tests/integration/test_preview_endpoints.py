"""
/api/v1/drawings/{id}/preview, with real Pillow and pypdfium2 on files made here.
Ownership (another user's drawing: 404) is walked in test_ownership_db.py.
"""

import io
import uuid

import pytest
from PIL import Image, ImageDraw
from starlette.testclient import TestClient

from tests.fakes import FakeRepo, FakeStorage

API = "/api/v1/drawings"


def image_bytes(fmt, size=(40, 20), **save):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format=fmt, **save)
    return out.getvalue()


def pdf_bytes():
    """Three 400 x 200 point pages; each has a black square in its own corner."""
    pages = []
    for box in ((0, 0, 100, 100), (300, 0, 400, 100), (0, 100, 100, 200)):
        page = Image.new("RGB", (400, 200), "white")
        ImageDraw.Draw(page).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill="black")
        pages.append(page)
    out = io.BytesIO()
    pages[0].save(out, format="PDF", save_all=True, append_images=pages[1:], resolution=72)
    return out.getvalue()


@pytest.fixture
def env():
    from app.main import app
    from app.services.drawing_repository import get_drawing_repository
    from app.services.storage import get_file_storage

    repo, storage = FakeRepo(), FakeStorage()
    app.dependency_overrides[get_drawing_repository] = lambda: repo
    app.dependency_overrides[get_file_storage] = lambda: storage

    def add(file_type, data):
        file_id = uuid.uuid4().hex[:24]
        storage.files[file_id] = data
        return repo.add(file_type=file_type, mongo_file_id=file_id).id

    yield TestClient(app), add
    app.dependency_overrides.clear()


def picture(response):
    assert response.status_code == 200, response.text
    return Image.open(io.BytesIO(response.content)).convert("L")


def code(response, status):
    assert response.status_code == status, response.text
    return response.json()["error"]["code"]


@pytest.mark.parametrize(("file_type", "fmt"), [("jpeg", "JPEG"), ("png", "PNG")])
def test_an_image_is_sent_unchanged_and_locked_down(env, file_type, fmt):
    client, add = env
    data = image_bytes(fmt)
    drawing = add(file_type, data)
    assert client.get(f"{API}/{drawing}/preview").json() == {
        "kind": "image", "file_type": file_type, "pages": [{"width": 40, "height": 20}]}
    r = client.get(f"{API}/{drawing}/preview/pages/1")
    assert r.content == data
    assert r.headers["content-type"] == f"image/{fmt.lower()}"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["cross-origin-resource-policy"] == "same-site"
    assert r.headers["content-disposition"] == f'inline; filename="page-1.{fmt.lower()}"'
    assert code(client.get(f"{API}/{drawing}/preview/pages/2"), 404) == "PAGE_NOT_FOUND"


def test_the_type_comes_from_the_bytes_not_the_name(env):
    client, add = env
    drawing = add("jpeg", image_bytes("PNG"))  # a PNG renamed .jpeg
    r = client.get(f"{API}/{drawing}/preview/pages/1")
    assert r.headers["content-type"] == "image/png"


@pytest.mark.parametrize("data", [b"<html><script>alert(1)</script></html>",
                                  b"<svg onload='alert(1)'/>", b"\x89PNG\r\n\x1a\nbroken",
                                  b"%PDF-1.7 broken"])
def test_anything_else_is_never_sent_back(env, data):
    client, add = env
    drawing = add("jpeg", data)
    for path in ("preview", "preview/pages/1"):
        assert code(client.get(f"{API}/{drawing}/{path}"), 409) == "PREVIEW_UNAVAILABLE"


def test_an_image_turned_by_its_camera_reports_the_shown_size(env):
    client, add = env
    exif = Image.Exif()
    exif[0x0112] = 6  # turn 90 degrees
    drawing = add("jpeg", image_bytes("JPEG", exif=exif))
    assert client.get(f"{API}/{drawing}/preview").json()["pages"] == [{"width": 20, "height": 40}]


@pytest.mark.parametrize("file_type", ["dwg", "dxf", "dwt", "step"])
def test_cad_files_have_no_preview(env, file_type):
    client, add = env
    drawing = add(file_type, b"whatever")
    assert client.get(f"{API}/{drawing}/preview").json() == {
        "kind": "none", "file_type": file_type, "pages": []}
    assert code(client.get(f"{API}/{drawing}/preview/pages/1"), 409) == "PREVIEW_UNAVAILABLE"


def test_pdf_pages(env):
    client, add = env
    drawing = add("pdf", pdf_bytes())
    info = client.get(f"{API}/{drawing}/preview").json()
    assert info["kind"] == "pdf"
    assert info["pages"] == [{"width": 400, "height": 200}] * 3
    for number, dark, light in ((1, (50, 50), (350, 50)), (2, (350, 50), (50, 50)),
                                (3, (50, 150), (50, 50))):
        r = client.get(f"{API}/{drawing}/preview/pages/{number}?width=400")
        assert r.headers["content-type"] == "image/png"
        image = picture(r)
        assert image.size == (400, 200)
        assert image.getpixel(dark) < 60 and image.getpixel(light) > 200
    for number in (0, 4):
        r = client.get(f"{API}/{drawing}/preview/pages/{number}")
        assert code(r, 404) == "PAGE_NOT_FOUND"


@pytest.mark.parametrize(("page", "region"), [
    (1, "x=0&y=0&w=0.25&h=0.5"), (2, "x=0.75&y=0&w=0.25&h=0.5"), (3, "x=0&y=0.5&w=0.25&h=0.5")])
def test_a_region_is_measured_from_the_top_left_and_drawn_larger(env, page, region):
    client, add = env
    drawing = add("pdf", pdf_bytes())
    image = picture(client.get(f"{API}/{drawing}/preview/pages/{page}?{region}&width=800"))
    assert abs(image.width - 800) <= 2 and abs(image.height - 800) <= 2
    assert image.getextrema()[1] < 60  # exactly that page's black square: all dark


def test_a_picture_stays_within_the_limits(env):
    client, add = env
    drawing = add("pdf", pdf_bytes())
    url = f"{API}/{drawing}/preview/pages/1"
    tall = picture(client.get(f"{url}?w=0.05&width=2400"))  # a narrow strip
    assert tall.height <= 2400
    close = picture(client.get(f"{url}?w=0.01&h=0.01&width=2400"))  # 4 x 2 points
    assert close.width <= 4 * 1200 / 72 + 2
    edge = picture(client.get(f"{url}?x=0.9&w=1&width=100"))  # runs off the page: cut there
    assert abs(edge.width - 100) <= 2
    for bad in ("width=99999", "x=1", "w=0", "h=2", "page=1&width=x"):
        assert client.get(f"{url}?{bad}").status_code == 422, bad
