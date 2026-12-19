import json
import math
from typing import List, Optional
import boto3
import httpx
from rag.config import settings

MAX_EMBEDDING_INPUT_CHARS = 4096


class EmbeddingProvider:
    def __init__(self):
        self._bedrock_client = None
        self._http_client: Optional[httpx.Client] = None

    def format_query_text(self, text: str) -> str:
        prefix = settings.resolved_query_prefix()
        cleaned = text.strip()
        if prefix and not cleaned.startswith(prefix):
            cleaned = f"{prefix}{cleaned}"
        return cleaned[:MAX_EMBEDDING_INPUT_CHARS]

    @staticmethod
    def _validate_and_normalize(vec: List[float], enforce_l2: bool = False) -> List[float]:
        if len(vec) != settings.EMBEDDING_DIM:
            raise ValueError(f"Embedding dim mismatch: expected {settings.EMBEDDING_DIM}, got {len(vec)}")
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vec):
            raise ValueError("INVALID_VECTOR: non-finite values detected")
        if enforce_l2:
            norm = math.sqrt(sum(float(v) * float(v) for v in vec))
            if norm <= 1e-12:
                raise ValueError("INVALID_VECTOR: zero norm vector")
            if abs(norm - 1.0) > 1e-5:
                return [float(v) / norm for v in vec]
        return [float(v) for v in vec]

    def embed_query(self, text: str) -> List[float]:
        if settings.ROUTE_MODE == "confidential" and settings.EMBEDDING_MODE == "bedrock":
            raise RuntimeError("SECURITY VIOLATION: Bedrock Embedding is forbidden in confidential route!")

        if settings.EMBEDDING_MODE == "mock":
            vec = self._mock_embed(text)
            return self._validate_and_normalize(vec, enforce_l2=False)
        elif settings.EMBEDDING_MODE == "bedrock":
            vec = self._bedrock_embed(text)
            return self._validate_and_normalize(vec, enforce_l2=True)
        elif settings.EMBEDDING_MODE == "openai_compatible":
            vec = self._openai_compatible_embed(text)
            return self._validate_and_normalize(vec, enforce_l2=True)
        else:
            raise ValueError(f"Unsupported EMBEDDING_MODE: {settings.EMBEDDING_MODE}")

    def _mock_embed(self, text: str) -> List[float]:
        if any(k in text for k in ["연차", "휴가", "포털"]):
            return [0.92, 0.08, 0.0, 0.0]
        if any(k in text for k in ["예산", "재무", "기밀"]):
            return [0.08, 0.92, 0.0, 0.0]
        return [0.0, 0.0, 0.5, 0.5]

    def _bedrock_embed(self, text: str) -> List[float]:
        if self._bedrock_client is None:
            self._bedrock_client = boto3.client("bedrock-runtime", region_name=settings.AWS_ALLOWED_REGION)
        body = json.dumps({
            "inputText": text[:MAX_EMBEDDING_INPUT_CHARS],
            "dimensions": settings.EMBEDDING_DIM,
            "normalize": True,
        })
        resp = self._bedrock_client.invoke_model(modelId=settings.EMBEDDING_MODEL_ID, body=body)
        return json.loads(resp["body"].read())["embedding"]

    def _openai_compatible_embed(self, text: str) -> List[float]:
        if self._http_client is None:
            self._http_client = httpx.Client(timeout=settings.LLM_TIMEOUT_SEC)
        url = f"{settings.EMBEDDING_BASE_URL.rstrip('/')}/embeddings"
        payload = {
            "model": settings.EMBEDDING_MODEL_ID,
            "input": self.format_query_text(text),
        }
        resp = self._http_client.post(url, json=payload)
        resp.raise_for_status()
        return resp.json()["data"][0]["embedding"]
