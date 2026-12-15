import pytest
from fastapi import HTTPException
from rag.config import settings
from rag.schemas import ChatRequest, VerifiedUserContext
from rag.service import RagService
from rag.providers.embedding import EmbeddingProvider
from rag.providers.llm import FailingLLMProvider, get_llm_provider


def test_hr_user_can_search_hr_doc_and_excludes_deleted():
    service = RagService()
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="HR", allowed_classifications=["GENERAL"])
    req = ChatRequest(request_id="req-1", question="연차 휴가는 며칠인가요?")
    res = service.answer_question(req, user)
    assert res.status == "ok"
    assert len(res.citations) == 1
    assert res.citations[0].doc_id == "doc-hr-001"
    assert all(c.doc_id != "doc-hr-old" for c in res.citations)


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
