from pathlib import Path
from time import monotonic

import streamlit as st

from ui.api_client import read_status
from ui.auth import logout


@st.fragment(run_every=30)
def idle_guard():
    if monotonic() - st.session_state.get("active_at", monotonic()) >= 1800:
        logout()


def render():
    idle_guard()
    st.session_state.active_at = monotonic()
    user = read_status("GET", "/me")
    if st.session_state.get("user") != user:
        if (
            st.session_state.get("session")
            and (st.session_state.get("user") or {}).get("user_id") == user["user_id"]
        ):
            from ui.auth import close_session

            close_session()
        for k in [
            "session",
            "pending",
            "chat_retry",
            "upload_retry",
            "used",
            "history",
            "ops",
            "poll",
            "messages",
            "job",
            "upload",
            "upload_key",
            "job_grade",
            "attachment",
            "pdf_upload",
            "pdf_confirm",
            "pdf_review_reset",
            "document_page",
            "show_documents",
            "deleted_document",
        ]:
            st.session_state.pop(k, None)
    st.session_state.user = user
    with st.sidebar:
        st.subheader(" · ".join(filter(None, [user["name"], user["position"]])))
        st.caption(" / ".join([user["department"], user["role"], user["clearance"]]))
        if st.button("로그아웃"):
            logout()
    root = Path(__file__).resolve().parent / "pages"
    pages = [st.Page(root / "chat.py", title="AI Chat", default=True)]
    if user["role"] == "admin":
        pages.append(st.Page(root / "admin_documents.py", title="문서 관리"))
    st.navigation(pages).run()
