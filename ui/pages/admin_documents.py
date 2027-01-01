from uuid import uuid4

import streamlit as st
from ui.api_client import TemporaryFailure, call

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
    st.session_state.pop("pdf_confirm", None)
    st.session_state.pop("upload_retry", None)
    show_registrations()
    st.stop()

file = st.file_uploader("PDF 선택 · 최대 10 MiB", type=["pdf"], key="pdf_upload")
grade = st.radio("등급 요청", list(GRADES), format_func=GRADES.get)
st.caption("일반을 선택해도 보안 검사를 통과하고 사전 승인된 PDF만 외부에서 처리합니다.")
state = st.session_state
if state.pop("pdf_review_reset", False):
    st.warning("확인이 만료되었거나 파일이 바뀌었습니다. 문서 등록을 다시 눌러 주세요.")
selection = (file.file_id, grade) if file is not None else None
if state.get("upload") != selection:
    state.pop("pdf_confirm", None)
    state.pop("upload_retry", None)
    state.upload = selection
    state.upload_key = uuid4().hex


def submit_document(action=None):
    fields = {"classification": grade}
    if action:
        fields.update(action=action, confirmation=state.pdf_confirm["confirmation"])
    state.pop("upload_retry", None)
    try:
        result = call(
            "POST", "/documents", recoverable=True,
            headers={"Idempotency-Key": state.upload_key},
            data=fields,
            files={"file": ("document.pdf", file.getvalue(), "application/pdf")},
        )
    except TemporaryFailure as exc:
        state.upload_retry = dict(action=action, message=str(exc))
        st.rerun()
    if result.get("code") == "CONFIRM_REQUIRED":
        state.pdf_confirm = result
    elif not all(isinstance(result.get(k), str) and result[k] for k in ("document_id", "job_id")):
        st.error("등록 결과를 확인할 수 없습니다. 다시 등록하기 전에 내 등록 문서 목록을 확인하세요.")
        st.stop()
    else:
        state.pop("poll", None)
        state.pop("pdf_confirm", None)
        state.job = result
        state.job_grade = result.get("classification", grade)
        state.document_page = 0
    st.rerun()


retry = state.get("upload_retry")
if retry:
    st.warning(retry["message"])
    st.caption("등록됐을 수 있습니다. 같은 파일과 등급, 같은 등록 키로만 재시도합니다.")
    if st.button("업로드 다시 요청"):
        submit_document(retry["action"])
    if st.button("재요청 취소"):
        state.pop("upload_retry")
        state.pop("pdf_confirm", None)
        st.rerun()

review = state.get("pdf_confirm")
if not retry and review and file is not None and grade == "general":
    contacts = review["type"] == "contacts"
    if contacts:
        labels = []
        if review["phone_count"]:
            labels.append(f"전화번호 {review['phone_count']}건")
        if review["email_count"]:
            labels.append(f"이메일 {review['email_count']}건")
        st.warning("파일에 " + ", ".join(labels) + "이 포함되어 있습니다.")
        st.caption("마스킹 시 연락처를 지운 텍스트로 새 PDF를 만듭니다. 그림과 원본 서식은 제외됩니다.")
    else:
        st.warning("민감정보가 포함되어 있거나 내용을 확인할 수 없는 페이지가 있습니다.")

    decision = None
    if contacts and st.button("마스킹 후 일반 등록"):
        decision = "redact"
    if review.get("can_confidential") is True and user.get("clearance") == "confidential":
        if st.button("기밀 문서로 등록"):
            decision = "confidential"
    else:
        st.info("현재 계정에는 기밀 문서 등록 권한이 없습니다.")
    if st.button("취소"):
        state.pop("pdf_confirm", None)
        st.rerun()
    if decision:
        submit_document(decision)
    st.stop()

if not retry and st.button("문서 등록", disabled=file is None):
    submit_document()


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
        poll.pop("paused", None)
    if not poll.get("paused") and not poll["done"] and poll["count"] < 20:
        poll["count"] += 1
        # A non-retryable HTTP error stops this run. Keep the fragment paused.
        poll["paused"] = "처리 상태를 확인하지 못했습니다."
        try:
            info = call("GET", "/jobs/" + uid, recoverable=True)
            if not isinstance(info.get("status"), str):
                raise TemporaryFailure("작업 상태 응답을 확인할 수 없습니다.")
            poll["info"] = info
            poll["done"] = info["status"] == "FAILED"
            if info["status"] == "SUCCEEDED":
                doc = call("GET", "/documents/" + job["document_id"], recoverable=True)
                if not isinstance(doc.get("status"), str) or "version" not in doc:
                    raise TemporaryFailure("문서 상태 응답을 확인할 수 없습니다.")
                poll["doc"] = doc
                poll["done"] = doc["status"] in ("READY", "FAILED")
            poll.pop("paused")
        except TemporaryFailure as exc:
            poll["paused"] = str(exc)
    if poll.get("paused"):
        st.warning(poll["paused"] + " 파일을 다시 등록하지 말고 처리 상태를 새로고침하세요.")
        st.caption("작업 ID · " + uid)
        return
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
    if retry:
        st.caption("아래 상태는 이전에 등록이 확인된 작업입니다.")
    progress(job)
