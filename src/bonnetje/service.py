"""Application service: the single entry point for every user interface.

The web UI, the CLI and any future desktop UI talk only to :class:`Bonnetje`.
It knows nothing about HTTP or widgets.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings, SettingsStore, default_home
from .fonts import FontResolver
from .images import ImageStore
from .model import (
    BarcodeBlock,
    DividerBlock,
    Document,
    DocumentSummary,
    ImageTextBlock,
    QrBlock,
    TableBlock,
    TextBlock,
)
from .renderer import BlockWarning, EscposRenderer, PreviewRenderer
from .storage import DocumentStore
from .transport import NetworkTransport


@dataclass
class Preview:
    png: bytes
    warnings: list[BlockWarning] = field(default_factory=list)


@dataclass
class Rendered:
    data: bytes
    warnings: list[BlockWarning] = field(default_factory=list)


class Bonnetje:
    def __init__(self, home: Path | None = None):
        self.home = (home or default_home()).expanduser()
        self._settings_store = SettingsStore(self.home / "config.toml")
        self.documents = DocumentStore(self.home / "documents")
        self.images = ImageStore(self.home / "images")
        self._apply(self._settings_store.load())
        self.collect_unused_images()

    # ------------------------------------------------------------------ settings
    def _apply(self, settings: Settings) -> None:
        self._settings = settings
        self._fonts = FontResolver(settings.fonts)

    @property
    def settings(self) -> Settings:
        return self._settings.model_copy(deep=True)

    def update_settings(self, settings: Settings) -> Settings:
        self._settings_store.save(settings)
        self._apply(settings)
        return self.settings

    def font_report(self) -> dict[str, str]:
        return self._fonts.describe()

    # ------------------------------------------------------------------ documents
    def list_documents(self) -> list[DocumentSummary]:
        return self.documents.list()

    def get_document(self, doc_id: str) -> Document:
        return self.documents.get(doc_id)

    def save_document(self, doc: Document) -> Document:
        return self.documents.save(doc)

    def delete_document(self, doc_id: str) -> None:
        self.documents.delete(doc_id)

    # ------------------------------------------------------------------ images
    def add_image(self, data: bytes) -> tuple[str, int, int]:
        """Store an uploaded image; returns (id, width, height). Raises ImageError."""
        image_id, img = self.images.add(data)
        return image_id, img.width, img.height

    def image_file(self, image_id: str) -> Path | None:
        return self.images.file(image_id)

    def collect_unused_images(self) -> int:
        referenced: set[str] = set()
        for summary in self.documents.list():
            try:
                doc = self.documents.get(summary.id)
            except Exception:
                continue
            referenced.update(b.image for b in doc.blocks if b.type == "image" and b.image)
        return self.images.collect_garbage(referenced)

    # ------------------------------------------------------------------ rendering
    def render(self, doc: Document) -> Rendered:
        renderer = EscposRenderer(self._settings.printer, self._fonts, self.images)
        data = renderer.render(doc)
        return Rendered(data, renderer.warnings)

    def render_escpos(self, doc: Document) -> bytes:
        return self.render(doc).data

    def preview(self, doc: Document) -> Preview:
        renderer = PreviewRenderer(self._settings.printer, self._fonts, self.images)
        img = renderer.render(doc)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return Preview(buf.getvalue(), renderer.warnings)

    def preview_png(self, doc: Document) -> bytes:
        return self.preview(doc).png

    # ------------------------------------------------------------------ printing
    def _transport(self) -> NetworkTransport:
        return NetworkTransport(self._settings.printer)

    def print_document(self, doc: Document) -> list[BlockWarning]:
        rendered = self.render(doc)  # render first: block errors never reach the printer
        self._transport().send(rendered.data)
        return rendered.warnings

    def check_printer(self) -> str:
        transport = self._transport()
        transport.check()
        return f"Printer at {transport.address} is reachable"

    def print_test_page(self) -> None:
        self.print_document(build_test_page())

    def render_codepage_test(self) -> bytes:
        """One line of Cyrillic per (ESC t n, encoding) candidate, each labelled.

        Before each candidate the printer is switched to page 0 (PC437, no Cyrillic),
        so a page number the printer ignores shows up as garbage instead of
        silently inheriting the previous page.
        """
        init = self._settings.printer.init_bytes
        out = bytearray(init)
        sample = "Съешь же ещё этих булок"
        for page, encoding in CODEPAGE_CANDIDATES:
            out += b"\x1b\x74\x00" + b"\x1b\x74" + bytes([page])
            out += f"ESC t {page} + {encoding}: ".encode("ascii") + sample.encode(encoding) + b"\n"
        # Back to the configured code page, then feed and cut.
        out += init + b"\n" * max(3, self._settings.printer.feed_before_cut) + b"\x1d\x56\x42\x00"
        return bytes(out)

    def print_codepage_test(self) -> None:
        self._transport().send(self.render_codepage_test())


# (ESC t n, Python codec) pairs commonly used for Cyrillic on ESC/POS printers.
CODEPAGE_CANDIDATES = [
    (17, "cp866"), (17, "cp1251"),
    (46, "cp1251"), (46, "cp866"),
    (73, "cp1251"), (73, "cp866"),
    (59, "cp866"), (6, "cp1251"),
]


def build_test_page() -> Document:
    """A page that exercises fonts, sizes and the configured code page."""
    sample = "The quick brown fox / Съешь же ещё этих мягких французских булок"
    return Document(
        name="Test page",
        blocks=[
            TextBlock(text="bonnetje", align="center", bold=True, width=2, height=2),
            TextBlock(text="test page", align="center"),
            DividerBlock(),
            TextBlock(text=f"Font A: {sample}"),
            TextBlock(text=f"Font B: {sample}", font="b"),
            TextBlock(text="Bold, underlined", bold=True, underline=True),
            TextBlock(text=" Inverted ", invert=True, align="center"),
            TextBlock(text="АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"),
            TextBlock(text="абвгдеёжзийклмнопрстуфхцчшщъыьэюя"),
            DividerBlock(),
            ImageTextBlock(text="Текст картинкой", size=40, align="center", bold=True, italic=True),
            TableBlock(
                rows=[["Item", "Qty", "Price"], ["Coffee", "2", "7.00"], ["Круассан", "1", "3.50"]],
            ),
            DividerBlock(char="="),
            BarcodeBlock(data="BONNETJE-42"),
            QrBlock(data="https://github.com/python-escpos/python-escpos"),
        ],
    )
