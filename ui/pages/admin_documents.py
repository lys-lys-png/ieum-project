from uuid import uuid4

import streamlit as st
from ui.api_client import call

user = st.session_state.user
if user["role"] != "admin":
    st.stop()
st.title("문서 관리")
st.caption("담당 부서 · " + user["department"])
file = st.file_uploader("PDF 선택 · 최대 10 MiB", type=["pdf"], key="pdf_upload")
grade = st.radio("등급 요청", ["general", "confidential", "unclassified"])
if st.button("문서 등록", disabled=file is None):
    st.session_state.pop("job", None)
    upload = (file.file_id, grade)
    if st.session_state.get("upload") != upload:
        st.session_state.upload = upload
        st.session_state.upload_key = uuid4().hex
    st.session_state.job = call(
        "POST",
        "/documents",
        headers={"Idempotency-Key": st.session_state.upload_key},
        data={"classification": grade},
        files={"file": ("document.pdf", file.getvalue(), "application/pdf")},
    )
    st.session_state.job_grade = grade
if job := st.session_state.get("job"):
    st.text("문서 ID · " + job["document_id"])
    st.button("처리 상태 새로고침")
    info = call("GET", "/jobs/" + job["job_id"])
    st.text("작업 상태 · " + info["status"])
    if info["status"] == "SUCCEEDED":
        doc = call("GET", "/documents/" + job["document_id"])
        st.text(f"문서 상태 · {doc['status']} · v{doc['version']}")
        if doc["status"] == "READY":
            if st.session_state.job_grade == "unclassified":
                st.warning("미분류 문서는 검색에서 제외됩니다.")
            else:
                st.success("문서 처리가 완료됐습니다. 검색에는 부서와 권한 제한이 적용됩니다.")
        elif doc["status"] == "FAILED":
            st.error("문서 처리 실패")
    elif info["status"] == "FAILED":
        st.error("작업 실패. 아래 작업 ID로 담당자에게 확인하세요.")
    st.caption("작업 ID · " + job["job_id"])
