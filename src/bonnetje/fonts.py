"""Locate TrueType fonts (with Cyrillic coverage) on macOS and Linux / Raspberry Pi."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from .config import FontFiles, FontSettings

_DEJAVU = "/usr/share/fonts/truetype/dejavu/"
_LIBERATION = "/usr/share/fonts/truetype/liberation/"
_MAC = "/System/Library/Fonts/Supplemental/"

# family -> list of (regular, bold, italic, bold_italic) candidates, first found wins.
_CANDIDATES: dict[str, list[tuple[str, str, str, str]]] = {
    "sans": [
        tuple(_DEJAVU + f for f in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf")),
        tuple(_LIBERATION + f for f in ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf")),
        tuple(_MAC + f for f in ("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "Arial Bold Italic.ttf")),
    ],
    "serif": [
        tuple(_DEJAVU + f for f in ("DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf", "DejaVuSerif-Italic.ttf", "DejaVuSerif-BoldItalic.ttf")),
        tuple(_LIBERATION + f for f in ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf", "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf")),
        tuple(_MAC + f for f in ("Times New Roman.ttf", "Times New Roman Bold.ttf", "Times New Roman Italic.ttf", "Times New Roman Bold Italic.ttf")),
    ],
    "mono": [
        tuple(_DEJAVU + f for f in ("DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf", "DejaVuSansMono-Oblique.ttf", "DejaVuSansMono-BoldOblique.ttf")),
        tuple(_LIBERATION + f for f in ("LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf", "LiberationMono-Italic.ttf", "LiberationMono-BoldItalic.ttf")),
        tuple(f"/System/Library/Fonts/Menlo.ttc#{i}" for i in range(4)),
        tuple(_MAC + f for f in ("Courier New.ttf", "Courier New Bold.ttf", "Courier New Italic.ttf", "Courier New Bold Italic.ttf")),
    ],
}


@dataclass(frozen=True)
class FontChoice:
    path: str | None
    synthetic_bold: bool
    synthetic_italic: bool

    def load(self, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        return _load(self.path, size)


def _split(spec: str) -> tuple[str, int]:
    """``"/path/font.ttc#2"`` -> (path, face index) for font collections."""
    path, _, index = spec.partition("#")
    return str(Path(path).expanduser()), int(index) if index.isdigit() else 0


@lru_cache(maxsize=256)
def _load(spec: str | None, size: int):
    if spec:
        path, index = _split(spec)
        return ImageFont.truetype(path, size, index=index)
    return ImageFont.load_default(size)


def _exists(spec: str) -> bool:
    return bool(spec) and Path(_split(spec)[0]).is_file()


class FontResolver:
    def __init__(self, settings: FontSettings):
        self._files = {
            family: self._resolve(family, getattr(settings, family)) for family in _CANDIDATES
        }

    @staticmethod
    def _resolve(family: str, override: FontFiles) -> FontFiles:
        if _exists(override.regular):
            return FontFiles(
                regular=override.regular,
                **{k: v for k in ("bold", "italic", "bold_italic") if _exists(v := getattr(override, k))},
            )
        for regular, bold, italic, bold_italic in _CANDIDATES[family]:
            if _exists(regular):
                return FontFiles(
                    regular=regular,
                    bold=bold if _exists(bold) else "",
                    italic=italic if _exists(italic) else "",
                    bold_italic=bold_italic if _exists(bold_italic) else "",
                )
        return FontFiles()

    def choose(self, family: str, bold: bool = False, italic: bool = False) -> FontChoice:
        files = self._files.get(family) or FontFiles()
        regular = files.regular or None
        if bold and italic and files.bold_italic:
            return FontChoice(files.bold_italic, False, False)
        if bold and italic and files.bold:
            return FontChoice(files.bold, False, True)
        if bold and italic and files.italic:
            return FontChoice(files.italic, True, False)
        if bold and not italic and files.bold:
            return FontChoice(files.bold, False, False)
        if italic and not bold and files.italic:
            return FontChoice(files.italic, False, False)
        return FontChoice(regular, bold, italic)

    def describe(self) -> dict[str, str]:
        return {family: f.regular or "(Pillow built-in)" for family, f in self._files.items()}
