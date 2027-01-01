import streamlit as st
from ui.api_client import TemporaryFailure, call, read_status

state = st.session_state
user = state.user
enabled = user.get("chat_enabled", False)
st.title("IEUM Chat")


def command(action, **fields):
    data = {"action": action, **fields}
    if action != "create":
        data["session_id"] = state.session["session_id"]
        if action not in ("status", "close"):
            data["revision"] = state.session["revision"]
    request = read_status if action == "status" else call
    state.session = request("POST", "/chat/session", json=data)


def reset():
    if state.get("session"):
        command("close")
    for name in ("messages", "attachment", "session", "pending", "ops", "history", "used", "chat_retry"):
        state.pop(name, None)
    st.rerun()


if st.button("새 대화"):
    reset()
lost = False
if enabled:
    previous = {e["id"] for e in state.get("session", {}).get("evidence", []) if e["selected"]}
    command("status" if state.get("session") else "create")
    current = {e["id"] for e in state.session["evidence"] if e["selected"]}
    lost = bool(previous - current)
    if lost:
        state.pop("pending", None)
        st.warning("만료되거나 취소된 근거가 있습니다. 남은 근거를 확인하고 질문을 다시 입력하세요.")
elif state.get("session"):
    st.error("보안채팅 설정이 변경되었습니다. 이전 대화는 계속할 수 없습니다.")
    st.stop()

session = state.get("session", {})
mode = session.get("state", "GENERAL")
secure = mode == "SECURE"
pending = mode == "PENDING"
items = session.get("evidence", [])
selected = [e["id"] for e in items if e["selected"]]


# Never replay an old request into a different conversation or evidence set.
context = (session.get("session_id"), session.get("revision"), mode, tuple(selected))
retry = state.get("chat_retry")
if retry and (lost or retry["context"] != context):
    state.pop("chat_retry")
    retry = None
    st.warning("대화 상태가 변경되어 이전 요청을 다시 보내지 않았습니다. 현재 대화를 확인하세요.")


def label(item):
    data = item["payload"]
    if item["kind"] == "document":
        return f"{data['doc_id']} · v{data['version']} · p.{data['page']} · {data['chunk_id']}"
    return f"{data['tool']} · {data['region']} · {data['observed_at']}"


if enabled:
    if secure:
        st.info("보안채팅 · 이 대화는 내부에서만 처리합니다. 일반채팅은 새 대화에서 시작하세요.")
    elif pending:
        st.warning(
            "기밀 답변을 받으려면 내부 전용 보안채팅으로 전환하세요. 이 대화에서는 일반 경로로 돌아갈 수 없습니다."
        )
    else:
        st.caption("일반채팅 · 승인된 질문만 외부로 전달됩니다.")
    if items:
        with st.expander(f"통합 분석 근거 · {len(selected)}개 선택", expanded=not secure):
            st.caption("근거는 최대 8개입니다. 후보 생성 후 15분간 유효합니다. 새 일반 답변은 선택하지 않은 후보를 교체합니다.")
            for item in items:
                st.text(label(item))
                st.caption("만료 " + item["expires_at"])
                if not pending:
                    action = "remove" if item["selected"] else "select"
                    if st.button(
                        "선택 해제" if item["selected"] else "근거 선택", key=action + item["id"],
                        disabled=action == "select" and len(selected) >= 8,
                    ):
                        command(action, evidence_id=item["id"])
                        st.rerun()
    if mode == "GENERAL" and user["clearance"] == "confidential":
        if st.button("보안채팅으로 전환"):
            command("prepare")
            st.rerun()
    if pending:
        yes, no = st.columns(2)
        if no.button("취소"):
            command("cancel")
            state.pop("pending", None)
            st.rerun()
        if yes.button("동의하고 전환", disabled=lost):
            command("confirm")
            st.rerun()
        st.stop()

messages = state.setdefault("messages", [])
for index, (role, text, sources, evidence) in enumerate(messages):
    with st.chat_message(role):
        st.text(text)
        used = state.get("used", {}).get(index, [])
        if role == "assistant" and not sources and not used:
            st.caption("참고할 수 있는 문서 출처가 없습니다.")
        if evidence and user.get("can_read_ops"):
            st.json(evidence)
        for s in sources:
            st.text(f"출처 · {s['doc_id']} · v{s['version']} · p.{s['page']} · {s['chunk_id']}")
        for description in used:
            st.text("사용한 사전 근거 · " + description)

if len(messages) >= 12:
    st.info("새 대화를 시작하세요.")
    st.stop()
question = st.chat_input("사내 기술 문서에 관해 질문하세요", max_chars=2000)
with st.expander("검색 설정"):
    top_k = st.number_input("검색 결과 수", 1, 20, 5)
    use_history = st.checkbox("이전 대화 포함", value=False, key="history")
    attachment = st.text_area("첨부 텍스트", max_chars=10000, key="attachment")
    ops = (
        not secure
        and user.get("can_read_ops", False)
        and st.checkbox("일반 경로 운영 근거 포함", key="ops")
    )
payload = None
if secure and state.get("pending"):
    payload = state.pop("pending")
    payload["include_ops"] = False
elif question and not lost:
    payload = dict(
        question=question,
        history=[m[1] for m in messages] if use_history else [],
        attachment=attachment,
        top_k=top_k,
        include_ops=ops,
    )
elif retry:
    st.warning(retry["message"])
    st.caption("이전 질문과 당시 설정으로 다시 요청합니다. 이미 처리됐을 수 있습니다.")
    st.text(retry["payload"]["question"])
    if st.button("다시 요청"):
        payload = retry["payload"]
    if st.button("재요청 취소"):
        state.pop("chat_retry")
        st.rerun()
if payload:
    state.pop("chat_retry", None)
    if enabled:
        payload.update(
            session_id=session["session_id"],
            revision=session["revision"],
            evidence_ids=selected if secure else [],
        )
    try:
        result = call("POST", "/chat", json=payload, recoverable=True)
    except TemporaryFailure as exc:
        state.chat_retry = dict(context=context, payload=payload, message=str(exc))
        st.rerun()
    if enabled and (not isinstance(result.get("session"), dict)
                    or result["session"].get("session_id") != session["session_id"]
                    or result["session"].get("state") not in ("GENERAL", "PENDING", "SECURE")
                    or not isinstance(result["session"].get("revision"), int)
                    or not isinstance(result["session"].get("evidence"), list)):
        st.error("대화 상태를 확인할 수 없습니다. 새로고침 후 다시 확인하세요.")
        st.stop()
    if enabled:
        state.session = result["session"]
        if state.session["state"] == "PENDING":
            state.pending = payload
            st.rerun()
    if not isinstance(result.get("answer"), str) or not isinstance(result.get("sources"), list):
        st.error("답변을 확인할 수 없습니다. 대화 상태를 확인하세요.")
        st.stop()
    messages.extend(
        [
            ("user", payload["question"], [], []),
            ("assistant", result["answer"], result["sources"], result.get("ops_evidence", [])),
        ]
    )
    used_ids = result.get("reference_sources", [])
    state.setdefault("used", {})[len(messages) - 1] = [label(e) for e in items if e["id"] in used_ids]
    st.rerun()
