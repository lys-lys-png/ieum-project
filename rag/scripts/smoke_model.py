import math
import os
import sys
import time
import httpx


def run_smoke(
    base_url: str,
    model_id: str,
    api_key: str = "",
    embed_url: str = "",
    embed_model_id: str = "",
    expected_dim: int = 0,
    client: httpx.Client | None = None,
) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    own_client = client is None
    http = client or httpx.Client(timeout=20.0)
    result: dict = {"llm_ok": False, "embedding_ok": None}

    try:
        print(f"[1/2] Testing vLLM/Mock endpoint: {base_url} (model={model_id})")
        models_resp = http.get(f"{base_url}/models", headers=headers)
        models_resp.raise_for_status()
        model_ids = [m["id"] for m in models_resp.json().get("data", [])]
        if model_id not in model_ids:
            raise AssertionError(f"Model {model_id} not found! Available: {model_ids}")

        t0 = time.perf_counter()
        res = http.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json={
                "model": model_id,
                "messages": [{"role": "user", "content": "합성 테스트: IEUM AI 보안 수칙을 한 줄로 답해줘."}],
                "max_tokens": 128,
                "temperature": 0.1,
                "stream": False,
            },
        )
        res.raise_for_status()
        elapsed = time.perf_counter() - t0
        body = res.json()
        answer = body["choices"][0]["message"]["content"]
        print(f"[OK] LLM latency={elapsed:.2f}s | usage={body.get('usage')}")
        print(f"[ANSWER] {answer}")
        result["llm_ok"] = True
        result["llm_latency_sec"] = round(elapsed, 3)

        if embed_url and embed_model_id:
            print(f"\n[2/2] Testing Embedding endpoint: {embed_url} (model={embed_model_id})")
            t1 = time.perf_counter()
            eres = http.post(
                f"{embed_url}/embeddings",
                json={"model": embed_model_id, "input": "query: 연차 휴가 규정"},
            )
            eres.raise_for_status()
            vec = eres.json()["data"][0]["embedding"]
            if expected_dim and len(vec) != expected_dim:
                raise AssertionError(f"Embedding dim mismatch: expected {expected_dim}, got {len(vec)}")
            norm = math.sqrt(sum(float(v) * float(v) for v in vec))
            print(f"[OK] Embedding latency={time.perf_counter() - t1:.2f}s | dim={len(vec)} | l2_norm={norm:.3f}")
            result["embedding_ok"] = True
            result["embedding_dim"] = len(vec)
        else:
            print("\n[SKIP] EMBEDDING_BASE_URL 또는 EMBEDDING_MODEL_ID 미지정으로 Embedding 검증 생략")

        return result
    finally:
        if own_client:
            http.close()


def main() -> int:
    base_url = os.getenv("VLLM_BASE_URL", "http://llm.app.svc.cluster.local:8000/v1").rstrip("/")
    model_id = os.getenv("VLLM_MODEL_ID", "safedesk-local")
    api_key = os.getenv("VLLM_API_KEY", "")
    embed_url = os.getenv("EMBEDDING_BASE_URL", "").rstrip("/")
    embed_model_id = os.getenv("EMBEDDING_MODEL_ID", "")
    expected_dim = int(os.getenv("EMBEDDING_DIM", "0"))

    run_smoke(
        base_url=base_url,
        model_id=model_id,
        api_key=api_key,
        embed_url=embed_url,
        embed_model_id=embed_model_id,
        expected_dim=expected_dim,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
