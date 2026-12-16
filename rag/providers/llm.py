from abc import ABC, abstractmethod
from typing import Optional
import boto3
import httpx
from rag.config import settings


class BaseLLMProvider(ABC):
    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        pass


class MockLLMProvider(BaseLLMProvider):
    def __init__(self, label: str = "MOCK"):
        self.label = label

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        return f"[{self.label}] IEUM AI 사내 문서 근거 기반 응답입니다.\n\n{user_prompt[:300]}..."


class VLLMOpenAICompatibleProvider(BaseLLMProvider):
    def __init__(self):
        self._http_client: Optional[httpx.Client] = None

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self._http_client is None:
            self._http_client = httpx.Client(timeout=settings.LLM_TIMEOUT_SEC)
        url = f"{settings.VLLM_BASE_URL.rstrip('/')}/chat/completions"
        headers = {}
        if settings.VLLM_API_KEY:
            headers["Authorization"] = f"Bearer {settings.VLLM_API_KEY}"
        payload = {
            "model": settings.VLLM_MODEL_ID,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "max_tokens": settings.LLM_MAX_TOKENS,
            "stream": False,
        }
        resp = self._http_client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


class BedrockLLMProvider(BaseLLMProvider):
    def __init__(self):
        self._bedrock_client = None

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self._bedrock_client is None:
            self._bedrock_client = boto3.client("bedrock-runtime", region_name=settings.AWS_ALLOWED_REGION)
        resp = self._bedrock_client.converse(
            modelId=settings.BEDROCK_MODEL_ID,
            system=[{"text": system_prompt}],
            messages=[{"role": "user", "content": [{"text": user_prompt}]}],
            inferenceConfig={"maxTokens": settings.LLM_MAX_TOKENS, "temperature": 0.1},
        )
        content_blocks = resp.get("output", {}).get("message", {}).get("content", [])
        texts = [b["text"] for b in content_blocks if "text" in b]
        if not texts:
            raise RuntimeError("Bedrock returned empty text content")
        return "\n".join(texts)


class FailingLLMProvider(BaseLLMProvider):
    """Fail-Closed 단위 테스트용 장애 시뮬레이터"""
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError("Internal H200 vLLM unavailable (503)")


def get_llm_provider() -> BaseLLMProvider:
    if settings.ROUTE_MODE == "confidential" and settings.LLM_MODE == "bedrock":
        raise RuntimeError("SECURITY VIOLATION: Bedrock LLM is forbidden in confidential route!")
    if settings.LLM_MODE == "vllm":
        return VLLMOpenAICompatibleProvider()
    if settings.LLM_MODE == "bedrock":
        return BedrockLLMProvider()
    return MockLLMProvider(label=f"MOCK_{settings.ROUTE_MODE.upper()}")
