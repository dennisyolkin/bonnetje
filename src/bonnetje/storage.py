"""Saved documents, one JSON file each."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from .errors import NotFoundError
from .model import Document, DocumentSummary, new_id

_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class DocumentStore:
    def __init__(self, directory: Path):
        self.directory = directory

    def _path(self, doc_id: str) -> Path:
        if not _ID.match(doc_id):
            raise NotFoundError(f"Invalid document id {doc_id!r}")
        return self.directory / f"{doc_id}.json"

    def list(self) -> list[DocumentSummary]:
        if not self.directory.exists():
            return []
        out = []
        for path in self.directory.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                out.append(DocumentSummary.model_validate({**data, "id": path.stem}))
            except (OSError, ValueError, ValidationError):
                continue
        epoch = datetime.min.replace(tzinfo=timezone.utc)
        return sorted(out, key=lambda d: d.updated_at or epoch, reverse=True)

    def get(self, doc_id: str) -> Document:
        path = self._path(doc_id)
        if not path.exists():
            raise NotFoundError(f"Document {doc_id} not found")
        doc = Document.model_validate_json(path.read_text(encoding="utf-8"))
        doc.id = doc_id
        return doc

    def find(self, id_or_name: str) -> Document:
        """Look up by id, falling back to an exact (case-insensitive) name match."""
        try:
            return self.get(id_or_name)
        except NotFoundError:
            for summary in self.list():
                if summary.name.casefold() == id_or_name.casefold():
                    return self.get(summary.id)
            raise

    def save(self, doc: Document) -> Document:
        now = datetime.now(timezone.utc)
        doc = doc.model_copy(deep=True)
        if not doc.id:
            doc.id = new_id()
            doc.created_at = now
        doc.created_at = doc.created_at or now
        doc.updated_at = now
        path = self._path(doc.id)
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)
        return doc

    def delete(self, doc_id: str) -> None:
        path = self._path(doc_id)
        if not path.exists():
            raise NotFoundError(f"Document {doc_id} not found")
        path.unlink()
