"""Exercise the deployed Gateway and verify outbound requests with its public JWKS."""
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path

import httpx
import jwt
import pymupdf
import pytest
from fastapi.testclient import TestClient

from gateway.main import production
from gateway.tests.test_production import DOC, JOB, env, keys, upload


@pytest.mark.parametrize("grade,listed,sensitive,expected,approved", [
    ("general", True, False, "general", True),
    ("general", False, False, "general", False),
    ("general", True, True, "confidential", False),
    ("confidential", True, False, "confidential", False),
    ("unclassified", True, False, "unclassified", False),
])
def test_signed_approval_and_document_lifecycle(
    env, monkeypatch, tmp_path, grade, listed, sensitive, expected, approved
):
    monkeypatch.setenv("E_JWT_ALGORITHM", "RS256")
    monkeypatch.delenv("E_JWT_SECRET_FILE")
    raw = env.pdf
    if sensitive:
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), "contact@example.org")
            raw = doc.tobytes()
    digest = sha256(raw).hexdigest()
    Path(tmp_path, "pdfs").write_text(digest if listed else "")
    route = "external" if approved else "internal"
    calls = []

    def exchange(self, req):
        calls.append(req.method)
        assert req.url.host == route + "-e.invalid"
        token = req.headers["authorization"].removeprefix("Bearer ")
        assert jwt.get_unverified_header(token)["kid"] == jwk["kid"]
        claims = jwt.decode(token, jwt.PyJWK.from_dict(jwk).key, algorithms=["RS256"],
                            issuer="urn:ieum:gateway", audience="document-api")
        assert claims["role"] == "admin" and claims["department"] == "IT"
        assert claims["route"] == route.upper() and claims["classification"] == expected.upper()
        assert claims["sub"] == "test-user" and claims["exp"] - claims["iat"] == 60
        if req.method == "POST":
            assert claims["external_approved"] is approved
            assert claims["pdf_sha256"] == digest
            assert req.headers["Idempotency-Key"] == "key-123"
            mime = BytesParser().parsebytes(
                b"Content-Type: " + req.headers["content-type"].encode() + b"\r\n\r\n" + req.read()
            )
            parts = [(part.get_param("name", header="content-disposition"),
                      part.get_payload(decode=True)) for part in mime.get_payload()]
            assert parts == [("external_approved", b"true" if approved else b"false"), ("file", raw)]
            return httpx.Response(202, json=dict(
                job_id=JOB, document_id=DOC, status="PENDING",
                classification="unclassified", external_approved=not approved,
            ))
        assert "external_approved" not in claims and "pdf_sha256" not in claims
        if req.method == "DELETE":
            return httpx.Response(200, json=dict(document_id=DOC, status="DELETED"))
        if req.url.path == "/jobs/" + JOB:
            return httpx.Response(200, json=dict(job_id=JOB, document_id=DOC, status="SUCCEEDED"))
        return httpx.Response(200, json=dict(document_id=DOC, version=1, status="READY"))

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", exchange)
    with TestClient(production()) as client:
        jwk = client.get("/.well-known/jwks.json").json()["keys"][0]
        assert jwk["alg"] == "RS256" and not set(jwk).intersection({"d", "p", "q"})
        assert client.get("/ready").status_code == 200
        headers = env.headers()
        reply = client.post(
            "/documents", headers=headers | {"Idempotency-Key": "key-123"},
            data={"classification": grade, "external_approved": str(not approved).lower()},
            files={"file": ("upload.pdf", raw, "application/pdf")},
        )
        if sensitive:
            assert reply.status_code == 409 and not calls
            assert reply.json()["code"] == "CONFIRM_REQUIRED"
            reply = client.post(
                "/documents", headers=headers | {"Idempotency-Key": "key-123"},
                data={"classification": grade, "action": "confidential",
                      "confirmation": reply.json()["confirmation"]},
                files={"file": ("upload.pdf", raw, "application/pdf")},
            )
        assert reply.status_code == 202
        assert reply.json()["external_approved"] is approved
        assert reply.json()["classification"] == expected
        assert client.get("/jobs/" + JOB, headers=headers).status_code == 200
        assert client.get("/documents/" + DOC, headers=headers).status_code == 200
        assert client.delete("/documents/" + DOC, headers=headers).status_code == 200
    assert calls == ["POST", "GET", "GET", "DELETE"]


def test_rs256_auth_failure_never_retries_with_shared_secret(env, monkeypatch):
    monkeypatch.setenv("E_JWT_ALGORITHM", "RS256")
    calls = []

    def reject(self, req):
        calls.append(jwt.get_unverified_header(req.headers["authorization"].split()[1])["alg"])
        return httpx.Response(401)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", reject)
    with TestClient(production()) as env.client:
        assert upload(env).status_code == 502
    assert calls == ["RS256"]


def test_legacy_manifest(env, monkeypatch):
    monkeypatch.delenv("E_JWT_ALGORITHM")
    with TestClient(production()) as env.client:
        assert upload(env).status_code == 202


def test_invalid_auth_config(env, monkeypatch):
    monkeypatch.setenv("E_JWT_ALGORITHM", "none")
    with pytest.raises(ValueError, match="E_JWT_ALGORITHM"):
        production()


@pytest.mark.parametrize("variable", [
    "DOCUMENT_STATE_DB", "E_JWT_SECRET_FILE", "INTERNAL_DOCUMENT_URL", "INTERNAL_RAG_URL",
])
def test_readiness_without_required_config(env, monkeypatch, variable):
    monkeypatch.delenv(variable)
    with TestClient(production()) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
    assert not env.calls


def test_references_require_chat_sessions(env, monkeypatch):
    monkeypatch.setenv("CHAT_ENABLED", "false")
    monkeypatch.setenv("CHAT_REFERENCES_ENABLED", "true")
    with pytest.raises(ValueError, match="CHAT_ENABLED"):
        production()


@pytest.mark.parametrize("status", ["PENDING", "QUEUED"])
def test_ui_shows_gateway_decision(monkeypatch, status):
    from streamlit.testing.v1 import AppTest

    def respond(method, url, **options):
        assert method == "GET" and url.endswith("/jobs/" + JOB)
        return httpx.Response(200, json={"status": status})

    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(httpx, "request", respond)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui/pages/admin_documents.py"))
    app.session_state.user = dict(user_id="admin", department="IT", role="admin")
    app.session_state.job = dict(job_id=JOB, document_id=DOC, classification="confidential",
                                 external_approved=False)
    app.run(timeout=8)
    assert not app.exception and app.radio[0].value == "unclassified"
    assert any("기밀" in t.value and "내부 처리" in t.value for t in app.caption)
    if status == "QUEUED":
        assert any("처리 순서" in t.value for t in app.caption)
