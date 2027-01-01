"""Exercise manual recovery against the Streamlit pages, using synthetic HTTP replies."""
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
ADMIN = dict(user_id="u", name="demo", department="IT", role="admin",
             position="staff", clearance="confidential")


@pytest.fixture(autouse=True)
def configure(monkeypatch):
    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def page(name):
    app = AppTest.from_file(str(ROOT / "pages" / name))
    app.session_state.user = ADMIN
    app.run()
    return app


def test_expired_html_clears_session_before_relogin(monkeypatch):
    calls = []

    def request(method, url, **kwargs):
        calls.append(url)
        if url.endswith("/health"):
            return httpx.Response(200, json={"mode": "live"})
        return httpx.Response(401, text="private")

    monkeypatch.setattr(st, "user", SimpleNamespace(is_logged_in=True, tokens={"access": "test"}))
    monkeypatch.setattr(httpx, "request", request)
    app = AppTest.from_file(str(ROOT / "entrypoint/streamlit_app.py"))
    names = ("token", "messages", "session", "chat_retry", "upload_retry", "pdf_confirm")
    for key in names:
        app.session_state[key] = "sensitive"
    app.run().run()
    assert not app.exception and all(key not in app.session_state for key in names)
    assert len(calls) == 2 and app.button[0].label == "다시 로그인"
    assert "private" not in app.error[0].value
    monkeypatch.setattr(st, "logout", lambda: calls.append("logout"))
    click(app, "다시 로그인")
    assert calls[-1] == "logout"


@pytest.mark.parametrize("advance", [True, False])
def test_secure_retry_only_when_unchanged(monkeypatch, advance):
    posts = []
    session = dict(session_id="session", revision=1, state="SECURE", evidence=[])

    def request(method, url, **kwargs):
        if url.endswith("/chat/session"):
            return httpx.Response(200, json=session)
        posts.append(kwargs["json"].copy())
        if len(posts) == 1:
            raise httpx.ReadTimeout("private")
        return httpx.Response(200, json=dict(session=session, answer="ok", sources=[]))

    monkeypatch.setattr(httpx, "request", request)
    app = AppTest.from_file(str(ROOT / "pages/chat.py"))
    app.session_state.user = dict(ADMIN, chat_enabled=True)
    app.run()
    app.chat_input[0].set_value("question").run()
    assert not app.exception and "초과" in app.warning[0].value
    assert "private" not in app.warning[0].value
    if advance:
        session["revision"] += 1
    app.run()
    assert len(posts) == 1
    if advance:
        assert not any(b.label == "다시 요청" for b in app.button)
    else:
        click(app, "다시 요청")
        assert len(posts) == 2 and posts[0] == posts[1] and not posts[1]["include_ops"]
        assert len(app.session_state["messages"]) == 2
    assert "chat_retry" not in app.session_state


def test_manual_upload_retry_and_poll_pause(monkeypatch):
    posts, polls = [], []

    def request(method, url, **kw):
        if method == "POST":
            posts.append((kw["headers"]["Idempotency-Key"], kw["data"], kw["files"]))
            if len(posts) == 1:
                return httpx.Response(504, text="private")
            return httpx.Response(202, json=dict(document_id="doc", job_id="job"))
        polls.append(url)
        if len(polls) == 1:
            raise httpx.ReadTimeout("private")
        if url.endswith("/jobs/job"):
            return httpx.Response(200, json=dict(status="SUCCEEDED"))
        return httpx.Response(200, json=dict(status="READY", version=1))

    monkeypatch.setattr(httpx, "request", request)
    app = page("admin_documents.py")
    app.file_uploader[0].upload("demo.pdf", b"demo", "application/pdf").run()
    click(app, "문서 등록")
    app.run()
    assert len(posts) == 1 and "504" in app.warning[0].value
    click(app, "업로드 다시 요청")
    app.run()
    assert len(polls) == 1 and "새로고침" in app.warning[0].value
    click(app, "처리 상태 새로고침")
    assert len(posts) == 2 and posts[0] == posts[1]
    assert len(polls) == 3 and any("READY" in t.value for t in app.text)


def test_changed_grade_discards_upload_retry(monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(503, json={}))
    app = page("admin_documents.py")
    app.file_uploader[0].upload("demo.pdf", b"demo", "application/pdf").run()
    click(app, "문서 등록")
    key = app.session_state["upload_key"]
    assert "upload_retry" in app.session_state
    app.radio[0].set_value("general").run()
    assert "upload_retry" not in app.session_state and app.session_state["upload_key"] != key


def test_evidence_rejection_is_not_retryable(monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(
        413, json={"error": {"code": "EVIDENCE_TOO_LARGE"}}))
    app = page("chat.py")
    app.chat_input[0].set_value("test").run()
    assert "근거" in app.error[0].value and "PDF" not in app.error[0].value
    assert "chat_retry" not in app.session_state


def test_gateway_outage_manual_reconnect(monkeypatch):
    calls = []

    def request(method, url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.ConnectError("private")
        if url.endswith("/health"):
            return httpx.Response(200, json={"mode": "live"})
        assert method == "GET" and url.endswith("/me")
        return httpx.Response(200, json=ADMIN)

    monkeypatch.setattr(st, "user", SimpleNamespace(is_logged_in=True, tokens={"access": "test"}))
    monkeypatch.setattr(httpx, "request", request)
    app = AppTest.from_file(str(ROOT / "entrypoint/streamlit_app.py"))
    app.run()
    assert len(calls) == 1 and "private" not in app.warning[0].value
    click(app, "연결 다시 확인")
    assert len(calls) == 3 and app.chat_input


def test_confirmed_upload_reuses_choice_on_timeout(monkeypatch):
    posts = []

    def request(method, url, **kwargs):
        if method == "GET":
            return httpx.Response(200, json=dict(status="QUEUED"))
        posts.append((kwargs["headers"]["Idempotency-Key"], kwargs["data"]))
        if len(posts) == 1:
            return httpx.Response(409, json=dict(code="CONFIRM_REQUIRED", type="restricted",
                                                 confirmation="ticket", can_confidential=True))
        if len(posts) == 2:
            raise httpx.ReadTimeout("private")
        return httpx.Response(202, json=dict(document_id="doc", job_id="job",
                                             classification="confidential"))

    monkeypatch.setattr(httpx, "request", request)
    app = page("admin_documents.py")
    app.radio[0].set_value("general")
    app.file_uploader[0].upload("demo.pdf", b"demo", "application/pdf").run()
    click(app, "문서 등록")
    click(app, "기밀 문서로 등록")
    assert len(posts) == 2 and posts[1][1]["action"] == "confidential"
    click(app, "업로드 다시 요청")
    assert posts[1] == posts[2] and app.session_state["job_grade"] == "confidential"
