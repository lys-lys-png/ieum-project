import os

import httpx
import streamlit as st
from gateway.config import base, required, seconds

from ui.auth import require_relogin


class TemporaryFailure(Exception):
    """Only UI-safe text. The caller decides whether to offer a retry."""


def fail(message, recoverable):
    if recoverable:
        raise TemporaryFailure(message) from None
    st.error(message)
    st.stop()


def call(method, path, *, cleanup=False, recoverable=False, **options):
    headers = options.pop("headers", {})
    if path != "/health" and "token" in st.session_state:
        headers["Authorization"] = "Bearer " + st.session_state.token
    try:
        url = base(
            required("GATEWAY_URL"),
            cluster_http_host=os.getenv("GATEWAY_HTTP_HOST", ""),
        )
        # The PDF inspector has its own 7-second timeout before the E request.
        extra = 12 if method == "POST" and path == "/documents" else 5
        r = httpx.request(
            method,
            url + path,
            headers=headers,
            trust_env=False,
            follow_redirects=False,
            timeout=seconds(os.getenv("REQUEST_TIMEOUT", "10")) + extra,
            **options,
        )
    except httpx.TimeoutException:
        if not cleanup:
            fail("응답 대기 시간이 초과됐습니다. 처리 결과를 확인할 수 없습니다.", recoverable)
        return None
    except (httpx.HTTPError, ValueError, RuntimeError):
        if not cleanup:
            fail("Gateway 주소와 연결 상태를 확인하세요.", recoverable)
        return None
    if not cleanup and r.status_code == 401:
        require_relogin()
    try:
        data = r.json()
    except (ValueError, RecursionError):
        data = None
    if cleanup:
        return data if r.is_success else None
    if r.is_success and not isinstance(data, dict):
        fail("Gateway 응답 형식을 확인하세요.", recoverable)
    if (method == "POST" and path == "/documents" and r.status_code == 409
            and isinstance(data, dict) and data.get("code") == "CONFIRM_REQUIRED"
            and data.get("type") in ("contacts", "restricted")
            and data.get("confirmation")):
        return data
    if not r.is_success:
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        reason = {
            400: "PDF를 검사할 수 없습니다.",
            403: "접근 권한 또는 처리 정책에 의해 거부됐습니다.",
            404: "문서 또는 작업을 찾을 수 없습니다.",
            409: "같은 등록 키로 다른 문서를 요청했습니다.",
            413: "PDF는 10 MiB까지 등록할 수 있습니다.",
            415: "PDF 형식과 파일 유형을 확인하세요.",
            408: "응답 대기 시간이 초과됐습니다.",
            429: "요청이 많습니다. 잠시 후 다시 시도하세요.",
            504: "응답 대기 시간이 초과됐습니다. 처리 결과를 확인할 수 없습니다.",
            500: "서버 처리 중 오류가 발생했습니다.",
            422: "입력값이나 연동 규격을 확인하세요.",
            502: "하위 서비스 인증 또는 응답 형식을 확인하세요.",
            503: "서비스 연결 또는 설정을 확인하세요.",
        }
        if path == "/documents" and method == "POST":
            if code == "PDF_REVIEW_EXPIRED":
                st.session_state.pop("pdf_confirm", None)
                st.session_state.pdf_review_reset = True
                st.rerun()
            elif code == "PDF_REDACTION_FAILED":
                reason[422] = "마스킹 결과를 검증하지 못했습니다. 등록을 중단했습니다."
            elif code == "CREDENTIAL_DETECTED":
                reason[403] = "인증정보가 포함된 파일입니다. 인증정보를 제거한 뒤 다시 등록하세요."
            elif code == "INVALID_PDF":
                reason[422] = "파일을 안전하게 검사할 수 없어 등록을 중단했습니다."
        if path.startswith("/chat"):
            reason[409] = "대화 상태가 변경됐거나 근거가 만료됐습니다. 새로고침 후 다시 확인하세요."
            reason[413] = (
                "질문이나 첨부 내용의 양을 줄여 주세요." if code == "D_REQUEST_TOO_LARGE"
                else "선택한 근거의 양을 줄여 주세요. 근거를 자르지 않고 처리를 중단했습니다."
            )
            reason[404] = "대화가 만료됐거나 조회할 수 없습니다. 새 대화를 시작하세요."
            reason[503] = "대화 저장소 또는 연동 서비스에 연결할 수 없어 처리를 중단했습니다."
        if method == "DELETE":
            reason[409] = "문서 상태가 변경됐습니다. 현재 상태를 확인하세요."
            reason[502] = "삭제 결과를 확인할 수 없습니다. 문서 상태를 다시 확인하세요."
            if code == "DOCUMENT_DELETE_UNSUPPORTED":
                reason[502] = "연결된 Document API에서 삭제 기능을 지원하지 않습니다."
        if code == "E_SERVICE_AUTH_FAILED":
            reason[502] = "문서 서비스 인증에 실패했습니다. 요청 ID를 관리자에게 전달하세요."
        elif code == "E_INVALID_RESPONSE" and method == "POST" and path == "/documents":
            reason[502] = "등록 결과를 확인할 수 없습니다. 중복 등록 전에 관리자에게 요청 ID를 전달하세요."
        elif code == "CLASSIFICATION_DENIED":
            reason[403] = "미분류 입력이거나 기밀 권한이 없습니다. 승인된 질문과 대화 기록을 확인하세요."
        elif code in ("D_TIMEOUT", "E_TIMEOUT"):
            reason[503] = "응답 대기 시간이 초과됐습니다. 처리 결과를 확인할 수 없습니다."
        transient = r.status_code in (408, 429, 500, 502, 503, 504) and code not in (
            "E_SERVICE_AUTH_FAILED", "D_SERVICE_AUTH_FAILED", "D_INVALID_REFERENCES",
            "E_INVALID_RESPONSE", "D_INVALID_RESPONSE", "JOB_TARGET_CHANGED",
        )
        fail(
            f"{r.status_code} · "
            + reason.get(r.status_code, "요청 처리 실패")
            + " · "
            + r.headers.get("X-Request-ID", ""),
            recoverable and transient,
        )
    return data


def read_status(method, path, **options):
    """Offer a page refresh for prerequisite reads without replaying a write."""
    try:
        return call(method, path, recoverable=True, **options)
    except TemporaryFailure as exc:
        st.warning(str(exc))
        # The click starts a fresh script run, which repeats only the status check.
        st.button("연결 다시 확인")
        st.stop()
