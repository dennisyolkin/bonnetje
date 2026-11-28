import io
import os
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from bonnetje.images import ImageError
from bonnetje.model import Document, ImageBlock
from bonnetje.renderer import PreviewRenderer
from bonnetje.service import Bonnetje
from bonnetje.web import create_app


def png(size, color="black", mode="RGB"):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format="PNG")
    return buf.getvalue()


def rendered_size(svc, block):
    r = PreviewRenderer(svc.settings.printer, svc._fonts, svc.images)
    return r.picture(block)


def test_add_is_content_addressed_and_deduplicated(svc):
    a, w, h = svc.add_image(png((40, 20)))
    b, _, _ = svc.add_image(png((40, 20)))
    assert a == b and len(a) == 64 and (w, h) == (40, 20)
    assert len(list((svc.home / "images").glob("*.png"))) == 1


def test_transparent_pixels_become_white(svc):
    image_id, _, _ = svc.add_image(png((10, 10), (0, 0, 0, 0), "RGBA"))
    assert svc.images.load(image_id).getpixel((5, 5)) == 255


def test_rejects_non_images(svc):
    with pytest.raises(ImageError):
        svc.add_image(b"definitely not an image")


def test_scaling_rules(svc):
    paper = svc.settings.printer.paper_width_px  # 576
    small, _, _ = svc.add_image(png((100, 50)))
    wide, _, _ = svc.add_image(png((1152, 200)))
    # Fits: printed as-is (only the paper-wide canvas around it).
    img = rendered_size(svc, ImageBlock(image=small))
    assert img.size == (paper, 50)
    assert rendered_size(svc, ImageBlock(image=small, mode="threshold")).size == (paper, 50)
    # Too wide: shrunk to the paper width, aspect ratio kept.
    assert rendered_size(svc, ImageBlock(image=wide)).size == (paper, 100)
    # Explicit width scales up (and is capped at the paper width).
    assert rendered_size(svc, ImageBlock(image=small, width=300)).size == (paper, 150)
    assert rendered_size(svc, ImageBlock(image=small, width=4000)).size == (paper, 288)


def test_small_image_keeps_its_pixel_width(svc):
    small, _, _ = svc.add_image(png((100, 50)))
    img = rendered_size(svc, ImageBlock(image=small, align="left", mode="threshold"))
    black = [x for x in range(img.width) if img.getpixel((x, 25)) == 0]
    assert (black[0], black[-1]) == (0, 99)


def test_missing_image_prints_placeholder_with_warning(svc):
    doc = Document(blocks=[ImageBlock(image="0" * 64)])
    preview = svc.preview(doc)
    assert preview.png.startswith(b"\x89PNG")
    assert [w.index for w in preview.warnings] == [0]
    rendered = svc.render(doc)
    assert rendered.warnings and b"\x1dv0" in rendered.data  # placeholder sent as a raster image


def test_empty_image_block_is_skipped_silently(svc):
    assert svc.preview(Document(blocks=[ImageBlock()])).warnings == []


def test_garbage_collection_keeps_referenced_and_recent(tmp_path):
    svc = Bonnetje(tmp_path)
    used, _, _ = svc.add_image(png((10, 10), "black"))
    unused, _, _ = svc.add_image(png((10, 10), "white"))
    recent, _, _ = svc.add_image(png((12, 12), "white"))
    svc.save_document(Document(blocks=[ImageBlock(image=used)]))
    old = time.time() - 3 * 24 * 3600
    for image_id in (used, unused):
        os.utime(svc.images.file(image_id), (old, old))

    Bonnetje(tmp_path)  # collects at startup
    assert svc.images.file(used) and svc.images.file(recent)
    assert svc.images.file(unused) is None


def test_api_upload_fetch_and_preview_warning(svc):
    c = TestClient(create_app(svc))
    r = c.post("/api/images", content=png((30, 30)), headers={"Content-Type": "image/png"})
    assert r.status_code == 200 and r.json()["width"] == 30
    image_id = r.json()["id"]
    assert c.get(f"/api/images/{image_id}").headers["content-type"] == "image/png"
    assert c.get(f"/api/images/{'f' * 64}").status_code == 404
    assert c.post("/api/images", content=b"nope").status_code == 400

    r = c.post("/api/preview", json={"blocks": [{"type": "image", "image": image_id}]})
    assert r.headers["x-bonnetje-warnings"] == "[]"
    r = c.post("/api/preview", json={"blocks": [{"type": "text"}, {"type": "image", "image": "a" * 64}]})
    assert r.status_code == 200 and '"block": 1' in r.headers["x-bonnetje-warnings"]
