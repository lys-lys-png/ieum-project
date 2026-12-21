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


def inspect_pdf(data):
    # 테스트용 소형 PDF만 로컬에서 검사한다. 파싱·색인 파이프라인은 E 소관이다.
    if not data.startswith(b"%PDF-") or len(data) > 2_000_000:
        raise HTTPException(400, "INVALID_PDF")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not 1 <= len(doc) <= 10:
                raise ValueError
            pages = [p.get_text().strip() for p in doc]
            if not all(pages):
                raise ValueError
            return "\n".join(pages)
    except Exception:  # noqa: BLE001  PDF 검사 중 어떤 파서 오류가 나도 전송을 차단한다.
        raise HTTPException(400, "PDF_INSPECTION_FAILED") from None
