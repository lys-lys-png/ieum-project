import json
import math
import httpx
import pytest
from rag.config import settings
from rag.providers.embedding import EmbeddingProvider, MAX_EMBEDDING_INPUT_CHARS


def test_e5_query_prefix_l2_normalization_and_truncation(monkeypatch):
    captured = {}

    def fake_handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.read().decode("utf-8"))
        return httpx.Response(200, json={"data": [{"embedding": [3.0, 4.0, 0.0, 0.0]}]})

    monkeypatch.setattr(settings, "EMBEDDING_MODE", "openai_compatible")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL_ID", "intfloat/multilingual-e5-small")
    monkeypatch.setattr(settings, "EMBEDDING_DIM", 4)
    monkeypatch.setattr(settings, "EMBEDDING_QUERY_PREFIX", "auto")

    provider = EmbeddingProvider()
    provider._http_client = httpx.Client(transport=httpx.MockTransport(fake_handler))

    vec = provider.embed_query("연차 휴가는 어디에서 신청하나요?")
    assert captured["body"]["model"] == "intfloat/multilingual-e5-small"
    assert captured["body"]["input"] == "query: 연차 휴가는 어디에서 신청하나요?"
    assert abs(math.sqrt(sum(x * x for x in vec)) - 1.0) < 1e-6

    provider.embed_query("가" * 5000)
    assert len(captured["body"]["input"]) == MAX_EMBEDDING_INPUT_CHARS


def test_non_e5_and_invalid_vector_guard(monkeypatch):
    captured = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.read().decode("utf-8"))
        return httpx.Response(200, json={"data": [{"embedding": [0.5, 0.5, 0.5, 0.5]}]})

    monkeypatch.setattr(settings, "EMBEDDING_MODE", "openai_compatible")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL_ID", "BAAI/bge-m3")
    monkeypatch.setattr(settings, "EMBEDDING_DIM", 4)
    monkeypatch.setattr(settings, "EMBEDDING_QUERY_PREFIX", "auto")

    provider = EmbeddingProvider()
    provider._http_client = httpx.Client(transport=httpx.MockTransport(ok_handler))
    provider.embed_query("사내 규정 알려줘")
    assert captured["body"]["input"] == "사내 규정 알려줘"

    def zero_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"embedding": [0.0, 0.0, 0.0, 0.0]}]})

    provider._http_client = httpx.Client(transport=httpx.MockTransport(zero_handler))
    with pytest.raises(ValueError, match="INVALID_VECTOR"):
        provider.embed_query("영벡터 차단 테스트")
