# bonnetje 🧾

A simple web UI for ESC/POS thermal receipt printers. Compose a print from text,
text-as-image, barcodes, QR codes and simple tables, with bold, alignment and font
size. Preview it, save it as a reusable document and print over WiFi. Runs on your
laptop or on a Raspberry Pi.

*Bonnetje* is Dutch for a small receipt.

![bonnetje editor with a live receipt preview](docs/screenshot.png)

## Features

- **Blocks:** text, text as image, pictures, tables, barcodes, QR codes, dividers and blank lines
- **Formatting:** bold, underline, inverted (white on black), alignment, font A/B, width and height 1–8×; italic and any font size for text as image
- **Live preview:** matches what is printed
- **Saved documents:** keep a document and print it again or change it later
- **Network printing:** raw TCP, port 9100, over WiFi or Ethernet
- **Configurable init sequence and text encoding:** for printers that need a code page selected first, such as for Cyrillic
- **Command line:** print saved documents from scripts or cron

## Requirements

- An ESC/POS printer reachable on the network. It was developed with an 80 mm Xprinter-style printer.
- [uv](https://docs.astral.sh/uv/). It installs a suitable Python (3.12+) by itself.

## Quick start

```sh
git clone https://github.com/dennisyolkin/bonnetje.git
cd bonnetje
uv run bonnetje serve            # opens on http://127.0.0.1:8000
```

Open **⚙ Settings**, enter the printer's IP address (port is usually 9100), click
**Check connection**, then **Print test page**.

### Command line

```sh
uv run bonnetje list                     # saved documents
uv run bonnetje print "Coffee receipt"   # print a saved document by name or id
uv run bonnetje print receipt.json       # ...or a document JSON file
uv run bonnetje render ID -o job.bin     # raw ESC/POS bytes, for debugging
uv run bonnetje test-page
uv run bonnetje codepage-test            # find the right code page for your language
```

## Blocks

| Block          | Printed as                | Options                                                        |
|----------------|---------------------------|----------------------------------------------------------------|
| Text           | printer's built-in font   | bold, underline, inverted, alignment, font A/B, width/height 1–8× |
| Text as image  | bitmap from a TTF font    | bold, italic, underline, inverted, alignment, any size, sans/serif/mono |
| Picture        | bitmap                    | upload, drag and drop or paste; dither (photos) or threshold (logos); width, alignment |
| Table          | built-in font             | header row, separator line, per-column alignment, font A/B     |
| Barcode        | bitmap                    | Code 128, EAN-13/8, UPC-A, Code 39, ITF, Codabar; bar width, height, label |
| QR code        | bitmap                    | module size, error correction, alignment                       |
| Divider, blank lines | built-in font       |                                                                |

Italic is only available for *text as image*, because ESC/POS printers have no
italic font. bonnetje word-wraps text, tables and dividers itself instead of
leaving it to the printer, so the preview breaks lines in the same places as the
print. Barcodes and QR codes are drawn as bitmaps at printer resolution, so the
preview shows exactly what is printed.

### Pictures

You can add a picture with **+ Picture** and **Choose an image**, by dropping a
file onto the editor, or by pasting one with Ctrl/⌘+V. Pasting while a picture
block is focused replaces its image; otherwise a new block is added.

- **Size:** a picture that fits the paper is printed at its original size, one
  image pixel per printer dot. A wider picture is shrunk to the paper width. Set
  **Width** (in dots) to print it at a specific size, which can also enlarge it.
  The printer prints about 8 dots per mm.
- **Style:** *dither* gives photos grey tones as dot patterns. *Threshold* keeps
  logos and text sharp; **Level** sets how dark a pixel has to be to print black.
- **Storage:** uploads are rotated upright (using the photo's EXIF data),
  transparent areas are made white, and images are stored as grayscale PNG in
  `images/<sha256>.png`. A document only stores the image id, so identical
  images are stored once. At startup, images that no saved document uses are
  deleted if they are older than a day.
- **Missing files:** if an image file is gone, the document still opens and
  prints, with an "image missing" placeholder and a warning in the preview.

## Settings

Settings are stored in `~/.local/share/bonnetje/config.toml`, next to
`documents/*.json` and `images/`. To use another directory, set `BONNETJE_HOME` or pass `--home`.
Everything can be edited in the UI.

| Setting | Default | Notes |
|---|---|---|
| `host`, `port` | `192.168.1.100`, `9100` | Printer address. |
| `init_sequence` | `\x1b\x40\x1c\x2e\x1b\x74\x11` | Sent before every job: reset (`ESC @`), leave Chinese mode (`FS .`), select code page 17 (`ESC t 17`). |
| `encoding` | `cp866` | Python codec for text. It **must match** the code page selected above (page 17 is CP866 on many printers). |
| `paper_width_px` | 576 | 576 for 80 mm paper, 384 for 58 mm. |
| `chars_per_line` / `_font_b` | 48 / 64 | 32 / 42 for 58 mm. |
| `image_impl` | `bitImageRaster` | Try `graphics` or `bitImageColumn` if images print as garbage. |

### Non-Latin text

If accented or Cyrillic text prints as garbage, click **Code page test** in
Settings, or run `uv run bonnetje codepage-test`. It prints a sample line for
several code page and encoding pairs, each labelled. Before each line it switches
to code page 0, so a code page your printer ignores prints as garbage instead of
looking correct by accident. Put the pair that reads correctly into
`init_sequence` and `encoding`.

python-escpos's `p.text()` sends its own `ESC t n` and picks the encoding
itself. bonnetje sends text as raw bytes, so the code page in `init_sequence` is
the only one in effect.

### Fonts

*Text as image* uses system fonts: DejaVu or Liberation on Linux and Raspberry Pi,
Arial, Times New Roman and Menlo on macOS. You can choose other font files in
Settings → Fonts.

## Running on a Raspberry Pi

```sh
sudo apt install fonts-dejavu-core      # usually already installed
curl -LsSf https://astral.sh/uv/install.sh | sh
git clone https://github.com/dennisyolkin/bonnetje.git ~/bonnetje
cd ~/bonnetje
uv run bonnetje serve --host 0.0.0.0 --port 8000
```

To start it at boot, use the systemd unit in
[deploy/bonnetje.service](deploy/bonnetje.service).

> **Security:** there is no authentication. Anyone who can open the page can
> print and change settings. Only expose it on a network you trust.

## Architecture

The core has no UI or HTTP code, so another UI (for example a native desktop app)
can be added without changing it.

```
src/bonnetje/
  model.py      Document and block types (pydantic). Pure data
  config.py     Settings and TOML persistence
  layout.py     Word wrapping and table layout on the character grid
  raster.py     Bitmaps: text as image, barcode, QR, printer-font emulation for the preview
  renderer.py   Document -> ESC/POS bytes (python-escpos), Document -> preview image
  transport.py  Sends bytes to the network printer
  storage.py    Saved documents (one JSON file each)
  images.py     Picture store: normalized uploads, content-addressed, garbage collected
  service.py    Bonnetje: the facade every UI talks to
  cli.py        Command line
  web/          FastAPI adapter and a static single-page UI (vanilla JS, no build step)
```

A UI creates `Bonnetje()` and calls `preview_png`, `print_document`,
`save_document` and so on, as [web/app.py](src/bonnetje/web/app.py) does.

## Development

```sh
uv run pytest                    # tests, including printing to a fake TCP printer
uv run bonnetje serve --reload   # auto-reload on code changes
```

The interactive API docs are at `/api/docs` while the server is running.

## Ideas

Not planned yet; collected for later:

- **Mobile layout.** The UI works on a phone but has many layout issues.
- **UI framework.** Consider a small framework (for example Preact, Lit, Alpine or htmx) to make the frontend code easier to read. Weigh this against having no build step.
- **SQLite storage.** Keep settings, documents and images in a single SQLite database file instead of TOML, JSON and PNG files.
- **Native desktop UI.** It would use the same `Bonnetje` service.
- **Templates.** Variables in documents, such as `{date}`, filled in when printing.
- **More connections.** USB and Bluetooth printers.
