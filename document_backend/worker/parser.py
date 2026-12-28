"""Local PDF extraction only. Never send pages to an OCR service."""
from dataclasses import dataclass

import pymupdf


class PDFError(ValueError):
    """Stable worker error code without document content."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


def parse_pdf(data: bytes) -> list[Page]:
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise PDFError("DAMAGED_PDF")
    pages = []
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or (doc.metadata or {}).get("encryption"):
                raise PDFError("ENCRYPTED_PDF")
            if not doc.is_pdf or doc.is_repaired or not doc.page_count:
                raise PDFError("DAMAGED_PDF")
            for number, page in enumerate(doc, 1):
                text = page.get_text("text", sort=True).replace("\x00", "").strip()
                if text:
                    pages.append(Page(number, text))
                elif page.get_image_info():
                    # Avoid silently indexing only the text pages of mixed scans.
                    raise PDFError("OCR_REQUIRED")
    except PDFError:
        raise
    except (RuntimeError, ValueError, OSError, IndexError, pymupdf.FileDataError):
        raise PDFError("DAMAGED_PDF") from None
    if not pages:
        raise PDFError("EMPTY_PDF")
    return pages
