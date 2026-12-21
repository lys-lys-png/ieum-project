import streamlit as st
from ui.api_client import call

st.title("IEUM Chat")
if st.button("새 대화"):
    st.session_state.messages = []
messages = st.session_state.setdefault("messages", [])
question = None
for role, text, sources in messages:
    with st.chat_message(role):
        st.text(text)
        for s in sources:
            st.text(
                f"출처 · {s['doc_id']} · v{s['version']} · p.{s['page']} · {s['chunk_id']}"
            )
if len(messages) >= 12:
    st.info("새 대화를 시작하세요.")
else:
    question = st.chat_input("사내 기술 문서에 관해 질문하세요", max_chars=2000)
if question:
    result = call(
        "POST",
        "/chat",
        json={
            "question": question,
            "history": [m[1] for m in messages],
            "attachment": "",
        },
    )
    messages.extend(
        [("user", question, []), ("assistant", result["answer"], result["sources"])]
    )
    st.rerun()
