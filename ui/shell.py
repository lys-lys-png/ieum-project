from pathlib import Path

import streamlit as st

from ui.api_client import call
from ui.auth import logout


def render():
    user = call("GET", "/me")
    if st.session_state.get("user") != user:
        for k in ["messages", "job", "upload", "upload_key", "job_grade", "attachment",
                  "pdf_upload", "document_page", "show_documents", "deleted_document"]:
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
