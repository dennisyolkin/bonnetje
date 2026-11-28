import pytest

from bonnetje.config import parse_byte_sequence
from bonnetje.errors import BlockError
from bonnetje.model import BarcodeBlock, Document, QrBlock, TextBlock
from bonnetje.service import build_test_page


def test_parse_byte_sequence():
    assert parse_byte_sequence(r"\x1b\x40\x1c\x2e\x1b\x74\x49") == b"\x1b@\x1c.\x1btI"


def test_job_starts_with_init_sequence_and_uses_encoding(svc):
    s = svc.settings
    s.printer.init_sequence = r"\x1b\x40\x1c\x2e\x1b\x74\x49"
    s.printer.encoding = "cp1251"
    svc.update_settings(s)
    out = svc.render_escpos(Document(blocks=[TextBlock(text="Привет", width=2, height=2)], cut=False))
    assert out.startswith(b"\x1b\x40\x1c\x2e\x1b\x74\x49")
    assert "Привет".encode("cp1251") + b"\n" in out
    assert b"\x1b@" not in out[2:]  # never reset again: it would drop the code page
    assert out.count(b"\x1bt") == 1  # nothing else may switch the code page


def test_default_codepage_matches_encoding(svc):
    # Verified on the user's printer: ESC t 17 + CP866 prints Cyrillic correctly.
    p = svc.settings.printer
    assert p.init_bytes.endswith(b"\x1b\x74\x11") and p.encoding == "cp866"


def test_codepage_test_labels_each_candidate(svc):
    out = svc.render_codepage_test()
    assert b"ESC t 17 + cp866: " + "Съешь".encode("cp866") in out
    assert b"ESC t 73 + cp1251: " + "Съешь".encode("cp1251") in out
    # Each candidate starts from page 0, so an ignored ESC t n can't inherit a working page.
    assert b"\x1bt\x00\x1bt\x49ESC t 73" in out


def test_cut_is_last(svc):
    out = svc.render_escpos(Document(blocks=[TextBlock(text="x")], cut=True))
    assert out.endswith(b"\x1dVB\x00")


def test_test_page_renders(svc):
    assert len(svc.render_escpos(build_test_page())) > 1000
    assert svc.preview_png(build_test_page()).startswith(b"\x89PNG")


@pytest.mark.parametrize(
    "block",
    [BarcodeBlock(data="12AB", symbology="ean13"), BarcodeBlock(data=""), QrBlock(data="x", module_size=20),
     BarcodeBlock(data="X" * 60, module_width=6)],
)
def test_bad_blocks_report_their_index(svc, block):
    doc = Document(blocks=[TextBlock(text="ok"), block])
    if isinstance(block, QrBlock):
        s = svc.settings
        s.printer.paper_width_px = 128
        svc.update_settings(s)
    with pytest.raises(BlockError) as exc:
        svc.preview_png(doc)
    assert exc.value.index == 1
