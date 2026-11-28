"""HTTP adapter around :class:`bonnetje.service.Bonnetje`. No business logic lives here."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import Settings
from ..errors import BlockError, NotFoundError, PrinterError
from ..model import Document, DocumentSummary
from ..service import Bonnetje

STATIC = Path(__file__).parent / "static"


def create_app(service: Bonnetje | None = None) -> FastAPI:
    svc = service or Bonnetje()
    app = FastAPI(title="bonnetje", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.exception_handler(BlockError)
    async def _block_error(_: Request, exc: BlockError):
        return JSONResponse(status_code=422, content={"detail": exc.message, "block": exc.index})

    @app.exception_handler(PrinterError)
    async def _printer_error(_: Request, exc: PrinterError):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.exception_handler(NotFoundError)
    async def _not_found(_: Request, exc: NotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    # -- settings
    @app.get("/api/settings")
    def get_settings() -> dict:
        return {"settings": svc.settings.model_dump(), "fonts": svc.font_report(), "home": str(svc.home)}

    @app.put("/api/settings")
    def put_settings(settings: Settings) -> dict:
        svc.update_settings(settings)
        return get_settings()

    # -- documents
    @app.get("/api/documents")
    def list_documents() -> list[DocumentSummary]:
        return svc.list_documents()

    @app.post("/api/documents")
    def create_document(doc: Document) -> Document:
        doc.id = None
        return svc.save_document(doc)

    @app.get("/api/documents/{doc_id}")
    def get_document(doc_id: str) -> Document:
        return svc.get_document(doc_id)

    @app.put("/api/documents/{doc_id}")
    def update_document(doc_id: str, doc: Document) -> Document:
        doc.id = doc_id
        return svc.save_document(doc)

    @app.delete("/api/documents/{doc_id}", status_code=204)
    def delete_document(doc_id: str) -> Response:
        svc.delete_document(doc_id)
        return Response(status_code=204)

    # -- rendering & printing (work on unsaved drafts, too)
    @app.post("/api/preview", response_class=Response)
    def preview(doc: Document) -> Response:
        return Response(svc.preview_png(doc), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/escpos", response_class=Response)
    def escpos(doc: Document) -> Response:
        return Response(
            svc.render_escpos(doc),
            media_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="bonnetje.bin"'},
        )

    @app.post("/api/print")
    def print_document(doc: Document) -> dict:
        svc.print_document(doc)
        return {"ok": True}

    @app.post("/api/printer/check")
    def check_printer() -> dict:
        return {"ok": True, "message": svc.check_printer()}

    @app.post("/api/printer/test-page")
    def test_page() -> dict:
        svc.print_test_page()
        return {"ok": True}

    @app.post("/api/printer/codepage-test")
    def codepage_test() -> dict:
        svc.print_codepage_test()
        return {"ok": True}

    # -- UI
    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
