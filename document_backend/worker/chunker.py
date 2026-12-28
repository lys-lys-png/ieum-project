"""Produce source-aligned chunks before embedding."""
from dataclasses import dataclass
from uuid import UUID

from worker.parser import parse_pdf


@dataclass(frozen=True)
class Chunk:
    document_id: UUID
    version: int
    department: str
    classification: str
    chunk_index: int
    page: int
    content: str

    def as_source(self):
        return {
            "doc_id": str(self.document_id),
            "version": self.version,
            "page": self.page,
            "chunk_id": f"{self.document_id}:v{self.version}:{self.chunk_index}",
            "content": self.content,
        }


def chunk_pdf(data: bytes, *, document_id: UUID, version: int, department: str,
              classification: str, size: int = 800, overlap: int = 100) -> list[Chunk]:
    """Pass metadata from the validated documents row, never from the PDF."""
    if not 0 <= overlap < size:
        raise ValueError("INVALID_CHUNK_WINDOW")
    if (not isinstance(document_id, UUID) or version < 1 or not department.strip()
            or classification not in {"GENERAL", "CONFIDENTIAL", "UNCLASSIFIED"}):
        raise ValueError("INVALID_METADATA")
    chunks = []
    for page in parse_pdf(data):
        for start in range(0, len(page.text), size - overlap):
            content = page.text[start:start + size]
            if content.strip():
                chunks.append(Chunk(document_id, version, department, classification,
                                    len(chunks), page.number, content))
            if start + size >= len(page.text):
                break
    return chunks
