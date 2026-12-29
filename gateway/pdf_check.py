"""Isolated worker. Reply with a JSON line and, only on request, the new PDF."""

import json
import re
import resource
import sys
from pathlib import Path

resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2,) * 2)
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))

# -I ignores PYTHONPATH and the current working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymupdf  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from gateway.dlp import PDF_LIMIT, reject_credentials, sensitive  # noqa: E402
from gateway.pdf_redact import filter_page, rebuild  # noqa: E402

ACTIVE = re.compile(
    r"/(?:JS|JavaScript|OpenAction|AA|Launch|EmbeddedFile|EmbeddedFiles|"
    r"RichMedia|XFA|SubmitForm|ImportData|GoToR|GoToE|Filespec|Sound|Movie)\b"
)


def blank_page(page):
    """Only absent content or a known non-painting PDF prologue is blank."""
    doc = page.parent
    if doc.xref_get_key(page.xref, "Annots")[0] != "null":
        return False
    kind, value = doc.xref_get_key(page.xref, "Contents")
    if kind == "null" or (kind == "array" and value == "[]"):
        return True
    streams = page.get_contents()
    if len(streams) != 1 or not doc.xref_is_stream(streams[0]):
        return False
    stream = streams[0]
    content = doc.xref_stream(stream)
    if not content:
        # Never interpret a failed decode as evidence of a blank page.
        return (doc.xref_get_key(stream, "Filter")[0] == "null"
                and doc.xref_get_key(stream, "Length") == ("int", "0")
                and doc.xref_stream_raw(stream) == b"")
    # ReportLab emits a transform and initial font on an otherwise empty page.
    # Unknown operators, including images and vector paths, require review.
    return len(content) <= 256 and content.split() in (
        [], b"1 0 0 1 0 0 cm BT /F1 12 Tf 14.4 TL ET".split()
    )


def inspect(data, mode):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if (
            doc.needs_pass
            or not 1 <= len(doc) <= 500
            or doc.is_repaired
            or doc.embfile_count()
            or doc.xref_length() > 50000
        ):
            raise ValueError("invalid")
        for number in range(1, doc.xref_length()):
            if ACTIVE.search(doc.xref_object(number)):
                raise ValueError("unsafe")
        restricted = False
        has_text = False
        pages = []
        phones = emails = 0
        for page in doc:
            text = page.get_text().strip()
            if mode == "legacy":
                reject_credentials(text)
                restricted |= not text or sensitive(text)
                continue
            if not text and blank_page(page):
                if mode == "redact":
                    pages.append(None)
                continue
            has_text |= bool(text)
            clean, phone_count, email_count, private = filter_page(text)
            restricted |= private
            phones += phone_count
            emails += email_count
            if mode == "redact":
                pages.append(clean)
        if restricted or (mode != "legacy" and not has_text):
            return {"kind": "restricted"}, b""
        if not (phones or emails):
            return {"kind": "clear"}, b""
        result = {"kind": "contacts", "phones": phones, "emails": emails}
        if mode != "redact":
            return result, b""
        output = rebuild(pages)
        if inspect(output, "review")[0]["kind"] != "clear":
            raise ValueError("verification failed")
        return result, output


if __name__ == "__main__":
    try:
        mode = sys.argv[1]
        header, payload = inspect(sys.stdin.buffer.read(PDF_LIMIT + 1), mode)
    except HTTPException:
        header, payload = {"kind": "credentials"}, b""
    except Exception:
        header, payload = {"kind": "invalid"}, b""
    sys.stdout.buffer.write(json.dumps(header).encode("ascii") + b"\n" + payload)
