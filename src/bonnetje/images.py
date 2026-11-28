"""Content-addressed image store: ``<home>/images/<sha256>.png``.

Uploads are normalized once (orientation, transparency, size cap) and stored as
grayscale PNG. Scaling to the paper and conversion to 1-bit happen at render
time, so changing paper width or dithering never needs a re-upload.
"""

from __future__ import annotations

import hashlib
import io
import re
import time
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .errors import BonnetjeError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_STORED_WIDTH = 2048
_ID = re.compile(r"^[0-9a-f]{64}$")


class ImageError(BonnetjeError, ValueError):
    """The uploaded data is not a usable image."""


def normalize(data: bytes) -> Image.Image:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImageError(f"Image is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ImageError(f"Not a supported image: {exc}") from exc

    img = ImageOps.exif_transpose(img)  # phone photos store rotation separately
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(background, rgba)  # transparent -> white paper
    img = img.convert("L")
    if img.width > MAX_STORED_WIDTH:
        height = max(1, round(img.height * MAX_STORED_WIDTH / img.width))
        img = img.resize((MAX_STORED_WIDTH, height), Image.Resampling.LANCZOS)
    return img


class ImageStore:
    def __init__(self, directory: Path):
        self.directory = directory

    def _path(self, image_id: str) -> Path | None:
        return self.directory / f"{image_id}.png" if _ID.match(image_id or "") else None

    def add(self, data: bytes) -> tuple[str, Image.Image]:
        img = normalize(data)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        png = buf.getvalue()
        image_id = hashlib.sha256(png).hexdigest()
        path = self._path(image_id)
        assert path is not None
        self.directory.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.touch()  # restart the garbage-collection grace period
        else:
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(png)
            tmp.replace(path)
        return image_id, img

    def file(self, image_id: str) -> Path | None:
        path = self._path(image_id)
        return path if path and path.is_file() else None

    def load(self, image_id: str) -> Image.Image | None:
        """The stored image, or None if it is missing or unreadable."""
        path = self.file(image_id)
        if not path:
            return None
        try:
            with Image.open(path) as img:
                return img.convert("L")
        except (OSError, UnidentifiedImageError):
            return None

    def collect_garbage(self, referenced: set[str], grace_seconds: float = 24 * 3600) -> int:
        """Delete images no saved document uses, unless they were added recently
        (they may belong to an unsaved draft)."""
        if not self.directory.exists():
            return 0
        cutoff = time.time() - grace_seconds
        removed = 0
        for path in self.directory.glob("*.png"):
            if path.stem not in referenced and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
                removed += 1
        return removed
