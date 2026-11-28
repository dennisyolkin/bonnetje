"""Command line entry point: ``bonnetje serve`` and a few scripting helpers."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .errors import BonnetjeError
from .model import Document
from .service import Bonnetje


def _load(svc: Bonnetje, ref: str) -> Document:
    path = Path(ref)
    if path.suffix == ".json" and path.is_file():
        return Document.model_validate_json(path.read_text(encoding="utf-8"))
    return svc.documents.find(ref)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bonnetje", description="Compose and print ESC/POS receipts.")
    parser.add_argument("--home", type=Path, help="data directory (default: $BONNETJE_HOME or ~/.local/share/bonnetje)")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the web UI (default)")
    serve.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to allow other devices, e.g. on a Raspberry Pi")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="auto-reload on code changes (development)")

    sub.add_parser("list", help="list saved documents")

    p_print = sub.add_parser("print", help="print a saved document (id or name) or a .json file")
    p_print.add_argument("document")

    p_render = sub.add_parser("render", help="write the raw ESC/POS bytes of a document to a file")
    p_render.add_argument("document")
    p_render.add_argument("-o", "--output", type=Path, required=True)

    sub.add_parser("test-page", help="print the built-in test page")
    sub.add_parser("codepage-test", help="print Cyrillic under several code pages to find the right one")

    args = parser.parse_args(argv)
    command = args.command or "serve"

    if command == "serve":
        import uvicorn

        if args.home:
            import os

            os.environ["BONNETJE_HOME"] = str(args.home)
        if getattr(args, "reload", False):
            uvicorn.run("bonnetje.web.asgi:app", host=args.host, port=args.port, reload=True)
        else:
            from .web import create_app

            uvicorn.run(create_app(Bonnetje(args.home)), host=getattr(args, "host", "127.0.0.1"), port=getattr(args, "port", 8000))
        return 0

    svc = Bonnetje(args.home)
    try:
        if command == "list":
            for d in svc.list_documents():
                print(f"{d.id}  {d.name}")
        elif command == "print":
            for w in svc.print_document(_load(svc, args.document)):
                print(f"warning: block {w.index + 1}: {w.message}", file=sys.stderr)
            print("Printed.")
        elif command == "render":
            args.output.write_bytes(svc.render_escpos(_load(svc, args.document)))
            print(f"Wrote {args.output}")
        elif command == "test-page":
            svc.print_test_page()
            print("Printed test page.")
        elif command == "codepage-test":
            svc.print_codepage_test()
            print("Printed code page test. Use the line that reads correctly.")
    except BonnetjeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
