from uuid import uuid4

import streamlit as st
from ui.api_client import call

user = st.session_state.user
if user["role"] != "admin":
    st.stop()
st.title("문서 관리")
st.caption("담당 부서 · " + user["department"])
GRADES = {"unclassified": "미분류", "general": "일반", "confidential": "기밀"}


def show_registrations():
    st.caption("이 Gateway에서 본인이 등록한 문서입니다. 현재 상태는 문서를 선택하면 확인합니다.")
    page = st.session_state.get("document_page", 0)
    size = 20
    result = call("GET", "/documents", params={"offset": page * size, "limit": size})
    items = result["items"]
    if page or result["has_more"]:
        prev, label, nxt = st.columns(3)
        if prev.button("이전", disabled=page == 0):
            st.session_state.document_page = page - 1
            st.rerun()
        label.caption(f"{page + 1} 페이지")
        if nxt.button("다음", disabled=not result["has_more"]):
            st.session_state.document_page = page + 1
            st.rerun()
    if not items:
        st.info("이 페이지에 표시할 등록 문서가 없습니다.")
        return
    choices = {
        item["document_id"]: GRADES[item["classification"]] + " · " + item["document_id"]
        for item in items
    }
    uid = st.selectbox("등록 문서", list(choices), index=None,
                       format_func=choices.get, placeholder="등급과 문서 ID를 확인하고 선택하세요")
    if not uid:
        return
    path = "/documents/" + uid
    info = call("GET", path)
    if info["document_id"] != uid:
        st.error("문서 ID가 일치하지 않습니다.")
        return
    st.text(f"문서 상태 · {info['status']} · v{info['version']}")
    st.warning("삭제하면 이 문서가 검색에서 제외됩니다. 원본 PDF와 색인 정리는 별도 보관 정책을 따릅니다.")
    with st.form(f"delete:{user['user_id']}:{uid}:{info['version']}", clear_on_submit=True):
        confirmed = st.checkbox("선택한 문서 ID를 확인했으며 삭제에 동의합니다.")
        submitted = st.form_submit_button("문서 삭제")
    if not submitted:
        return
    if not confirmed:
        st.warning("삭제 확인란을 먼저 선택하세요.")
        return
    receipt = call("DELETE", path)
    if receipt.get("document_id") != uid or receipt.get("status") != "DELETED":
        st.error("삭제 결과를 확인하지 못했습니다. 문서 상태를 다시 확인하세요.")
        return
    if (st.session_state.get("job") or {}).get("document_id") == uid:
        for name in ("job", "job_grade", "upload", "upload_key", "pdf_upload"):
            st.session_state.pop(name, None)
    st.session_state.document_page = 0
    st.session_state.deleted_document = uid
    st.rerun()


if deleted := st.session_state.pop("deleted_document", None):
    st.success(f"검색 대상에서 제외했습니다. 문서 ID · {deleted}")
if st.toggle("내 등록 문서 목록 및 삭제", key="show_documents"):
    show_registrations()
    st.stop()

file = st.file_uploader("PDF 선택 · 최대 10 MiB", type=["pdf"], key="pdf_upload")
grade = st.radio("등급 요청", list(GRADES), format_func=GRADES.get)
st.caption("일반을 선택해도 보안 검사를 통과하고 사전 승인된 PDF만 외부에서 처리합니다.")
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
    st.session_state.job_grade = st.session_state.job.get("classification", grade)
    st.session_state.document_page = 0

@st.fragment(run_every=3)
def progress(job):
    uid = job["job_id"]
    poll = st.session_state.get("poll")
    if not poll or poll["id"] != uid:
        poll = st.session_state.poll = dict(id=uid, count=0, done=False)
    st.text("문서 ID · " + job["document_id"])
    if "external_approved" in job and "classification" in job:
        route = "외부 처리 승인" if job["external_approved"] else "내부 처리"
        st.caption(f"최종 등급 · {GRADES[job['classification']]}  |  {route}")
    if st.button("처리 상태 새로고침"):
        poll.update(count=0, done=False)
    if not poll["done"] and poll["count"] < 20:
        poll["count"] += 1
        poll["info"] = call("GET", "/jobs/" + uid)
        poll["done"] = poll["info"]["status"] == "FAILED"
        if poll["info"]["status"] == "SUCCEEDED":
            poll["doc"] = call("GET", "/documents/" + job["document_id"])
            poll["done"] = poll["doc"]["status"] in ("READY", "FAILED")
    if poll["count"] >= 20 and not poll["done"]:
        st.caption("자동 조회가 끝났습니다. 새로고침으로 다시 확인하세요.")
    info = poll.get("info", {"status": "PENDING"})
    st.text("작업 상태 · " + info["status"])
    if info["status"] == "QUEUED":
        st.caption("문서 등록이 완료되어 처리 순서를 기다리고 있습니다. 다시 등록할 필요가 없습니다.")
    if info["status"] == "SUCCEEDED" and "doc" in poll:
        doc = poll["doc"]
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


if job := st.session_state.get("job"):
    progress(job)
