# 합성 예시 탐지기. 정규식 미탐지는 외부 전송 허가의 근거가 아니다.
import re
import unicodedata

import pymupdf
from fastapi import HTTPException

PATTERN = re.compile(
    r"010-\d{4}-\d{4}|\d{6}-\d{7}|[\w.+-]+@[\w.-]+\.\w+|password\s*=\s*\S+",
    re.IGNORECASE,
)

# 클라우드 및 서비스 인증정보 탐지
CREDENTIAL = re.compile(
    r"""
    (?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])
    | eyJ[\w-]+\.[\w-]+\.[\w-]+
    | \bBearer[ \t]+[\w.~+/-]{12,}
    | -----BEGIN[ ](?:[A-Z0-9]+[ ])*PRIVATE[ ]KEY-----
    | (?:postgres(?:ql)?|mysql|mariadb|mongodb|redis)
      (?:\+[\w-]+)?://[^/\s:@]*:[^/\s@]+@
    | (?<![a-z0-9])
      (?:aws_access_key_id|(?:aws_)?secret_?access_?key
         |(?:aws_)?session_?token|api[_-]?key|client_secret|password)
      ["']?\s*[:=]\s*["']?[^\s"',}]+
    """,
    re.VERBOSE | re.IGNORECASE | re.ASCII,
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
    return any(
        "기밀" in s
        or PATTERN.search(s)
        or CREDENTIAL.search(s)
        for s in (text, normalized(text))
    )

# 인증정보 탐지 시 요청 차단
def reject_credentials(text):
    if CREDENTIAL.search(text) or CREDENTIAL.search(normalized(text)):
        raise HTTPException(403, "CREDENTIAL_DETECTED")

# AI 응답 인증정보 및 운영 식별자 보호
def protect_answer(text, evidence):
    # 기존 인증정보 탐지 함수 재활용
    try:
        reject_credentials(text)
    except HTTPException:
        raise HTTPException(
            502, "D_UNSAFE_RESPONSE"
        ) from None

    body = normalized(text).casefold()

    # 운영 근거에 포함된 내부 식별자가
    # AI 답변에 그대로 노출되는지 검사
    for item in evidence:
        data = item.get("data")

        if data is None:
            continue

        if not isinstance(data, dict):
            raise ValueError

        dbs = data.get("instances", [])
        alarms = data.get("alarm_names", [])

        if not isinstance(dbs, list) or not isinstance(alarms, list):
            raise ValueError

        for name in [db["id"] for db in dbs] + alarms:
            if not isinstance(name, str):
                raise ValueError

            key = normalized(name).strip().casefold()

            if not key or re.search(
                rf"(?<![a-z0-9_-]){re.escape(key)}(?![a-z0-9_-])",
                body,
            ):
                raise HTTPException(
                    502, "D_UNSAFE_RESPONSE"
                )

    # 기존 개인정보 마스킹 유지
    return mask(text)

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

            restricted = False

            for page in doc:
                text = page.get_text().strip()

                # 인증정보 발견 시 업로드 차단
                reject_credentials(text)

                # 기존 기밀 분류 유지
                if not text or sensitive(text):
                    restricted = True

            return restricted

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(422, "INVALID_PDF") from None
