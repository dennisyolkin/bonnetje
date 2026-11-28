"""Application settings, persisted as TOML in the bonnetje home directory."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

import tomli_w
from pydantic import BaseModel, ConfigDict, Field, field_validator

# Reset printer (ESC @), leave Chinese double-byte mode (FS .), select code page 17
# (ESC t 17), which is CP866 on common Xprinter-style printers. The code page must
# match `encoding`; print the code page test to find the right pair for a printer.
DEFAULT_INIT_SEQUENCE = r"\x1b\x40\x1c\x2e\x1b\x74\x11"


def parse_byte_sequence(text: str) -> bytes:
    r"""Turn a human-editable escape string such as ``\x1b\x40`` into bytes.

    Accepts Python-style escapes (``\x1b``, ``\n``, ``\\``) and plain ASCII.
    """
    try:
        return text.encode("latin-1").decode("unicode_escape").encode("latin-1")
    except (UnicodeDecodeError, UnicodeEncodeError) as exc:
        raise ValueError(f"Invalid byte sequence {text!r}: {exc}") from exc


class PrinterSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    host: str = "192.168.1.100"
    port: int = Field(9100, ge=1, le=65535)
    timeout: float = Field(10.0, gt=0, le=120)
    init_sequence: str = Field(
        DEFAULT_INIT_SEQUENCE,
        description="Bytes sent before every print job, as escape string",
    )
    encoding: str = Field("cp866", description="Python codec matching the selected code page")
    paper_width_px: int = Field(576, ge=128, le=2048, description="Printable width in dots")
    chars_per_line: int = Field(48, ge=8, le=128, description="Characters per line in font A")
    chars_per_line_font_b: int = Field(64, ge=8, le=160, description="Characters per line in font B")
    image_impl: Literal["bitImageRaster", "graphics", "bitImageColumn"] = "bitImageRaster"
    feed_before_cut: int = Field(1, ge=0, le=20, description="Blank lines before cutting")

    @field_validator("init_sequence")
    @classmethod
    def _check_init(cls, v: str) -> str:
        parse_byte_sequence(v)
        return v

    @field_validator("encoding")
    @classmethod
    def _check_encoding(cls, v: str) -> str:
        import codecs

        try:
            codecs.lookup(v)
        except LookupError as exc:
            raise ValueError(f"Unknown encoding {v!r}") from exc
        return v

    @property
    def init_bytes(self) -> bytes:
        return parse_byte_sequence(self.init_sequence)

    def cpl(self, font: str) -> int:
        return self.chars_per_line_font_b if font == "b" else self.chars_per_line


class FontFiles(BaseModel):
    """Optional explicit font files for one family. Empty = auto-detect."""

    model_config = ConfigDict(extra="ignore")

    regular: str = ""
    bold: str = ""
    italic: str = ""
    bold_italic: str = ""


class FontSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sans: FontFiles = Field(default_factory=FontFiles)
    serif: FontFiles = Field(default_factory=FontFiles)
    mono: FontFiles = Field(default_factory=FontFiles)


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    printer: PrinterSettings = Field(default_factory=PrinterSettings)
    fonts: FontSettings = Field(default_factory=FontSettings)


def default_home() -> Path:
    env = os.environ.get("BONNETJE_HOME")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / "bonnetje"


class SettingsStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        with self.path.open("rb") as fh:
            return Settings.model_validate(tomllib.load(fh))

    def save(self, settings: Settings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(tomli_w.dumps(settings.model_dump(mode="json")), encoding="utf-8")
        tmp.replace(self.path)
