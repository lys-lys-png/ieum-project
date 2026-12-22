import json
import httpx
import pytest
from rag.scripts.smoke_model import run_smoke


def test_smoke_model_passes_with_vllm_api_key_and_embedding():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            seen["models_auth"] = request.headers.get("Authorization")
            return httpx.Response(200, json={"data": [{"id": "safedesk-local"}]})
        if request.url.path.endswith("/chat/completions"):
            seen["chat_auth"] = request.headers.get("Authorization")
            body = json.loads(request.read().decode("utf-8"))
            seen["stream"] = body.get("stream")
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "사내 기밀 문서는 외부로 전송하지 않습니다."}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 15},
                },
            )
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": [0.6, 0.8, 0.0, 0.0]}]})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = run_smoke(
        base_url="http://llm.app.svc.cluster.local:8000/v1",
        model_id="safedesk-local",
        api_key="h200-secret",
        embed_url="http://embedding.app.svc.cluster.local:8000/v1",
        embed_model_id="intfloat/multilingual-e5-small",
        expected_dim=4,
        client=client,
    )
    assert res["llm_ok"] is True
    assert res["embedding_ok"] is True
    assert res["embedding_dim"] == 4
    assert seen["models_auth"] == "Bearer h200-secret"
    assert seen["chat_auth"] == "Bearer h200-secret"
    assert seen["stream"] is False


def test_smoke_model_fails_fast_on_embedding_dim_mismatch():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "safedesk-local"}]})
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": [0.5, 0.5]}]})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(AssertionError, match="Embedding dim mismatch"):
        run_smoke(
            base_url="http://llm.app.svc.cluster.local:8000/v1",
            model_id="safedesk-local",
            embed_url="http://embedding.app.svc.cluster.local:8000/v1",
            embed_model_id="intfloat/multilingual-e5-small",
            expected_dim=384,
            client=client,
        )
