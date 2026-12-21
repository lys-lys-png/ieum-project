import os

import httpx
import streamlit as st
from gateway.config import base, required, seconds

from ui.auth import require_relogin


def call(method, path, **options):
    headers = {}
    if path != "/health" and "token" in st.session_state:
        headers["Authorization"] = "Bearer " + st.session_state.token
    try:
        url = base(required("GATEWAY_URL"))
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
        st.error("Gateway 주소, 연결 상태, 응답 형식을 확인하세요.")
        st.stop()
    if r.status_code == 401:
        require_relogin()
    if not r.is_success:
        reason = {
            400: "PDF를 검사할 수 없습니다.",
            403: "접근 권한 또는 처리 정책에 의해 거부됐습니다.",
            404: "작업을 찾을 수 없습니다.",
            422: "입력값이나 연동 규격을 확인하세요.",
            502: "하위 서비스 인증 또는 응답 형식을 확인하세요.",
            503: "서비스 연결 또는 설정을 확인하세요.",
        }
        st.error(
            f"{r.status_code} · "
            + reason.get(r.status_code, "요청 처리 실패")
            + " · "
            + r.headers.get("X-Request-ID", "")
        )
        st.stop()
    return data
