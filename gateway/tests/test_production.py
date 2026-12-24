"""배포 팩토리를 실행한다. 외부 키 조회와 D/E HTTP 전송만 로컬에서 대체한다."""

import itertools
import json
import time
from hashlib import sha256
from types import SimpleNamespace

import httpx
import jwt
import pymupdf
import pytest
import secrets
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from gateway.main import production
from gateway.policy import allowed
from gateway.schemas import User

JOB = "fcca786c-f1ef-4ea7-97a8-81c4b10bb158"
DOC = "339cc040-fe10-4b5a-80c8-55c5f423d699"
BASE = "https://issuer.invalid/pool"
QUESTION = "테스트용 승인 질문"
PERMISSIONS = (
    "chat:use",
    "document:read_general",
    "document:read_confidential",
    "document:upload",
    "document:list",
    "document:status",
    "document:delete",
    "infra:read",
    "security:read",
    "user:manage",
    "document:download",
)


@pytest.mark.parametrize(
    "department,role,grade",
    list(
        itertools.product(
            ["IT", "HR", "Finance"], ["employee", "admin"], ["general", "confidential"]
        )
    ),
)
@pytest.mark.parametrize("permission", PERMISSIONS)
def test_permission_matrix(department, role, grade, permission):
    u = User(
        user_id="test",
        name="test",
        position="",
        role=role,
        department=department,
        clearance=grade,
    )
    expected = {"chat:use", "document:read_general"}
    if role == "admin":
        expected.update(
            {"document:upload", "document:list", "document:status", "document:delete"}
        )
    if grade == "confidential":
        expected.add("document:read_confidential")
    assert allowed(u, permission) == (permission in expected)
    assert not allowed(u, "unknown")


@pytest.fixture(scope="module")
def keys():
    return tuple(
        rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2)
    )


