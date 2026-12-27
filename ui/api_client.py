import os

import httpx
import streamlit as st
from gateway.config import base, required, seconds

from ui.auth import require_relogin


def call(method, path, *, cleanup=False, **options):
    headers = options.pop("headers", {})
    if path != "/health" and "token" in st.session_state:
        headers["Authorization"] = "Bearer " + st.session_state.token
    try:
        url = base(
            required("GATEWAY_URL"),
            cluster_http_host=os.getenv("GATEWAY_HTTP_HOST", ""),
        )
        r = httpx.request(
            method,
            url + path,
            headers=headers,
            trust_env=False,
            follow_redirects=False,
            timeout=seconds(os.getenv("REQUEST_TIMEOUT", "10")) + 5,
            **options,
        )
        data = r.json()
    except (httpx.HTTPError, ValueError, RuntimeError):
        if cleanup:
            return None
        st.error("Gateway 주소, 연결 상태, 응답 형식을 확인하세요.")
        st.stop()
    if cleanup:
        return data if r.is_success else None
    if r.status_code == 401:
        require_relogin()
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
            500: "서버 처리 중 오류가 발생했습니다.",
            422: "입력값이나 연동 규격을 확인하세요.",
            502: "하위 서비스 인증 또는 응답 형식을 확인하세요.",
            503: "서비스 연결 또는 설정을 확인하세요.",
        }
        if path.startswith("/chat"):
            reason[409] = "대화 상태가 변경됐거나 근거가 만료됐습니다. 새로고침 후 다시 확인하세요."
            reason[413] = "선택한 근거의 양을 줄여 주세요."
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
        st.error(
            f"{r.status_code} · "
            + reason.get(r.status_code, "요청 처리 실패")
            + " · "
            + r.headers.get("X-Request-ID", "")
        )
        st.stop()
    return data
