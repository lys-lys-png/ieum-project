"""저장소 루트에서 python -m streamlit run ui/entrypoint/streamlit_app.py 로 실행한다."""

import streamlit as st

from ui.api_client import read_status
from ui.auth import require_login, show_relogin
from ui.shell import render


def main():
    st.set_page_config(page_title="IEUM", layout="wide")
    if st.session_state.get("reauth_required"):
        show_relogin()
    if read_status("GET", "/health").get("mode") != "live":
        st.error("배포용 Gateway 연결 설정을 확인하세요.")
        st.stop()
    require_login()
    render()
