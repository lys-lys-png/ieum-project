import streamlit as st
from ui.api_client import call

st.title("IEUM Chat")
if st.button("새 대화"):
    st.session_state.messages = []
    st.session_state.pop("attachment", None)
messages = st.session_state.setdefault("messages", [])
question = None
for role, text, sources, evidence in messages:
    with st.chat_message(role):
        st.text(text)
        if role == "assistant" and not sources:
            st.caption("참고할 수 있는 문서 출처가 없습니다.")
        if evidence and st.session_state.user["role"] == "admin":
            st.json(evidence)
        for s in sources:
            st.text(
                f"출처 · {s['doc_id']} · v{s['version']} · p.{s['page']} · {s['chunk_id']}"
            )
if len(messages) >= 12:
    st.info("새 대화를 시작하세요.")
else:
    question = st.chat_input("사내 기술 문서에 관해 질문하세요", max_chars=2000)
with st.expander("검색 설정"):
    top_k = st.number_input("검색 결과 수", 1, 20, 5)
    use_history = st.checkbox("이전 대화 포함", value=False)
    attachment = st.text_area("첨부 텍스트", max_chars=10000, key="attachment")
    ops = st.session_state.user["role"] == "admin" and st.checkbox("일반 경로 운영 근거 포함")
if question:
    result = call(
        "POST",
        "/chat",
        json={
            "question": question,
            "history": [m[1] for m in messages] if use_history else [],
            "attachment": attachment, "top_k": top_k, "include_ops": ops,
        },
    )
    messages.extend(
        [("user", question, [], []),
         ("assistant", result["answer"], result["sources"], result.get("ops_evidence", []))]
    )
    st.rerun()
