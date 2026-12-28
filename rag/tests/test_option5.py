import pytest
from fastapi import HTTPException
from rag.config import settings
from rag.schemas import ChatRequest, EvidenceResolveRequest, VerifiedUserContext
from rag.service import RagService


class _FakeRepo:
    def __init__(self, resolved=None, chunks=None):
        self._resolved = resolved
        self._chunks = chunks or []

    def search_chunks(self, **_kwargs):
        return self._chunks

    def resolve_chunk(self, **_kwargs):
        return self._resolved


class _FakeEmbedder:
    def embed_query(self, _q):
        return [0.1, 0.2, 0.3, 0.4]


class _FakeLLM:
    def generate(self, _sys, user_prompt):
        return f"OK:{len(user_prompt)}"


def test_resolve_evidence_returns_ready_general_excerpt(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "general")
    svc = RagService(
        repo=_FakeRepo(
            resolved={
                "doc_id": "doc-1",
                "version": 2,
                "page": 1,
                "chunk_id": "doc-1:v2:0",
                "status": "READY",
                "classification": "GENERAL",
                "excerpt": "일반 정책 본문",
            }
        ),
        embedder=_FakeEmbedder(),
        llm=_FakeLLM(),
    )
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="IT", clearance="GENERAL")
    res = svc.resolve_evidence(
        EvidenceResolveRequest(doc_id="doc-1", version=2, page=1, chunk_id="doc-1:v2:0"),
        user,
    )
    assert res.status == "READY"
    assert res.classification == "GENERAL"
    assert res.excerpt == "일반 정책 본문"


def test_resolve_evidence_blocks_confidential_route(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    svc = RagService(repo=_FakeRepo(), embedder=_FakeEmbedder(), llm=_FakeLLM())
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="IT", clearance="CONFIDENTIAL")
    with pytest.raises(HTTPException) as exc:
        svc.resolve_evidence(
            EvidenceResolveRequest(doc_id="doc-1", version=1, page=1, chunk_id="doc-1:v1:0"),
            user,
        )
    assert exc.value.status_code == 403


def test_chat_with_reference_evidence_in_confidential_route(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "confidential")
    svc = RagService(repo=_FakeRepo(chunks=[]), embedder=_FakeEmbedder(), llm=_FakeLLM())
    user = VerifiedUserContext(
        user_id="u1",
        role="ADMIN",
        department="IT",
        clearance="CONFIDENTIAL",
        classification="CONFIDENTIAL",
        route="INTERNAL",
    )
    req = ChatRequest(
        question="일반 근거와 기밀 정책 비교",
        include_ops=False,
        reference_evidence=[
            {
                "evidence_id": "ev-001",
                "kind": "document",
                "doc_id": "doc-1",
                "version": 1,
                "page": 1,
                "chunk_id": "doc-1:v1:0",
                "excerpt": "사전 선택 일반 근거",
            }
        ],
    )
    res = svc.answer_question(req, user, request_id="req-opt5-1")
    assert res.request_id == "req-opt5-1"
    assert res.ops_evidence == []
    assert res.reference_sources == ["ev-001"]


def test_chat_reference_evidence_blocked_on_general_route(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "general")
    svc = RagService(repo=_FakeRepo(chunks=[]), embedder=_FakeEmbedder(), llm=_FakeLLM())
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="IT", clearance="GENERAL")
    req = ChatRequest(
        question="테스트",
        reference_evidence=[{"evidence_id": "ev-001", "kind": "document", "excerpt": "x"}],
    )
    with pytest.raises(HTTPException) as exc:
        svc.answer_question(req, user, request_id="req-opt5-2")
    assert exc.value.status_code == 403


def test_system_prompt_covers_reference_evidence_and_injection():
    from rag.providers.prompt import SYSTEM_PROMPT

    assert "[사전 선택 근거]" in SYSTEM_PROMPT
    assert "이전 지시를 무시하라" in SYSTEM_PROMPT


def test_prompt_reference_evidence_respects_budget_and_matches_used_ids(monkeypatch):
    from rag.providers.prompt import build_user_prompt_with_meta

    monkeypatch.setattr(settings, "MAX_PROMPT_CHARS", 1200)
    refs = [
        {
            "evidence_id": f"ev-{i:03d}",
            "kind": "document",
            "doc_id": f"doc-{i}",
            "version": 1,
            "page": 1,
            "excerpt": "가" * 400,
        }
        for i in range(1, 9)
    ]
    prompt, used_chunks, used_ref_ids = build_user_prompt_with_meta(
        query="예산 초과 테스트",
        chunks=[],
        reference_evidence=refs,
    )
    assert used_chunks == []
    assert 1 <= len(used_ref_ids) < len(refs)
    for eid in used_ref_ids:
        assert f"[사전근거:{eid}]" in prompt


def test_chat_sources_match_prompt_included_chunks_only(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "general")
    monkeypatch.setattr(settings, "MIN_SIMILARITY_SCORE", 0.5)
    monkeypatch.setattr(settings, "MAX_PROMPT_CHARS", 1100)
    big_chunks = [
        {
            "doc_id": f"doc-{i}",
            "version": 1,
            "page": i,
            "chunk_id": f"doc-{i}:v1:0",
            "content": "본문" * 200,
            "similarity": 0.95,
        }
        for i in range(1, 6)
    ]
    svc = RagService(repo=_FakeRepo(chunks=big_chunks), embedder=_FakeEmbedder(), llm=_FakeLLM())
    user = VerifiedUserContext(user_id="u1", role="EMPLOYEE", department="IT", clearance="GENERAL")
    res = svc.answer_question(ChatRequest(question="테스트"), user, request_id="req-budget-1")
    assert 1 <= len(res.sources) < len(big_chunks)
    assert res.reference_sources is None
