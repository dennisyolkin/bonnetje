"""HTTP adapter around :class:`bonnetje.service.Bonnetje`. No business logic lives here."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import Settings
from ..errors import BlockError, NotFoundError, PrinterError
from ..images import MAX_UPLOAD_BYTES, ImageError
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

    @app.exception_handler(ImageError)
    async def _image_error(_: Request, exc: ImageError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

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

    # -- images (raw request body, so no multipart dependency is needed)
    @app.post("/api/images")
    async def upload_image(request: Request) -> dict:
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > MAX_UPLOAD_BYTES:
                raise ImageError(f"Image is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        image_id, width, height = svc.add_image(bytes(data))
        return {"id": image_id, "width": width, "height": height}

    @app.get("/api/images/{image_id}")
    def get_image(image_id: str) -> FileResponse:
        path = svc.image_file(image_id)
        if not path:
            raise NotFoundError(f"Image {image_id} not found")
        # Content-addressed: the bytes behind an id never change.
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "public, max-age=31536000, immutable"})

    def _warnings(warnings) -> list[dict]:
        return [{"block": w.index, "message": w.message} for w in warnings]

    # -- rendering & printing (work on unsaved drafts, too)
    @app.post("/api/preview", response_class=Response)
    def preview(doc: Document) -> Response:
        result = svc.preview(doc)
        return Response(
            result.png,
            media_type="image/png",
            headers={"Cache-Control": "no-store", "X-Bonnetje-Warnings": json.dumps(_warnings(result.warnings))},
        )

    @app.post("/api/escpos", response_class=Response)
    def escpos(doc: Document) -> Response:
        return Response(
            svc.render_escpos(doc),
            media_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="bonnetje.bin"'},
        )

    @app.post("/api/print")
    def print_document(doc: Document) -> dict:
        return {"ok": True, "warnings": _warnings(svc.print_document(doc))}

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
