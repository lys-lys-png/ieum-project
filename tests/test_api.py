import time
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import rag.main as main_module
from rag.config import settings
from rag.service import RagService
from rag.providers.llm import FailingLLMProvider

client = TestClient(main_module.app)
DOC_HR_ID = "11111111-1111-1111-1111-111111111111"


def _generate_rs256_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv_pem, pub_pem


def test_healthz_propagates_request_id_header():
    res = client.get("/healthz", headers={"X-Request-ID": "REQ-HEALTH-001"})
    assert res.status_code == 200
    assert res.headers["x-request-id"] == "REQ-HEALTH-001"
    assert res.json()["service"] == "ieum-rag"


def test_chat_endpoint_matches_gateway_contract():
    res = client.post(
        "/chat",
        headers={
            "X-Request-ID": "REQ-CHAT-200",
            "x-dev-user": "u-hr",
            "x-dev-role": "employee",
            "x-dev-dept": "HR",
            "x-dev-clearance": "general",
        },
        json={"question": "연차 휴가는 며칠인가요?", "history": ["안녕"], "attachment": ""},
    )
    assert res.status_code == 200
    assert res.headers["x-request-id"] == "REQ-CHAT-200"
    body = res.json()
    assert set(body.keys()) == {"answer", "sources", "ops_evidence", "request_id"}
    assert body["request_id"] == "REQ-CHAT-200"
    assert body["sources"][0]["doc_id"] == DOC_HR_ID
    assert body["ops_evidence"] == []


def test_chat_jwt_rs256_returns_401_on_missing_expired_or_wrong_claims(monkeypatch):
    priv_pem, pub_pem = _generate_rs256_pair()
    monkeypatch.setattr(settings, "AUTH_MODE", "jwt")
    monkeypatch.setattr(settings, "INTERNAL_JWT_ALGORITHM", "RS256")
    monkeypatch.setattr(settings, "INTERNAL_JWT_PUBLIC_KEY", pub_pem)
    monkeypatch.setattr(settings, "INTERNAL_JWT_ISSUER", "urn:ieum:gateway")
    monkeypatch.setattr(settings, "INTERNAL_JWT_AUDIENCE", "D")

    # 1) 토큰 누락 -> 401
    res_missing = client.post(
        "/chat",
        headers={"X-Request-ID": "REQ-401-A"},
        json={"question": "연차 휴가 알려줘", "history": [], "attachment": ""},
    )
    assert res_missing.status_code == 401
    assert res_missing.json() == {"error": {"code": "INVALID_TOKEN"}, "request_id": "REQ-401-A"}

    # 2) 만료된 토큰 -> 401
    expired = jwt.encode(
        {
            "iss": "urn:ieum:gateway",
            "aud": "D",
            "exp": int(time.time()) - 10,
            "sub": "cognito-emp-001",
            "role": "employee",
            "department": "HR",
            "clearance": "general",
            "classification": "general",
            "route": "external",
        },
        priv_pem,
        algorithm="RS256",
    )
    res_exp = client.post(
        "/chat",
        headers={"Authorization": f"Bearer {expired}", "X-Request-ID": "REQ-401-B"},
        json={"question": "연차 휴가 알려줘", "history": [], "attachment": ""},
    )
    assert res_exp.status_code == 401
    assert res_exp.json() == {"error": {"code": "INVALID_TOKEN"}, "request_id": "REQ-401-B"}

    # 3) aud 불일치 -> 401
    wrong_aud = jwt.encode(
        {
            "iss": "urn:ieum:gateway",
            "aud": "E",
            "exp": int(time.time()) + 60,
            "sub": "cognito-emp-001",
            "role": "employee",
            "department": "HR",
            "clearance": "general",
            "classification": "general",
            "route": "external",
        },
        priv_pem,
        algorithm="RS256",
    )
    res_aud = client.post(
        "/chat",
        headers={"Authorization": f"Bearer {wrong_aud}", "X-Request-ID": "REQ-401-C"},
        json={"question": "연차 휴가 알려줘", "history": [], "attachment": ""},
    )
    assert res_aud.status_code == 401
    assert res_aud.json() == {"error": {"code": "INVALID_TOKEN"}, "request_id": "REQ-401-C"}


def test_chat_jwt_rs256_returns_200_with_valid_gateway_claims(monkeypatch):
    priv_pem, pub_pem = _generate_rs256_pair()
    monkeypatch.setattr(settings, "AUTH_MODE", "jwt")
    monkeypatch.setattr(settings, "INTERNAL_JWT_ALGORITHM", "RS256")
    monkeypatch.setattr(settings, "INTERNAL_JWT_PUBLIC_KEY", pub_pem)
    monkeypatch.setattr(settings, "INTERNAL_JWT_ISSUER", "urn:ieum:gateway")
    monkeypatch.setattr(settings, "INTERNAL_JWT_AUDIENCE", "D")

    token = jwt.encode(
        {
            "iss": "urn:ieum:gateway",
            "aud": "D",
            "exp": int(time.time()) + 60,
            "sub": "cognito-emp-001",
            "role": "employee",
            "department": "HR",
            "clearance": "general",
            "classification": "general",
            "route": "external",
        },
        priv_pem,
        algorithm="RS256",
    )
    res = client.post(
        "/chat",
        headers={"Authorization": f"Bearer {token}", "X-Request-ID": "REQ-JWT-OK"},
        json={"question": "연차 휴가는 며칠인가요?", "history": [], "attachment": ""},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["request_id"] == "REQ-JWT-OK"
    assert body["sources"][0]["doc_id"] == DOC_HR_ID


def test_ops_summary_403_and_chat_503_fail_closed_and_422_unified_error(monkeypatch):
    res_403 = client.get(
        "/ops/summary",
        headers={"X-Request-ID": "REQ-403", "x-dev-role": "employee"},
    )
    assert res_403.status_code == 403
    assert res_403.json() == {"error": {"code": "FORBIDDEN"}, "request_id": "REQ-403"}

    res_422 = client.post(
        "/chat",
        headers={"X-Request-ID": "REQ-422"},
        json={"question": "", "history": [], "attachment": ""},
    )
    assert res_422.status_code == 422
    assert res_422.json() == {"error": {"code": "INVALID_REQUEST"}, "request_id": "REQ-422"}

    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    monkeypatch.setattr(main_module, "rag_service", RagService(llm=FailingLLMProvider()))
    res_503 = client.post(
        "/chat",
        headers={
            "X-Request-ID": "REQ-503",
            "x-dev-role": "admin",
            "x-dev-dept": "Finance",
            "x-dev-clearance": "confidential",
            "x-dev-route": "internal",
        },
        json={"question": "2027년 재무 예산 상한선은?", "history": [], "attachment": ""},
    )
    assert res_503.status_code == 503
    assert res_503.json() == {"error": {"code": "SERVICE_UNAVAILABLE"}, "request_id": "REQ-503"}


def test_employee_cannot_get_ops_evidence_via_chat():
    res = client.post(
        "/chat",
        headers={
            "X-Request-ID": "REQ-EMP-OPS",
            "x-dev-user": "u-emp",
            "x-dev-role": "employee",
            "x-dev-dept": "HR",
            "x-dev-clearance": "general",
        },
        json={"question": "연차 휴가는 며칠인가요?", "history": [], "attachment": "", "include_ops": True},
    )
    assert res.status_code == 200
    assert res.json()["ops_evidence"] == []
