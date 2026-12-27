"""UI maps user session failures separately from downstream failures."""
import httpx
import pytest
from ui import api_client


@pytest.mark.parametrize("status", [409, 413, 415, 422, 502, 503])
def test_error_message(monkeypatch, status):
    errors = []
    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(api_client.st, "error", errors.append)
    monkeypatch.setattr(api_client.st, "stop", lambda: None)
    monkeypatch.setattr(httpx, "request", lambda *a, **kw:
        httpx.Response(status, json={}, headers={"X-Request-ID": "trace123"}))
    api_client.call("GET", "/health")
    assert "trace123" in errors[0] and "요청 처리 실패" not in errors[0]


@pytest.mark.parametrize("code, message", [
    ("E_SERVICE_AUTH_FAILED", "문서 서비스 인증"),
    ("E_INVALID_RESPONSE", "중복 등록"),
])
def test_document_upload_errors(monkeypatch, code, message):
    errors = []
    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(api_client.st, "error", errors.append)
    monkeypatch.setattr(api_client.st, "stop", lambda: None)
    monkeypatch.setattr(httpx, "request", lambda *a, **kw: httpx.Response(
        502, json={"error": {"code": code, "detail": "private"}},
        headers={"X-Request-ID": "trace123"},
    ))
    api_client.call("POST", "/documents")
    assert message in errors[0] and "trace123" in errors[0] and "private" not in errors[0]
