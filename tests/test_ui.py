# 사전에 8000번 포트에 Mock Gateway를 실행한다. 브라우저 없이 화면 요소를 검사한다.
from streamlit.testing.v1 import AppTest

def test_employee():
    app = AppTest.from_file("../ui/app.py",default_timeout=10).run()
    app.button[0].click().run()
    assert not app.exception and len(app.chat_input)==1
    app.chat_input[0].set_value("서버 점검 순서는?").run()
    assert not app.exception and len(app.chat_message)==2

def test_admin():
    app = AppTest.from_file("../ui/app.py",default_timeout=10).run()
    app.selectbox[0].select("ADM-001").run()
    app.button[0].click().run()
    app.switch_page("pages/admin_documents.py").run()
    assert not app.exception and app.title[0].value == "문서 관리"
