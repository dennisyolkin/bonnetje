from bonnetje.layout import layout_table, wrap_text
from bonnetje.model import TableBlock


def test_wrap_keeps_paragraphs_and_breaks_words():
    assert wrap_text("hello world\n\nabc", 5) == ["hello", "world", "", "abc"]


def test_table_fits_width_and_aligns():
    t = TableBlock(rows=[["Item", "Qty", "Price"], ["Coffee", "2", "7.00"]])
    lines = layout_table(t, 32)
    assert lines[0].bold and not lines[2].bold
    assert set(lines[1].text) == {"-"} and len(lines[1].text) == 32
    assert lines[2].text.startswith("Coffee") and lines[2].text.endswith("2  7.00")
    assert all(len(line.text) <= 32 for line in lines)


def test_table_wraps_long_cells():
    t = TableBlock(rows=[["a very long item name that wraps", "1.00"]], header=False)
    lines = layout_table(t, 16)
    assert len(lines) > 1 and all(len(line.text) <= 16 for line in lines)
    assert lines[0].text.endswith("1.00")


def test_table_weights():
    t = TableBlock(rows=[["a", "b"]], header=False, columns_weight=[1, 1], columns_align=["left", "left"])
    assert layout_table(t, 21)[0].text == "a          b"
