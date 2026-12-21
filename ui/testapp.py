import streamlit as st

st.set_page_config(
    page_title="IEUM",
    layout="wide"
)

# IEUM-REVIEW [테스트 전용] 사용자가 직접 역할을 고르는 화면 시안이다. 배포 진입점이나 권한 검증 코드로 사용하지 않는다.
# 개발용 가상 인증 정보
role = st.sidebar.selectbox(
    "테스트 계정",
    ["employee", "admin"]
)

st.sidebar.title("IEUM")
st.sidebar.divider()

st.sidebar.write("이름: 김기현")
st.sidebar.write("부서: IT")
st.sidebar.write(f"역할: {role}")

# 권한별 화면 구성
if role == "admin":
    menu = st.sidebar.radio(
        "메뉴",
        ["IEUM Chat", "문서 관리", "보안 기록", "시스템 현황"]
    )
else:
    menu = "IEUM Chat"

# 페이지 렌더링
if menu == "IEUM Chat":
    st.title("IEUM chat")
    st.chat_input("무엇을 도와드릴까요?")

elif menu == "문서 관리":
    st.title("문서 관리")
    st.file_uploader("PDF 업로드", type=["pdf"])

elif menu == "보안 기록":
    st.title("보안 감사 기록")

elif menu == "시스템 현황":
    st.title("시스템 현황")