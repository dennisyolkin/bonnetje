"""Turns a Document into ESC/POS bytes (for the printer) or a PNG-ready image (preview).

Both renderers walk the same blocks and use the same layout and raster code, so
the preview breaks lines and draws images exactly as the printer will.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from escpos.printer import Dummy
from PIL import Image

from . import raster
from .config import PrinterSettings
from .errors import BlockError
from .fonts import FontResolver
from .images import ImageStore
from .layout import layout_table, wrap_text
from .model import (
    BarcodeBlock,
    Block,
    DividerBlock,
    Document,
    FeedBlock,
    ImageBlock,
    ImageTextBlock,
    QrBlock,
    TableBlock,
    TextBlock,
)



@dataclass(frozen=True)
class BlockWarning:
    """Something was printed differently than intended, but printing went ahead."""

    index: int
    message: str


class _BlockRenderer:
    def __init__(self, settings: PrinterSettings, fonts: FontResolver, images: ImageStore | None = None):
        self.settings = settings
        self.fonts = fonts
        self.images = images
        self.paper_w = settings.paper_width_px
        self.warnings: list[BlockWarning] = []
        self._index = 0

    def _dispatch(self, block: Block) -> Callable[[Block], None]:
        name = "_image_block" if block.type == "image" else f"_{block.type}"
        return getattr(self, name)

    def _walk(self, doc: Document) -> None:
        self.warnings = []
        for i, block in enumerate(doc.blocks):
            self._index = i
            try:
                self._dispatch(block)(block)
            except BlockError:
                raise
            except ValueError as exc:
                raise BlockError(i, str(exc)) from exc

    def picture(self, block: ImageBlock) -> Image.Image | None:
        """The picture bitmap, or a placeholder (with a warning) if the file is missing.
        Returns None for a block with no image chosen yet."""
        if not block.image:
            return None
        img = self.images.load(block.image) if self.images else None
        if img is None:
            self.warnings.append(BlockWarning(self._index, "Image file is missing; a placeholder is printed instead"))
            return raster.missing_picture(block, self.paper_w, self.fonts)
        return raster.picture_image(block, img, self.paper_w)

    def text_lines(self, block: TextBlock) -> list[str]:
        cols = self.settings.cpl(block.font) // block.width
        return wrap_text(block.text, cols)


class EscposRenderer(_BlockRenderer):
    """Builds the complete byte stream for a job using python-escpos."""

    def render(self, doc: Document) -> bytes:
        self.p = Dummy()
        media = self.p.profile.profile_data.setdefault("media", {})
        media["width"] = {"pixels": self.paper_w, "mm": "Unknown"}
        self.p._raw(self.settings.init_bytes)
        self._walk(doc)
        if doc.cut:
            self.p._raw(b"\n" * self.settings.feed_before_cut)
            self.p.cut(feed=False)
        return self.p.output

    # -- helpers
    def _encode(self, text: str) -> bytes:
        return text.encode(self.settings.encoding, errors="replace")

    def _reset_style(self) -> None:
        self.p.set(
            align="left", font="a", bold=False, underline=0, invert=False,
            custom_size=True, width=1, height=1,
        )

    def _lines(self, lines: list[str]) -> None:
        for line in lines:
            self.p._raw(self._encode(line) + b"\n")

    def _image(self, img: Image.Image) -> None:
        self._reset_style()
        self.p.image(img, impl=self.settings.image_impl, center=False)

    # -- blocks
    def _text(self, b: TextBlock) -> None:
        self.p.set(
            align=b.align, font=b.font, bold=b.bold, underline=1 if b.underline else 0,
            invert=b.invert, custom_size=True, width=b.width, height=b.height,
        )
        self._lines(self.text_lines(b))
        self._reset_style()

    def _text_image(self, b: ImageTextBlock) -> None:
        if b.text.strip():
            self._image(raster.text_image(b, self.paper_w, self.fonts))

    def _image_block(self, b: ImageBlock) -> None:
        if (img := self.picture(b)) is not None:
            self._image(img)

    def _barcode(self, b: BarcodeBlock) -> None:
        self._image(raster.barcode_image(b, self.paper_w, self.fonts))

    def _qr(self, b: QrBlock) -> None:
        self._image(raster.qr_image(b, self.paper_w))

    def _table(self, b: TableBlock) -> None:
        self.p.set(font=b.font)
        for line in layout_table(b, self.settings.cpl(b.font)):
            self.p.set(bold=line.bold)
            self._lines([line.text])
        self._reset_style()

    def _divider(self, b: DividerBlock) -> None:
        self._reset_style()
        self._lines([b.char * self.settings.cpl("a")])

    def _feed(self, b: FeedBlock) -> None:
        self.p._raw(b"\n" * b.lines)


class PreviewRenderer(_BlockRenderer):
    """Draws an approximation of the printed receipt as a 1-bit image."""

    def render(self, doc: Document) -> Image.Image:
        self.parts: list[Image.Image] = []
        self._walk(doc)
        if doc.cut:
            self.parts.append(self._blank_lines(self.settings.feed_before_cut))
        if not self.parts:
            self.parts.append(self._blank_lines(2))
        height = sum(p.height for p in self.parts)
        out = Image.new("1", (self.paper_w, height), 1)
        y = 0
        for part in self.parts:
            out.paste(part, (0, y))
            y += part.height
        return out

    def _blank_lines(self, n: int) -> Image.Image:
        _, cell_h = raster.cell_size(self.settings, "a")
        return raster.blank(self.paper_w, n * raster.line_pitch(self.settings, cell_h, 1))

    def _native(self, lines: list[str], **style) -> Image.Image:
        return raster.native_text_image(lines, settings=self.settings, fonts=self.fonts, **style)

    def _text(self, b: TextBlock) -> None:
        self.parts.append(
            self._native(
                self.text_lines(b), font=b.font, width=b.width, height=b.height,
                bold=b.bold, underline=b.underline, invert=b.invert, align=b.align,
            )
        )

    def _text_image(self, b: ImageTextBlock) -> None:
        if b.text.strip():
            self.parts.append(raster.text_image(b, self.paper_w, self.fonts))

    def _image_block(self, b: ImageBlock) -> None:
        if (img := self.picture(b)) is not None:
            self.parts.append(img)

    def _barcode(self, b: BarcodeBlock) -> None:
        self.parts.append(raster.barcode_image(b, self.paper_w, self.fonts))

    def _qr(self, b: QrBlock) -> None:
        self.parts.append(raster.qr_image(b, self.paper_w))

    def _table(self, b: TableBlock) -> None:
        for line in layout_table(b, self.settings.cpl(b.font)):
            self.parts.append(self._native([line.text], font=b.font, bold=line.bold))

    def _divider(self, b: DividerBlock) -> None:
        self.parts.append(self._native([b.char * self.settings.cpl("a")]))

    def _feed(self, b: FeedBlock) -> None:
        self.parts.append(self._blank_lines(b.lines))
