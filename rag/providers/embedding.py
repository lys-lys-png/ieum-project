import json
from typing import List, Optional
import boto3
import httpx
from rag.config import settings


class EmbeddingProvider:
    def __init__(self):
        self._bedrock_client = None
        self._http_client: Optional[httpx.Client] = None

    def embed_query(self, text: str) -> List[float]:
        if settings.ROUTE_MODE == "confidential" and settings.EMBEDDING_MODE == "bedrock":
            raise RuntimeError("SECURITY VIOLATION: Bedrock Embedding is forbidden in confidential route!")

        if settings.EMBEDDING_MODE == "mock":
            vec = self._mock_embed(text)
        elif settings.EMBEDDING_MODE == "bedrock":
            vec = self._bedrock_embed(text)
        elif settings.EMBEDDING_MODE == "openai_compatible":
            vec = self._openai_compatible_embed(text)
        else:
            raise ValueError(f"Unsupported EMBEDDING_MODE: {settings.EMBEDDING_MODE}")

        if len(vec) != settings.EMBEDDING_DIM:
            raise ValueError(f"Embedding dim mismatch: expected {settings.EMBEDDING_DIM}, got {len(vec)}")
        return vec

    def _mock_embed(self, text: str) -> List[float]:
        if any(k in text for k in ["연차", "휴가", "포털"]):
            return [0.92, 0.08, 0.0, 0.0]
        if any(k in text for k in ["예산", "재무", "기밀"]):
            return [0.08, 0.92, 0.0, 0.0]
        return [0.0, 0.0, 0.5, 0.5]

    def _bedrock_embed(self, text: str) -> List[float]:
        if self._bedrock_client is None:
            self._bedrock_client = boto3.client("bedrock-runtime", region_name=settings.AWS_ALLOWED_REGION)
        body = json.dumps({"inputText": text, "dimensions": settings.EMBEDDING_DIM, "normalize": True})
        resp = self._bedrock_client.invoke_model(modelId=settings.EMBEDDING_MODEL_ID, body=body)
        return json.loads(resp["body"].read())["embedding"]

    def _openai_compatible_embed(self, text: str) -> List[float]:
        if self._http_client is None:
            self._http_client = httpx.Client(timeout=settings.LLM_TIMEOUT_SEC)
        url = f"{settings.EMBEDDING_BASE_URL.rstrip('/')}/embeddings"
        prefix = "query: " if "e5" in settings.EMBEDDING_MODEL_ID.lower() else ""
        payload = {"model": settings.EMBEDDING_MODEL_ID, "input": f"{prefix}{text}"}
        resp = self._http_client.post(url, json=payload)
        resp.raise_for_status()
        return resp.json()["data"][0]["embedding"]
