import json
import httpx
import pytest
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
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="HR", clearance="GENERAL")
    req = ChatRequest(question="연차 휴가는 며칠인가요?", history=[], attachment="")
    res = service.answer_question(req, user, request_id="REQ-1")
    assert res.request_id == "REQ-1"
    assert len(res.sources) == 1
    assert res.sources[0].doc_id == DOC_HR_ID
    assert all(s.doc_id not in (DOC_HR_OLD_ID, DOC_HR_UNCLASSIFIED_ID) for s in res.sources)


def test_admin_also_blocked_from_other_department_and_clearance_is_independent(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    service = RagService()
    # C 보안 정책: HR ADMIN이라도 FINANCE 타 부서 문서는 차단됨
    hr_admin = VerifiedUserContext(
        user_id="u-admin", role="ADMIN", department="HR", clearance="CONFIDENTIAL", route="INTERNAL"
    )
    res_other = service.answer_question(
        ChatRequest(question="2027년 재무 예산 상한선은?"), hr_admin, request_id="REQ-2"
    )
    assert res_other.sources == []

    # FINANCE 부서 + clearance=GENERAL(관리자여도 기밀 인가 없음) -> 기밀 문서 차단
    fin_general_admin = VerifiedUserContext(
        user_id="u-fin-gen", role="ADMIN", department="FINANCE", clearance="GENERAL", route="INTERNAL"
    )
    res_no_clear = service.answer_question(
        ChatRequest(question="2027년 재무 예산 상한선은?"), fin_general_admin, request_id="REQ-2B"
    )
    assert res_no_clear.sources == []


def test_unrelated_question_returns_empty_sources():
    service = RagService()
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="HR", clearance="GENERAL")
    res = service.answer_question(
        ChatRequest(question="오늘 구내식당 점심 메뉴는?"), user, request_id="REQ-3"
    )
    assert res.sources == []
    assert res.ops_evidence == []


def test_general_route_includes_ops_evidence_for_admin_only():
    service = RagService()
    admin = VerifiedUserContext(user_id="u1", role="ADMIN", department="HR", clearance="GENERAL")
    res = service.answer_question(
        ChatRequest(question="연차 휴가 규정과 서버 상태 알려줘", include_ops=True), admin, request_id="REQ-4"
    )
    assert len(res.ops_evidence) == 4
    assert "[AWS 운영 관측 지표]" in res.answer


def test_security_guards_block_unclassified_and_route_or_clearance_mismatch(monkeypatch):
    service = RagService()
    # 외부 경로에 internal/confidential 유입 차단
    user_ext = VerifiedUserContext(
        user_id="u1", role="EMPLOYEE", department="HR", clearance="CONFIDENTIAL",
        classification="CONFIDENTIAL", route="INTERNAL",
    )
    with pytest.raises(HTTPException) as exc:
        service.answer_question(ChatRequest(question="연차 휴가"), user_ext, request_id="REQ-4B")
    assert exc.value.status_code == 403

    # 내부 경로라도 UNCLASSIFIED 또는 clearance 부족한 CONFIDENTIAL 요청 차단
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    user_unclass = VerifiedUserContext(
        user_id="u2", role="ADMIN", department="FINANCE", clearance="CONFIDENTIAL",
        classification="UNCLASSIFIED", route="INTERNAL",
    )
    with pytest.raises(HTTPException) as exc2:
        service.answer_question(ChatRequest(question="미분류 질문"), user_unclass, request_id="REQ-4C")
    assert exc2.value.status_code == 403

    user_low_clear = VerifiedUserContext(
        user_id="u3", role="ADMIN", department="FINANCE", clearance="GENERAL",
        classification="CONFIDENTIAL", route="INTERNAL",
    )
    with pytest.raises(HTTPException) as exc3:
        service.answer_question(ChatRequest(question="기밀 질문"), user_low_clear, request_id="REQ-4D")
    assert exc3.value.status_code == 403


def test_confidential_route_fails_closed_and_blocks_ops(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    service = RagService(llm=FailingLLMProvider())
    user = VerifiedUserContext(
        user_id="u2", role="ADMIN", department="FINANCE", clearance="CONFIDENTIAL", route="INTERNAL"
    )
    with pytest.raises(HTTPException) as exc:
        service.answer_question(
            ChatRequest(question="2027년 재무 예산 상한선은?", include_ops=True), user, request_id="REQ-5"
        )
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
        return httpx.Response(200, json={"choices": [{"message": {"content": "vllm-ok"}}]})

    monkeypatch.setattr(settings, "VLLM_BASE_URL", "http://llm.app.svc.cluster.local:8000/v1")
    monkeypatch.setattr(settings, "VLLM_MODEL_ID", "safedesk-local")
    monkeypatch.setattr(settings, "VLLM_API_KEY", "test-vllm-secret")

    provider = VLLMOpenAICompatibleProvider()
    provider._http_client = httpx.Client(transport=httpx.MockTransport(fake_handler))
    out = provider.generate("sys", "usr")
    assert out == "vllm-ok"
    assert captured["auth"] == "Bearer test-vllm-secret"
    assert json.loads(captured["body"])["stream"] is False
