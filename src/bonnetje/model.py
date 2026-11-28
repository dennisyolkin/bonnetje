"""Document model: a print job is a document made of an ordered list of blocks.

This module is pure data (pydantic) and has no knowledge of printers, images or
any user interface. Every presentation layer (web, desktop, CLI) exchanges these
objects with the service layer.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

Align = Literal["left", "center", "right"]
PrinterFont = Literal["a", "b"]
FontFamily = Literal["sans", "serif", "mono"]
Symbology = Literal["code128", "ean13", "ean8", "upca", "code39", "itf", "codabar"]
ErrorCorrection = Literal["L", "M", "Q", "H"]


class _Block(BaseModel):
    model_config = ConfigDict(extra="ignore")


class TextBlock(_Block):
    """Text printed with the printer's built-in font."""

    type: Literal["text"] = "text"
    text: str = ""
    align: Align = "left"
    bold: bool = False
    underline: bool = False
    invert: bool = False
    font: PrinterFont = "a"
    width: int = Field(1, ge=1, le=8, description="Horizontal size multiplier")
    height: int = Field(1, ge=1, le=8, description="Vertical size multiplier")


class ImageTextBlock(_Block):
    """Text rendered to a bitmap with a TrueType font, then printed as an image.

    Allows any font size, italics and characters the printer's code page lacks.
    """

    type: Literal["text_image"] = "text_image"
    text: str = ""
    align: Align = "left"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    invert: bool = False
    family: FontFamily = "sans"
    size: int = Field(32, ge=8, le=300, description="Font size in printer dots")


class BarcodeBlock(_Block):
    type: Literal["barcode"] = "barcode"
    data: str = ""
    symbology: Symbology = "code128"
    module_width: int = Field(2, ge=1, le=6, description="Narrowest bar, in dots")
    height: int = Field(80, ge=10, le=400, description="Bar height, in dots")
    show_text: bool = True
    align: Align = "center"


class QrBlock(_Block):
    type: Literal["qr"] = "qr"
    data: str = ""
    module_size: int = Field(6, ge=1, le=20, description="Size of one QR module, in dots")
    error_correction: ErrorCorrection = "M"
    align: Align = "center"


class TableBlock(_Block):
    """A simple monospaced table printed with the printer's built-in font."""

    type: Literal["table"] = "table"
    rows: list[list[str]] = Field(default_factory=lambda: [["", ""]])
    header: bool = True
    separator: bool = True
    columns_align: list[Align] = Field(default_factory=list)
    columns_weight: list[int] = Field(
        default_factory=list,
        description="Relative column widths; empty means sized to content",
    )
    font: PrinterFont = "a"


class ImageBlock(_Block):
    """A picture from the image store. A missing image prints a placeholder."""

    type: Literal["image"] = "image"
    image: str = Field("", description="Image id (sha256) in the image store")
    align: Align = "center"
    width: int = Field(
        0, ge=0, le=4096,
        description="Printed width in dots; 0 = original size, shrunk to fit the paper",
    )
    mode: Literal["dither", "threshold"] = "dither"
    threshold: int = Field(128, ge=1, le=254, description="Gray level that becomes black (threshold mode)")


class DividerBlock(_Block):
    type: Literal["divider"] = "divider"
    char: str = Field("-", min_length=1, max_length=1)


class FeedBlock(_Block):
    type: Literal["feed"] = "feed"
    lines: int = Field(1, ge=1, le=20)


Block = Annotated[
    Union[
        TextBlock, ImageTextBlock, ImageBlock, BarcodeBlock, QrBlock, TableBlock, DividerBlock, FeedBlock
    ],
    Field(discriminator="type"),
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Document(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    name: str = "Untitled"
    blocks: list[Block] = Field(default_factory=list)
    cut: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DocumentSummary(BaseModel):
    id: str
    name: str
    updated_at: datetime | None = None
