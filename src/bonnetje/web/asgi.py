"""ASGI entry point, e.g. ``uvicorn bonnetje.web.asgi:app``."""

from . import create_app

app = create_app()
