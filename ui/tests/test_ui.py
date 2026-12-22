"""실제 Streamlit 실행 파일에서 OIDC 사용자와 Gateway 응답만 대체한다."""

from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import streamlit as st
from streamlit import config
from streamlit.runtime.secrets import Secrets
from streamlit.testing.v1 import AppTest


def test_login_without_user_cookie_or_secrets_file(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(
        httpx, "request", lambda *args, **kwargs: httpx.Response(200, json={"mode": "live"})
    )
    secret_paths = config.get_option("secrets.files")
    monkeypatch.setattr(st, "secrets", Secrets())
    config.set_option("secrets.files", [str(tmp_path / "secrets.toml")])
    try:
        root = Path(__file__).resolve().parents[1]
        app = AppTest.from_file(str(root / "entrypoint/streamlit_app.py"))
        app.user.clear()
        app.run()
        assert not app.exception
        assert "secrets.toml" in app.error[0].value
        assert not app.button
    finally:
        config.set_option("secrets.files", secret_paths)


@pytest.mark.parametrize(
    "gateway_url, http_host",
    [
        ("https://gateway.invalid", ""),
        ("http://gateway.app.svc.cluster.local:8000", "gateway.app.svc.cluster.local"),
    ],
)
def test_ui_session(monkeypatch, gateway_url, http_host):
    monkeypatch.setenv("GATEWAY_URL", gateway_url)
    monkeypatch.setenv("GATEWAY_HTTP_HOST", http_host)
    monkeypatch.setenv("REQUEST_TIMEOUT", "2")
    user = SimpleNamespace(is_logged_in=False, tokens={})
    state = {"role": "employee", "status": 200}

    def response(method, url, **params):
        assert url.startswith(gateway_url + "/")
        if url.endswith("/health"):
            assert "Authorization" not in params["headers"]
            return httpx.Response(200, json={"mode": "live"})
        assert params["headers"]["Authorization"] == "Bearer placeholder"
        if url.endswith("/me"):
            if state["status"] != 200:
                return httpx.Response(
                    state["status"], json={"error": {"code": "ERROR"}}
                )
            return httpx.Response(
                200,
                json={
                    "user_id": state["role"],
                    "name": "test",
                    "position": "staff",
                    "role": state["role"],
                    "department": "IT",
                    "clearance": "general",
                },
            )
        if url.endswith("/jobs/job1"):
            return httpx.Response(200, json={"status": "SUCCEEDED"})
        if url.endswith("/documents/doc1"):
            return httpx.Response(200, json={"status": "READY", "version": 2})
        assert url.endswith("/chat") and method == "POST"
        return httpx.Response(
            200,
            json={
                "answer": "test-answer",
                "sources": [
                    {"doc_id": "doc-id", "page": 1, "version": 1, "chunk_id": "ck1"}
                ],
            },
        )

    monkeypatch.setattr(st, "user", user)
    monkeypatch.setattr(httpx, "request", response)
    root = Path(__file__).resolve().parents[1]
    app = AppTest.from_file(str(root / "entrypoint/streamlit_app.py"))
    app.secrets["auth"] = {"cookie_secret": "test-cookie-secret"}

    def run():
        app.run(timeout=8)
        assert not app.exception, app.exception

    run()
    assert app.button[0].label == "로그인"
    user.is_logged_in = True
    run()
    assert "access token" in app.error[0].value
    user.tokens["access"] = "placeholder"
    run()
    app.chat_input[0].set_value("question")
    run()
    assert any("doc-id" in t.value for t in app.text)
    state["role"] = "admin"
    run()
    assert app.session_state["messages"] == []
    assert not any("doc-id" in t.value for t in app.text)
    app.switch_page(str(root / "pages/admin_documents.py"))
    run()
    assert any(b.label == "문서 등록" for b in app.button)
    app.session_state["job"] = {"job_id": "job1", "document_id": "doc1"}
    app.session_state["job_grade"] = "general"
    run()
    assert any("READY" in t.value for t in app.text)
    state["status"] = 401
    run()
    assert app.button[0].label == "다시 로그인"
    assert "token" not in app.session_state