@pytest.fixture
def env(tmp_path, monkeypatch, keys):
    identity, service = keys
    key = tmp_path / "service"
    key.write_bytes(
        service.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    handle = tmp_path / "e-secret"
    handle.write_bytes(secrets.token_hex(32).encode())
    questions = tmp_path / "questions"
    questions.write_text(sha256(QUESTION.encode()).hexdigest())
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Synthetic test only")
        pdf = doc.tobytes()
    pdfs = tmp_path / "pdfs"
    pdfs.write_text(sha256(pdf).hexdigest())
    for name, value in {
        "COGNITO_ISSUER": BASE,
        "COGNITO_JWKS_URL": BASE + "/.well-known/jwks.json",
        "COGNITO_CLIENT_ID": "test-ui",
        "REQUEST_TIMEOUT": "2",
        "SERVICE_KEY_FILE": str(key),
        "SERVICE_KID": "test-svc",
        "E_JWT_ALGORITHM": "HS256",
        "E_JWT_SECRET_FILE": str(handle),
        "APPROVED_QUESTIONS_FILE": str(questions),
        "APPROVED_PDFS_FILE": str(pdfs),
        "INTERNAL_RAG_URL": "https://internal-d.invalid",
        "AWS_RAG_URL": "https://external-d.invalid",
        "INTERNAL_DOCUMENT_URL": "https://internal-e.invalid",
        "AWS_DOCUMENT_URL": "https://external-e.invalid",
        "DOCUMENT_STATE_DB": str(tmp_path / "state.db"),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key",
        lambda self, kid: SimpleNamespace(key=identity.public_key()),
    )

    def headers(
        role="admin", dept="IT", grade="confidential", wrong_key=False, **extra
    ):
        data = {
            "sub": "test-user",
            "client_id": "test-ui",
            "iss": BASE,
            "exp": int(time.time()) + 90,
            "token_use": "access",
            "cognito:groups": [role, "dept_" + dept.lower(), "clearance_" + grade],
        }
        token = jwt.encode(
            data | extra,
            service if wrong_key else identity,
            algorithm="RS256",
            headers={"kid": "test-user-key"},
        )
        return {"Authorization": "Bearer " + token}

    ctx = SimpleNamespace(
        calls=[],
        failure=False,
        headers=headers,
        pdf=pdf,
        patch={},
        client=TestClient(production()),
        upstream_status=None,
    )

    def exchange(self, req):
        host = req.url.host
        ctx.calls.append((host, req.url.path))
        assert host in {
            "internal-d.invalid",
            "external-d.invalid",
            "internal-e.invalid",
            "external-e.invalid",
        }
        is_d = host.endswith("-d.invalid")
        token = req.headers["authorization"].removeprefix("Bearer ")
        claims = jwt.decode(
            token, service.public_key() if is_d else handle.read_bytes(),
            algorithms=["RS256" if is_d else "HS256"],
            issuer="urn:ieum:gateway" if is_d else "ieum-gateway",
            audience="D" if is_d else "document-api",
        )
        assert claims["sub"] == "test-user" and 0 < claims["exp"] - time.time() <= 60
        assert claims["exp"] - claims["iat"] == 60
        assert claims["classification"] in ("GENERAL", "CONFIDENTIAL", "UNCLASSIFIED")
        if is_d:
            assert claims["route"] == host.split("-")[0].upper()
            assert claims["role"] in ("ADMIN", "EMPLOYEE")
            assert claims["clearance"] in ("GENERAL", "CONFIDENTIAL")
            ctx.rid = req.headers["X-Request-ID"]
        else:
            assert claims["role"] == "admin"
            ctx.key = req.headers.get("Idempotency-Key")
        if host.startswith("external"):
            assert claims["classification"] == "GENERAL"
        if ctx.failure:
            raise httpx.ReadTimeout("simulated")
        if ctx.upstream_status:
            return httpx.Response(ctx.upstream_status, json={"error": {"code": "test"}})
        if is_d:
            assert req.url.path == "/chat" and req.method == "POST"
            ctx.body = json.loads(req.read())
            assert set(ctx.body) == {"question", "history", "attachment", "top_k", "include_ops"}
            return httpx.Response(
                200,
                json={
                    "answer": "ok",
                    "sources": [],
                    "ops_evidence": [],
                    "request_id": "d1",
                }
                | ctx.patch,
            )
        if req.method == "POST":
            assert req.url.path == "/documents"
            body = req.read()
            assert b'name="file"' in body and b"application/pdf" in body
            return httpx.Response(202, json=dict(job_id=JOB, document_id=DOC, status="PENDING"))
        assert req.method == "GET"
        if req.url.path == "/documents/" + DOC:
            return httpx.Response(200, json=dict(document_id=DOC, version=1, status="READY"))
        assert req.url.path == "/jobs/" + JOB
        return httpx.Response(200, json=dict(job_id=JOB, document_id=DOC, status="SUCCEEDED"))

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", exchange)
    yield ctx
    ctx.client.close()


def ask(e, text, **extra):
    return e.client.post("/chat", headers=e.headers(), json={"question": text, **extra})


def upload(e, grade="confidential", role="admin", department="IT", raw=None):
    return e.client.post(
        "/documents",
        headers=e.headers(role),
        data={"department": department, "classification": grade},
        files={"file": ("test.pdf", e.pdf if raw is None else raw, "application/pdf")},
    )


def test_routes(env):
    c = env.client
    assert set(c.app.openapi()["paths"]) == {
        "/health", "/ready",
        "/.well-known/jwks.json",
        "/me",
        "/chat",
        "/documents",
        "/jobs/{job_id}", "/documents/{document_id}", "/auth/me",
    }
    assert c.get("/health").json()["mode"] == "live"
    assert c.post("/lab/login/example").status_code == 404
    assert c.get("/lab/jwks").status_code == 404
    key = c.get("/.well-known/jwks.json").json()["keys"][0]
    assert key["kid"] == "test-svc" and "d" not in key
    assert c.get("/me").status_code == 401
    assert c.get("/me", headers=env.headers()).json()["department"] == "IT"


@pytest.mark.parametrize(
    "extra,status",
    [
        ({"iss": "wrong"}, 401),
        ({"client_id": "wrong"}, 401),
        ({"token_use": "id"}, 401),
        ({"exp": 1}, 401),
        ({"wrong_key": True}, 401),
        ({"cognito:groups": []}, 403),
        (
            {"cognito:groups": ["admin", "employee", "dept_it", "clearance_general"]},
            403,
        ),
    ],
)
def test_identity(env, extra, status):
    assert env.client.get("/me", headers=env.headers(**extra)).status_code == status
    assert not env.calls


def test_approved_question(env):
    r = ask(env, QUESTION)
    assert r.status_code == 200 and r.json()["sources"] == []
    assert env.calls == [("external-d.invalid", "/chat")]
    assert not any(k.startswith("x-lab") for k in r.headers)


@pytest.mark.parametrize("field", ["question", "history", "attachment"])
def test_masking(env, field):
    sample = "０１０-１２３４-５６７８"
    env.patch = {"answer": "user@example.invalid"}
    args = {"question": QUESTION, field: [sample] if field == "history" else sample}
    r = env.client.post("/chat", headers=env.headers(), json=args)
    assert r.status_code == 200 and r.json()["answer"] == "[MASKED]"
    assert env.body[field] == (["[MASKED]"] if field == "history" else "[MASKED]")
    assert env.calls == [("internal-d.invalid", "/chat")]


@pytest.mark.parametrize(
    "question,extra",
    [
        ("미승인", {}),
        (QUESTION, {"history": ["이전 질문"]}),
        (QUESTION, {"attachment": "텍스트"}),
    ],
)
def test_unclassified(env, question, extra):
    assert ask(env, question, **extra).status_code == 403
    assert not env.calls


def test_clearance(env):
    r = env.client.post(
        "/chat",
        headers=env.headers("employee", grade="general"),
        json={"question": "기밀", "clearance": "confidential", "role": "admin"},
    )
    assert r.status_code == 403 and "answer" not in r.json()
    assert not env.calls


@pytest.mark.parametrize(
    "patch,code",
    [
        ({"ops_evidence": [{"item": "test"}]}, 403),
        ({"sources": [{"doc_id": "a"}]}, 502),
        ({"sources": [{"doc_id": "a", "page": 0, "version": 1, "chunk_id": "c"}]}, 502),
        ({"sources": [{"doc_id": "a", "page": 1, "version": 1, "chunk_id": "c"}]}, 200),
    ],
)
def test_response_validation(env, patch, code):
    env.patch = patch
    assert ask(env, QUESTION).status_code == code


@pytest.mark.parametrize("upstream,code", [(401, 502), (403, 403), (503, 503)])
def test_upstream_status(env, upstream, code):
    env.upstream_status = upstream
    assert ask(env, "기밀").status_code == code
    assert env.calls == [("internal-d.invalid", "/chat")]


@pytest.mark.parametrize("service", ["d", "e"])
def test_no_external_retry(env, service):
    env.failure = True
    result = ask(env, "기밀") if service == "d" else upload(env)
    assert result.status_code == 503
    assert env.calls == [
        (
            "internal-" + service + ".invalid",
            "/chat" if service == "d" else "/documents",
        )
    ]


@pytest.mark.parametrize(
    "params,status",
    [
        ({"role": "employee"}, 403),
        ({"department": "HR"}, 403),

        ({"raw": b"invalid"}, 415),
    ],
)
def test_denied_upload(env, params, status):
    assert upload(env, **params).status_code == status
    assert not env.calls


@pytest.mark.parametrize(
    "grade,route", [("general", "external"), ("confidential", "internal")]
)
def test_registration_and_status(env, grade, route):
    r = upload(env, grade)
    assert r.status_code == 202 and r.json() == dict(
        job_id=JOB, document_id=DOC, status="PENDING",
        classification=grade, external_approved=route == "external",
    )
    path = "/jobs/" + JOB
    for kwargs in (dict(dept="HR"), dict(sub="other")):
        assert env.client.get(path, headers=env.headers(**kwargs)).status_code == 404
    assert env.client.get(path, headers=env.headers(role="employee")).status_code == 403
    assert env.client.get(path + "X", headers=env.headers()).status_code == 422
    if grade == "confidential":
        assert env.client.get(path, headers=env.headers(grade="general")).status_code == 403
    assert len(env.calls) == 1
    with TestClient(production()) as client:
        result = client.get(path, headers=env.headers())
        assert result.json() == dict(job_id=JOB, document_id=DOC, status="SUCCEEDED")
        assert client.get("/documents/" + DOC, headers=env.headers()).json()["status"] == "READY"
    assert env.calls == [(route+"-e.invalid", p) for p in ("/documents", path, "/documents/"+DOC)]


@pytest.mark.parametrize(
    "variable", ["DOCUMENT_STATE_DB", "E_JWT_SECRET_FILE", "INTERNAL_DOCUMENT_URL"]
)
def test_missing_document_config(env, monkeypatch, variable):
    monkeypatch.delenv(variable)
    with TestClient(production()) as client:
        env.client = client
        assert upload(env).status_code == 503
    assert not env.calls
