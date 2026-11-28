"""Bitmap rendering shared by printing and preview.

Everything that is printed as an image (text-as-image, barcodes, QR codes) is
drawn here, pixel-exact at printer resolution, so the preview shows exactly the
bitmap that gets sent to the printer.
"""

from __future__ import annotations

from functools import lru_cache

import barcode
import qrcode
from barcode.errors import BarcodeError
from PIL import Image, ImageDraw, ImageOps
from qrcode.exceptions import DataOverflowError

from .config import PrinterSettings
from .fonts import FontResolver
from .model import Align, BarcodeBlock, ImageBlock, ImageTextBlock, QrBlock

WHITE, BLACK = 255, 0
ITALIC_SHEAR = 0.2


def to_mono(img: Image.Image) -> Image.Image:
    """Hard threshold to a 1-bit image (black = printed dot)."""
    return img.convert("L").point(lambda v: 255 if v >= 128 else 0, mode="1")


def place(img: Image.Image, paper_w: int, align: Align) -> Image.Image:
    """Pad ``img`` horizontally to the full paper width according to ``align``."""
    if img.width >= paper_w:
        return img.crop((0, 0, paper_w, img.height)) if img.width > paper_w else img
    x = {"left": 0, "center": (paper_w - img.width) // 2, "right": paper_w - img.width}[align]
    canvas = Image.new("L", (paper_w, img.height), WHITE)
    canvas.paste(img.convert("L"), (x, 0))
    return canvas


# --------------------------------------------------------------------------- text as image


def _break_words(text: str, fits) -> list[str]:
    lines: list[str] = []
    for paragraph in text.replace("\r\n", "\n").split("\n"):
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = f"{current} {word}" if current else word
            if fits(candidate):
                current = candidate
                continue
            if current:
                lines.append(current)
            # A single word wider than the paper is broken by characters.
            current = ""
            for ch in word:
                if fits(current + ch) or not current:
                    current += ch
                else:
                    lines.append(current)
                    current = ch
        lines.append(current.rstrip())
    return lines


def text_image(block: ImageTextBlock, paper_w: int, fonts: FontResolver) -> Image.Image:
    choice = fonts.choose(block.family, block.bold, block.italic)
    font = choice.load(block.size)
    stroke = max(1, round(block.size / 28)) if choice.synthetic_bold else 0
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + 2 * stroke
    shear_px = int(ITALIC_SHEAR * line_h) + 1 if choice.synthetic_italic else 0

    def text_w(s: str) -> int:
        return int(font.getlength(s)) + 2 * stroke + shear_px

    lines = _break_words(block.text, lambda s: text_w(s) <= paper_w)
    spacing = max(2, block.size // 8)
    out = Image.new("L", (paper_w, max(1, len(lines) * (line_h + spacing))), WHITE)

    for i, line in enumerate(lines):
        w = max(1, text_w(line))
        img = Image.new("L", (w, line_h), WHITE)
        draw = ImageDraw.Draw(img)
        draw.fontmode = "1"  # no anti-aliasing: thermal heads print 1-bit dots
        draw.text((stroke, stroke), line, font=font, fill=BLACK, stroke_width=stroke, stroke_fill=BLACK)
        if block.underline and line:
            thickness = max(1, block.size // 14)
            y = stroke + ascent + max(1, descent // 3)
            draw.rectangle((0, y, w - shear_px - 1, min(line_h - 1, y + thickness - 1)), fill=BLACK)
        if shear_px:
            img = img.transform(
                (w, line_h),
                Image.Transform.AFFINE,
                (1, ITALIC_SHEAR, -ITALIC_SHEAR * line_h, 0, 1, 0),
                resample=Image.Resampling.NEAREST,
                fillcolor=WHITE,
            )
        out.paste(place(img, paper_w, block.align), (0, i * (line_h + spacing)))

    if block.invert:
        out = ImageOps.invert(out)
    return to_mono(out)


# --------------------------------------------------------------------------- barcode

_SYMBOLOGIES = {
    "code128": ("code128", {}),
    "ean13": ("ean13", {}),
    "ean8": ("ean8", {}),
    "upca": ("upca", {}),
    "code39": ("code39", {"add_checksum": False}),
    "itf": ("itf", {}),
    "codabar": ("codabar", {}),
}


def barcode_image(block: BarcodeBlock, paper_w: int, fonts: FontResolver) -> Image.Image:
    data = block.data.strip()
    if not data:
        raise ValueError("Barcode data is empty")
    name, options = _SYMBOLOGIES[block.symbology]
    try:
        code = barcode.get(name, data, options=options)
        modules = code.build()[0]
        label = code.get_fullcode()
    except (BarcodeError, ValueError, IndexError, KeyError) as exc:
        raise ValueError(f"Invalid {block.symbology.upper()} data: {exc}") from exc

    mw = block.module_width
    quiet = 10
    width = (len(modules) + 2 * quiet) * mw
    if width > paper_w:
        raise ValueError(
            f"Barcode is {width} dots wide but the paper is {paper_w}; "
            "use a thinner bar width or shorter data"
        )

    font = fonts.choose("mono").load(22) if block.show_text else None
    text_h = (sum(font.getmetrics()) + 4) if font else 0
    img = Image.new("L", (width, block.height + text_h), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    x = quiet * mw
    for bit in modules:
        if bit == "1":
            draw.rectangle((x, 0, x + mw - 1, block.height - 1), fill=BLACK)
        x += mw
    if font:
        tw = font.getlength(label)
        draw.text(((width - tw) / 2, block.height + 4), label, font=font, fill=BLACK)
    return to_mono(place(img, paper_w, block.align))


# --------------------------------------------------------------------------- QR code

_EC = {
    "L": qrcode.constants.ERROR_CORRECT_L,
    "M": qrcode.constants.ERROR_CORRECT_M,
    "Q": qrcode.constants.ERROR_CORRECT_Q,
    "H": qrcode.constants.ERROR_CORRECT_H,
}


def qr_image(block: QrBlock, paper_w: int) -> Image.Image:
    if not block.data:
        raise ValueError("QR code data is empty")
    qr = qrcode.QRCode(error_correction=_EC[block.error_correction], box_size=1, border=2)
    qr.add_data(block.data)
    try:
        qr.make(fit=True)
    except DataOverflowError as exc:
        raise ValueError("Too much data for a QR code") from exc
    matrix = qr.get_matrix()
    n = len(matrix)
    size = n * block.module_size
    if size > paper_w:
        raise ValueError(
            f"QR code is {size} dots wide but the paper is {paper_w}; use a smaller module size"
        )
    small = Image.new("L", (n, n), WHITE)
    small.putdata([BLACK if cell else WHITE for row in matrix for cell in row])
    img = small.resize((size, size), Image.Resampling.NEAREST)
    return to_mono(place(img, paper_w, block.align))


# --------------------------------------------------------------------------- pictures


def picture_size(block: ImageBlock, img: Image.Image, paper_w: int) -> tuple[int, int]:
    """Original size, shrunk to the paper; or the requested width (never wider than the paper)."""
    width = min(block.width or img.width, paper_w)
    height = max(1, round(img.height * width / img.width))
    return width, height


def picture_image(block: ImageBlock, img: Image.Image, paper_w: int) -> Image.Image:
    size = picture_size(block, img, paper_w)
    gray = img.convert("L")
    if size != gray.size:
        gray = gray.resize(size, Image.Resampling.LANCZOS)
    if block.mode == "threshold":
        mono = gray.point(lambda v: 255 if v >= block.threshold else 0, mode="1")
    else:
        mono = gray.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    return to_mono(place(mono, paper_w, block.align))


def missing_picture(block: ImageBlock, paper_w: int, fonts: FontResolver) -> Image.Image:
    """A dashed box saying the image is missing, printed instead of the picture."""
    width = min(block.width or paper_w // 2, paper_w)
    height = max(60, width // 3)
    img = Image.new("L", (width, height), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    dash = 8
    for x in range(0, width, dash * 2):
        draw.line((x, 0, min(x + dash, width - 1), 0), fill=BLACK, width=2)
        draw.line((x, height - 2, min(x + dash, width - 1), height - 2), fill=BLACK, width=2)
    for y in range(0, height, dash * 2):
        draw.line((0, y, 0, min(y + dash, height - 1)), fill=BLACK, width=2)
        draw.line((width - 2, y, width - 2, min(y + dash, height - 1)), fill=BLACK, width=2)
    draw.line((0, 0, width - 1, height - 1), fill=BLACK)
    draw.line((0, height - 1, width - 1, 0), fill=BLACK)
    font = fonts.choose("sans").load(max(12, min(24, width // 10)))
    label = "image missing"
    tw = font.getlength(label)
    asc, desc = font.getmetrics()
    box = ((width - tw) / 2 - 6, (height - asc - desc) / 2 - 3, (width + tw) / 2 + 6, (height + asc + desc) / 2 + 3)
    draw.rectangle(box, fill=WHITE)
    draw.text(((width - tw) / 2, (height - asc - desc) / 2), label, font=font, fill=BLACK)
    return to_mono(place(img, paper_w, block.align))


# --------------------------------------------------------------------------- printer font emulation (preview only)


def cell_size(settings: PrinterSettings, font: str) -> tuple[int, int]:
    cell_w = max(4, settings.paper_width_px // settings.cpl(font))
    cell_h = cell_w * 2 if font == "a" else round(cell_w * 17 / 9)
    return cell_w, cell_h


def line_pitch(settings: PrinterSettings, cell_h: int, height_mult: int) -> int:
    """Default ESC/POS line spacing is 1/6 inch (30 dots at 203 dpi)."""
    default_spacing = round(cell_size(settings, "a")[1] * 1.25)
    return max(default_spacing, cell_h * height_mult)


@lru_cache(maxsize=32)
def _fit_mono(fonts: FontResolver, cell_w: int, cell_h: int):
    choice = fonts.choose("mono")
    best = choice.load(8)
    for size in range(8, cell_h * 2):
        f = choice.load(size)
        if f.getlength("M") > cell_w or sum(f.getmetrics()) > cell_h + 2:
            break
        best = f
    return best


def native_text_image(
    lines: list[str],
    *,
    settings: PrinterSettings,
    fonts: FontResolver,
    font: str = "a",
    width: int = 1,
    height: int = 1,
    bold: bool = False,
    underline: bool = False,
    invert: bool = False,
    align: Align = "left",
) -> Image.Image:
    """Approximate how the printer's built-in font would print these lines."""
    paper_w = settings.paper_width_px
    cell_w, cell_h = cell_size(settings, font)
    pitch = line_pitch(settings, cell_h, height)
    glyphs = _fit_mono(fonts, cell_w, cell_h)
    ascent, descent = glyphs.getmetrics()
    y_off = max(0, (cell_h - ascent - descent) // 2)
    fg, bg = (WHITE, BLACK) if invert else (BLACK, WHITE)

    out = Image.new("L", (paper_w, max(1, pitch * len(lines))), WHITE)
    for i, line in enumerate(lines):
        if not line:
            continue
        img = Image.new("L", (cell_w * len(line), cell_h), bg)
        draw = ImageDraw.Draw(img)
        draw.fontmode = "1"
        for k, ch in enumerate(line):
            x = k * cell_w + (cell_w - glyphs.getlength(ch)) / 2
            draw.text((x, y_off), ch, font=glyphs, fill=fg)
            if bold:
                draw.text((x + 1, y_off), ch, font=glyphs, fill=fg)
        if underline:
            draw.line((0, cell_h - 1, img.width, cell_h - 1), fill=fg)
        img = img.resize((img.width * width, cell_h * height), Image.Resampling.NEAREST)
        out.paste(place(img, paper_w, align), (0, i * pitch + (pitch - img.height)))
    return to_mono(out)


def blank(paper_w: int, height: int) -> Image.Image:
    return Image.new("1", (paper_w, max(1, height)), 1)
