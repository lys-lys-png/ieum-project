import time
import jwt
from fastapi.testclient import TestClient
import rag.main as main_module
from rag.config import settings
from rag.service import RagService
from rag.providers.llm import FailingLLMProvider

client = TestClient(main_module.app)
DOC_HR_ID = "11111111-1111-1111-1111-111111111111"


def test_healthz_propagates_request_id_header():
    res = client.get("/healthz", headers={"X-Request-ID": "trace-health-001"})
    assert res.status_code == 200
    assert res.headers["x-request-id"] == "trace-health-001"
    assert res.json()["service"] == "ieum-rag"


def test_chat_endpoint_returns_200_and_citations():
    res = client.post(
        "/chat",
        headers={
            "X-Request-ID": "trace-chat-200",
            "x-dev-user": "u-hr",
            "x-dev-role": "EMPLOYEE",
            "x-dev-dept": "HR",
            "x-dev-classifications": "GENERAL",
        },
        json={"request_id": "trace-chat-200", "question": "연차 휴가는 며칠인가요?", "include_ops": False},
    )
    assert res.status_code == 200
    assert res.headers["x-request-id"] == "trace-chat-200"
    body = res.json()
    assert body["status"] == "ok"
    assert body["citations"][0]["doc_id"] == DOC_HR_ID


def test_chat_jwt_mode_returns_401_on_missing_token(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "jwt")
    monkeypatch.setattr(settings, "INTERNAL_JWT_SECRET", "prod-test-secret-32chars-minimum!")
    res = client.post(
        "/chat",
        headers={"X-Request-ID": "trace-401"},
        json={"request_id": "trace-401", "question": "연차 휴가 알려줘"},
    )
    assert res.status_code == 401
    body = res.json()
    assert body["error_code"] == "HTTP_401"
    assert body["request_id"] == "trace-401"


def test_chat_jwt_mode_returns_200_with_valid_token(monkeypatch):
    secret = "prod-test-secret-32chars-minimum!"
    monkeypatch.setattr(settings, "AUTH_MODE", "jwt")
    monkeypatch.setattr(settings, "INTERNAL_JWT_SECRET", secret)
    monkeypatch.setattr(settings, "INTERNAL_JWT_ISSUER", "ieum-gateway")
    token = jwt.encode(
        {
            "iss": "ieum-gateway",
            "sub": "emp-001",
            "role": "EMPLOYEE",
            "department": "HR",
            "classification": "GENERAL",
            "aud": settings.INTERNAL_JWT_AUDIENCE,
            "exp": int(time.time()) + 300,
        },
        secret,
        algorithm="HS256",
    )
    res = client.post(
        "/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"request_id": "trace-jwt-ok", "question": "연차 휴가는 며칠인가요?"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_ops_summary_returns_403_for_employee_and_chat_returns_503_fail_closed(monkeypatch):
    res_403 = client.get(
        "/ops/summary",
        headers={"X-Request-ID": "trace-403", "x-dev-role": "EMPLOYEE"},
    )
    assert res_403.status_code == 403
    assert res_403.json()["error_code"] == "HTTP_403"

    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    monkeypatch.setattr(main_module, "rag_service", RagService(llm=FailingLLMProvider()))
    res_503 = client.post(
        "/chat",
        headers={
            "X-Request-ID": "trace-503",
            "x-dev-role": "ADMIN",
            "x-dev-dept": "FINANCE",
            "x-dev-classifications": "GENERAL,CONFIDENTIAL",
        },
        json={"request_id": "trace-503", "question": "2027년 재무 예산 상한선은?"},
    )
    assert res_503.status_code == 503
    assert res_503.json()["error_code"] == "HTTP_503"
    assert "Fail-Closed" in res_503.json()["message"]


def test_employee_cannot_get_ops_evidence_via_chat():
    res = client.post(
        "/chat",
        headers={
            "X-Request-ID": "trace-emp-ops",
            "x-dev-user": "u-emp",
            "x-dev-role": "EMPLOYEE",
            "x-dev-dept": "HR",
            "x-dev-classifications": "GENERAL",
        },
        json={"request_id": "trace-emp-ops", "question": "연차 휴가는 며칠인가요?", "include_ops": True},
    )
    assert res.status_code == 200
    assert res.json()["ops_evidence"] is None


def test_validation_error_returns_unified_error_json():
    res = client.post(
        "/chat",
        headers={"X-Request-ID": "trace-422"},
        json={"request_id": "trace-422", "question": ""},
    )
    assert res.status_code == 422
    body = res.json()
    assert body["error_code"] == "HTTP_422"
    assert body["request_id"] == "trace-422"
