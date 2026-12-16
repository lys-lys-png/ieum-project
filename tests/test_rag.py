import pytest
import httpx
from fastapi import HTTPException
from rag.config import settings
from rag.schemas import ChatRequest, VerifiedUserContext
from rag.service import RagService
from rag.providers.embedding import EmbeddingProvider
from rag.providers.llm import FailingLLMProvider, VLLMOpenAICompatibleProvider, get_llm_provider

DOC_HR_ID = "11111111-1111-1111-1111-111111111111"
DOC_FIN_ID = "22222222-2222-2222-2222-222222222222"
DOC_HR_OLD_ID = "33333333-3333-3333-3333-333333333333"
DOC_HR_UNCLASSIFIED_ID = "44444444-4444-4444-4444-444444444444"


def test_hr_user_can_search_hr_doc_and_excludes_deleted_and_unclassified():
    service = RagService()
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="HR", allowed_classifications=["GENERAL"])
    req = ChatRequest(request_id="req-1", question="연차 휴가는 며칠인가요?")
    res = service.answer_question(req, user)
    assert res.status == "ok"
    assert len(res.citations) == 1
    assert res.citations[0].doc_id == DOC_HR_ID
    assert all(c.doc_id not in (DOC_HR_OLD_ID, DOC_HR_UNCLASSIFIED_ID) for c in res.citations)


def test_hr_user_blocked_from_finance_confidential_doc_even_in_confidential_route(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    service = RagService()
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="HR", allowed_classifications=["GENERAL", "CONFIDENTIAL"])
    req = ChatRequest(request_id="req-2", question="2027년 재무 예산 상한선은?")
    res = service.answer_question(req, user)
    assert res.status == "insufficient_evidence"
    assert len(res.citations) == 0


def test_unrelated_question_returns_insufficient_evidence():
    service = RagService()
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="HR", allowed_classifications=["GENERAL"])
    req = ChatRequest(request_id="req-3", question="오늘 구내식당 점심 메뉴는?")
    res = service.answer_question(req, user)
    assert res.status == "insufficient_evidence"
    assert len(res.citations) == 0


def test_general_route_includes_ops_evidence_in_prompt():
    service = RagService()
    user = VerifiedUserContext(user_id="u1", role="ADMIN", department="HR", allowed_classifications=["GENERAL"])
    req = ChatRequest(request_id="req-4", question="연차 휴가 규정과 서버 상태 알려줘", include_ops=True)
    res = service.answer_question(req, user)
    assert res.status == "ok"
    assert res.ops_evidence is not None and len(res.ops_evidence) == 4
    assert "[AWS 운영 관측 지표]" in res.answer


def test_confidential_route_fails_closed_and_blocks_ops(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    service = RagService(llm=FailingLLMProvider())
    user = VerifiedUserContext(user_id="u2", role="ADMIN", department="FINANCE", allowed_classifications=["GENERAL", "CONFIDENTIAL"])
    req = ChatRequest(request_id="req-5", question="2027년 재무 예산 상한선은?", include_ops=True)
    with pytest.raises(HTTPException) as exc:
        service.answer_question(req, user)
    assert exc.value.status_code == 503


def test_confidential_route_blocks_bedrock_llm_and_embedding(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    monkeypatch.setattr(settings, "LLM_MODE", "bedrock")
    with pytest.raises(RuntimeError, match="SECURITY VIOLATION"):
        get_llm_provider()

    monkeypatch.setattr(settings, "LLM_MODE", "mock")
    monkeypatch.setattr(settings, "EMBEDDING_MODE", "bedrock")
    with pytest.raises(RuntimeError, match="SECURITY VIOLATION"):
        EmbeddingProvider().embed_query("기밀 질문")


def test_vllm_provider_sends_api_key_and_stream_false(monkeypatch):
    captured = {}

    def fake_handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "vllm-ok"}}]},
        )

    monkeypatch.setattr(settings, "VLLM_BASE_URL", "http://llm.app.svc.cluster.local:8000/v1")
    monkeypatch.setattr(settings, "VLLM_MODEL_ID", "safedesk-local")
    monkeypatch.setattr(settings, "VLLM_API_KEY", "test-vllm-secret")

    provider = VLLMOpenAICompatibleProvider()
    provider._http_client = httpx.Client(transport=httpx.MockTransport(fake_handler))
    out = provider.generate("sys", "usr")
    assert out == "vllm-ok"
    assert captured["auth"] == "Bearer test-vllm-secret"
    import json; assert json.loads(captured["body"])["stream"] is False
