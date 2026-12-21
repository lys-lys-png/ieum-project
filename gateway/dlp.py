# 합성 예시 탐지기. 정규식 미탐지는 외부 전송 허가의 근거가 아니다.
import re
import unicodedata

import pymupdf
from fastapi import HTTPException

PATTERN = re.compile(
    r"010-\d{4}-\d{4}|\d{6}-\d{7}|[\w.+-]+@[\w.-]+\.\w+|password\s*=\s*\S+",
    re.IGNORECASE,
)


def normalized(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", text)
        if unicodedata.category(c) != "Cf"
    )


def mask(text):
    if PATTERN.search(normalized(text)):
        return PATTERN.sub("[MASKED]", normalized(text))
    return PATTERN.sub("[MASKED]", text)


def sensitive(text):
    return any("기밀" in s or PATTERN.search(s) for s in (text, normalized(text)))


PDF_LIMIT = 10 * 1024 * 1024


def inspect_pdf(data):
    if len(data) > PDF_LIMIT:
        raise HTTPException(413, "PDF_TOO_LARGE")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(415, "PDF_REQUIRED")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not len(doc):
                raise ValueError
            for page in doc:
                text = page.get_text().strip()
                if not text or sensitive(text):
                    return True
            return False
    except Exception:
        raise HTTPException(422, "INVALID_PDF") from None
