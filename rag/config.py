import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "IEUM AI")
    ROUTE_MODE: str = os.getenv("ROUTE_MODE", "general").lower()
    AUTH_MODE: str = os.getenv("AUTH_MODE", "dev_bypass").lower()
    INTERNAL_JWT_ALGORITHM: str = os.getenv("INTERNAL_JWT_ALGORITHM", "RS256").upper()
    INTERNAL_JWT_JWKS_URL: str = os.getenv("INTERNAL_JWT_JWKS_URL", "")
    INTERNAL_JWT_PUBLIC_KEY: str = os.getenv("INTERNAL_JWT_PUBLIC_KEY", "")
    INTERNAL_JWT_SECRET: str = os.getenv("INTERNAL_JWT_SECRET", "ieum-dev-secret-change-in-prod")
    INTERNAL_JWT_ISSUER: str = os.getenv("INTERNAL_JWT_ISSUER", "urn:ieum:gateway")
    INTERNAL_JWT_AUDIENCE: str = os.getenv("INTERNAL_JWT_AUDIENCE", "D")
    INTERNAL_JWT_JWKS_TIMEOUT_SEC: float = float(os.getenv("INTERNAL_JWT_JWKS_TIMEOUT_SEC", "5.0"))
    STARTUP_VERIFY_EMBEDDING: bool = os.getenv("STARTUP_VERIFY_EMBEDDING", "true").lower() == "true"

    DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql://rag_user:rag_password@localhost:5432/ieum_db")
    DB_POOL_MIN: int = int(os.getenv("DB_POOL_MIN", "1"))
    DB_POOL_MAX: int = int(os.getenv("DB_POOL_MAX", "10"))

    EMBEDDING_MODE: str = os.getenv("EMBEDDING_MODE", "mock").lower()
    EMBEDDING_MODEL_ID: str = os.getenv("EMBEDDING_MODEL_ID", "mock-embed-v1")
    EMBEDDING_MODEL_REVISION: str = os.getenv(
        "EMBEDDING_MODEL_REVISION", "614241f622f53c4eeff9890bdc4f31cfecc418b3"
    )
    EMBEDDING_DIM: int = int(os.getenv("EMBEDDING_DIM", "4"))
    EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "http://embedding.app.svc.cluster.local:8000/v1")
    EMBEDDING_QUERY_PREFIX: str = os.getenv("EMBEDDING_QUERY_PREFIX", "auto")
    EMBEDDING_DISTANCE_METRIC: str = os.getenv("EMBEDDING_DISTANCE_METRIC", "cosine").lower()

    LLM_MODE: str = os.getenv("LLM_MODE", "mock").lower()
    BEDROCK_MODEL_ID: str = os.getenv("BEDROCK_MODEL_ID", "global.anthropic.claude-haiku-5-5")
    VLLM_BASE_URL: str = os.getenv("VLLM_BASE_URL", "http://llm.app.svc.cluster.local:8000/v1")
    VLLM_MODEL_ID: str = os.getenv("VLLM_MODEL_ID", "safedesk-local")
    VLLM_API_KEY: str = os.getenv("VLLM_API_KEY", "")
    LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "512"))
    LLM_TIMEOUT_SEC: float = float(os.getenv("LLM_TIMEOUT_SEC", "15.0"))
    MAX_PROMPT_CHARS: int = int(os.getenv("MAX_PROMPT_CHARS", "3200"))
    MAX_REFERENCE_EVIDENCE_BYTES: int = int(os.getenv("MAX_REFERENCE_EVIDENCE_BYTES", "8192"))

    AWS_TOOLS_MODE: str = os.getenv("AWS_TOOLS_MODE", "mock").lower()
    AWS_ALLOWED_REGION: str = os.getenv("AWS_ALLOWED_REGION", "ap-northeast-2")
    MIN_SIMILARITY_SCORE: float = float(os.getenv("MIN_SIMILARITY_SCORE", "0.86"))
    TOP_K: int = int(os.getenv("TOP_K", "5"))

    def resolved_query_prefix(self) -> str:
        raw = self.EMBEDDING_QUERY_PREFIX
        if raw.lower() == "auto":
            return "query: " if "e5" in self.EMBEDDING_MODEL_ID.lower() else ""
        if raw.lower() == "none":
            return ""
        return raw

    def validate_security(self) -> None:
        if self.ROUTE_MODE not in ("general", "confidential"):
            raise RuntimeError(f"Invalid ROUTE_MODE: {self.ROUTE_MODE}")
        if self.EMBEDDING_DISTANCE_METRIC != "cosine":
            raise RuntimeError(f"Unsupported EMBEDDING_DISTANCE_METRIC: {self.EMBEDDING_DISTANCE_METRIC}")
        if self.ROUTE_MODE == "confidential":
            if self.LLM_MODE == "bedrock":
                raise RuntimeError("SECURITY VIOLATION: Bedrock LLM is forbidden in confidential route!")
            if self.EMBEDDING_MODE == "bedrock":
                raise RuntimeError("SECURITY VIOLATION: Bedrock Embedding is forbidden in confidential route!")
            if self.AWS_TOOLS_MODE == "live":
                raise RuntimeError("SECURITY VIOLATION: Live AWS tools are forbidden in confidential route!")
        if self.AUTH_MODE == "jwt":
            if self.INTERNAL_JWT_ALGORITHM == "RS256":
                if not self.INTERNAL_JWT_JWKS_URL and not self.INTERNAL_JWT_PUBLIC_KEY:
                    raise RuntimeError(
                        "SECURITY VIOLATION: RS256 JWT mode requires INTERNAL_JWT_JWKS_URL or INTERNAL_JWT_PUBLIC_KEY!"
                    )
            elif self.INTERNAL_JWT_ALGORITHM == "HS256":
                if not self.INTERNAL_JWT_SECRET or self.INTERNAL_JWT_SECRET.startswith("ieum-dev-secret"):
                    raise RuntimeError("SECURITY VIOLATION: HS256 JWT mode cannot use default dev secret!")
            else:
                raise RuntimeError(f"Unsupported INTERNAL_JWT_ALGORITHM: {self.INTERNAL_JWT_ALGORITHM}")


settings = Settings()
