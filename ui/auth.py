"""Streamlit OIDC와 세션 처리. 사용자 권한은 Gateway가 판정한다."""

import streamlit as st


def logout():
    st.session_state.clear()
    st.logout()
    st.stop()


def require_relogin():
    st.session_state.clear()
    st.error("사용자 토큰이 만료됐거나 인증 설정이 일치하지 않습니다.")
    if st.button("다시 로그인"):
        logout()
    st.stop()


def require_login():
    if not st.user.is_logged_in:
        st.session_state.clear()
        st.title("IEUM")
        if st.button("로그인"):
            st.login()
        st.stop()
    if "access" not in st.user.tokens:
        st.session_state.clear()
        st.error("OIDC access token 전달 설정을 확인하세요.")
        if st.button("로그아웃"):
            logout()
        st.stop()
    st.session_state.token = st.user.tokens["access"]
