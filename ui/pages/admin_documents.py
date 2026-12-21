import streamlit as st
from ui.api_client import call

user = st.session_state.user
if user["role"] != "admin":
    st.stop()
st.title("문서 관리")
st.caption("담당 부서 · " + user["department"])
file = st.file_uploader("PDF 선택", type=["pdf"])
grade = st.radio("등급 요청", ["general", "confidential", "unclassified"])
if st.button("문서 등록", disabled=file is None):
    st.session_state.pop("job", None)
    st.session_state.job = call(
        "POST",
        "/documents",
        data={"department": user["department"], "classification": grade},
        files={"file": ("document.pdf", file.getvalue(), "application/pdf")},
    )
if job := st.session_state.get("job"):
    st.text("문서 ID · " + job["document_id"])
    st.button("처리 상태 새로고침")
    info = call("GET", "/jobs/" + job["job_id"])
    st.text("작업 상태 · " + info["status"])
    state = info.get("document_status") or (
        info["status"]
        if info["status"] in ("READY", "FAILED", "DELETED")
        else "확인 대기"
    )
    st.info("문서 상태 · " + state)
    if info.get("error_code"):
        st.text("오류 코드 · " + info["error_code"])
    if info.get("attempts") is not None:
        st.caption("처리 시도 · " + str(info["attempts"]))
