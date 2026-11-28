"""Character-grid layout shared by the ESC/POS renderer and the preview.

Wrapping is done here (not by the printer) so both outputs break lines at
exactly the same places.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass

from .model import Align, TableBlock


def wrap_text(text: str, width: int) -> list[str]:
    """Word-wrap ``text`` to ``width`` columns, keeping explicit line breaks."""
    width = max(1, width)
    lines: list[str] = []
    for paragraph in text.replace("\r\n", "\n").split("\n"):
        paragraph = paragraph.rstrip()
        if not paragraph:
            lines.append("")
            continue
        lines.extend(
            textwrap.wrap(
                paragraph,
                width=width,
                replace_whitespace=False,
                drop_whitespace=True,
                break_on_hyphens=False,
                expand_tabs=True,
            )
            or [""]
        )
    return lines


def align_cell(text: str, width: int, align: Align) -> str:
    if align == "right":
        return text.rjust(width)
    if align == "center":
        return text.center(width)
    return text.ljust(width)


@dataclass(frozen=True)
class TableLine:
    text: str
    bold: bool = False


def column_widths(block: TableBlock, total: int, gap: int = 1) -> list[int]:
    ncols = max((len(r) for r in block.rows), default=0)
    if ncols == 0:
        return []
    available = max(ncols, total - gap * (ncols - 1))

    weights = block.columns_weight
    if len(weights) == ncols and all(w > 0 for w in weights):
        widths = [max(1, available * w // sum(weights)) for w in weights]
        widths[0] += available - sum(widths)
        return widths

    natural = [1] * ncols
    for row in block.rows:
        for i, cell in enumerate(row):
            natural[i] = max(natural[i], max((len(s) for s in cell.split("\n")), default=0))

    widths = natural[:]
    # Shrink the widest column one step at a time until everything fits.
    while sum(widths) > available:
        i = max(range(ncols), key=lambda k: widths[k])
        if widths[i] <= 1:
            break
        widths[i] -= 1
    # Give leftover space to the first column (typical "item ...... price").
    widths[0] += available - sum(widths)
    return widths


def layout_table(block: TableBlock, total: int, separator_char: str = "-") -> list[TableLine]:
    gap = 1
    widths = column_widths(block, total, gap)
    if not widths:
        return []
    ncols = len(widths)
    aligns: list[Align] = [
        block.columns_align[i] if i < len(block.columns_align) else ("left" if i == 0 else "right")
        for i in range(ncols)
    ]
    line_width = sum(widths) + gap * (ncols - 1)

    out: list[TableLine] = []
    for r, row in enumerate(block.rows):
        cells = list(row) + [""] * (ncols - len(row))
        wrapped = [wrap_text(c, widths[i]) or [""] for i, c in enumerate(cells)]
        height = max(len(w) for w in wrapped)
        is_header = block.header and r == 0
        for k in range(height):
            parts = [
                align_cell(wrapped[i][k] if k < len(wrapped[i]) else "", widths[i], aligns[i])
                for i in range(ncols)
            ]
            out.append(TableLine((" " * gap).join(parts).rstrip(), bold=is_header))
        if is_header and block.separator and len(block.rows) > 1:
            out.append(TableLine(separator_char * line_width))
    return out
