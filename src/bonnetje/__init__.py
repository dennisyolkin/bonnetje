"""bonnetje: a small UI for ESC/POS thermal receipt printers."""

__version__ = "0.1.0"


def main() -> None:
    from .cli import main as cli_main

    raise SystemExit(cli_main())
