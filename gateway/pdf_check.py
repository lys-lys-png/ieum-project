"""One PDF per worker process. stdin contains the PDF, stdout only the classification."""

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

ACTIVE = re.compile(
    r"/(?:JS|JavaScript|OpenAction|AA|Launch|EmbeddedFile|EmbeddedFiles|"
    r"RichMedia|XFA|SubmitForm|ImportData|GoToR|GoToE|Filespec|Sound|Movie)\b"
)


def inspect(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if (
            doc.needs_pass
            or not 1 <= len(doc) <= 500
            or doc.is_repaired
            or doc.embfile_count()
            or doc.xref_length() > 50000
        ):
            return "invalid"
        for number in range(1, doc.xref_length()):
            if ACTIVE.search(doc.xref_object(number)):
                return "unsafe"
        restricted = False
        for page in doc:
            text = page.get_text().strip()
            reject_credentials(text)
            if not text or sensitive(text):
                restricted = True
        return "restricted" if restricted else "clear"


if __name__ == "__main__":
    try:
        result = inspect(sys.stdin.buffer.read(PDF_LIMIT + 1))
    except HTTPException:
        result = "credentials"
    except Exception:
        result = "invalid"
    print(result)
