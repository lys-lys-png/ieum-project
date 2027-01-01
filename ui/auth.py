"""Streamlit OIDC와 세션 처리. 사용자 권한은 Gateway가 판정한다."""

import streamlit as st
from streamlit.errors import StreamlitAuthError, StreamlitSecretNotFoundError


def close_session():
    from ui.api_client import call
    session = st.session_state.get("session")
    if session and st.session_state.get("token"):
        return call("POST", "/chat/session", cleanup=True,
                    json={"action": "close", "session_id": session["session_id"]})


def logout():
    close_session()
    st.session_state.clear()
    st.logout()
    st.stop()


def require_relogin():
    st.session_state.clear()
    st.session_state.reauth_required = True
    # Replace the entire page even when a background job fragment saw the 401.
    st.rerun()


def show_relogin():
    st.error("사용자 토큰이 만료됐거나 인증 설정이 일치하지 않습니다.")
    if st.button("다시 로그인"):
        logout()
    st.stop()


def require_login():
    if getattr(st.user, "is_logged_in", False) is not True:
        st.session_state.clear()
        st.title("IEUM")
        try:
            configured = "auth" in st.secrets
            if configured and st.button("로그인"):
                st.login()
        except (StreamlitSecretNotFoundError, StreamlitAuthError):
            configured = False
        if not configured:
            st.error("Streamlit 인증 설정을 확인하세요. 배포용 secrets.toml에 [auth] 설정이 필요합니다.")
        st.stop()
    if "access" not in st.user.tokens:
        st.session_state.clear()
        st.error("OIDC access token 전달 설정을 확인하세요.")
        if st.button("로그아웃"):
            logout()
        st.stop()
    st.session_state.token = st.user.tokens["access"]
