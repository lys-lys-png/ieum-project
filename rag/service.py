import json
import logging
import time
from fastapi import HTTPException
from rag.config import settings
from rag.schemas import ChatRequest, ChatResponse, Citation, VerifiedUserContext
from rag.retrieval.repository import VectorRepository
from rag.providers.embedding import EmbeddingProvider
from rag.providers.llm import get_llm_provider, BaseLLMProvider
from rag.providers.prompt import SYSTEM_PROMPT, build_user_prompt
from rag.aws_tools.dispatcher import AwsOpsDispatcher
from rag.metrics import RAG_REQUESTS, RAG_LATENCY, RAG_RETRIEVED_CHUNKS

logger = logging.getLogger("ieum.rag")


class RagService:
    def __init__(
        self,
        repo: VectorRepository = None,
        embedder: EmbeddingProvider = None,
        llm: BaseLLMProvider = None,
        aws_ops: AwsOpsDispatcher = None,
    ):
        self.repo = repo or VectorRepository()
        self.embedder = embedder or EmbeddingProvider()
        self.llm = llm or get_llm_provider()
        self.aws_ops = aws_ops or AwsOpsDispatcher()

    def _log_event(self, request_id: str, status: str, retrieved: int, elapsed_sec: float) -> None:
        # 보안 원칙: 원문 질문·문서 내용은 절대 로그에 남기지 않음
        logger.info(json.dumps({
            "request_id": request_id,
            "route_mode": settings.ROUTE_MODE,
            "status": status,
            "retrieved_chunks": retrieved,
            "latency_ms": round(elapsed_sec * 1000, 1),
        }))

    def answer_question(self, req: ChatRequest, user: VerifiedUserContext) -> ChatResponse:
        t0 = time.perf_counter()

        # 일반 경로는 항상 GENERAL만 허용 (CONFIDENTIAL 및 UNCLASSIFIED 외부 유출 차단)
        allowed_classes = ["GENERAL"] if settings.ROUTE_MODE == "general" else list(user.allowed_classifications)
        try:
            query_vec = self.embedder.embed_query(req.question)
        except Exception as e:
            elapsed = time.perf_counter() - t0
            RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
            RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="error").inc()
            self._log_event(req.request_id, "error", 0, elapsed)
            raise HTTPException(
                status_code=503,
                detail=f"Embedding failed on {settings.ROUTE_MODE} (Fail-Closed). Error: {e}",
            )

        top_k = req.top_k or settings.TOP_K
        rows = self.repo.search_chunks(
            query_embedding=query_vec,
            department=user.department,
            is_admin=(user.role == "ADMIN"),
            allowed_classifications=allowed_classes,
            embedding_model_id=settings.EMBEDDING_MODEL_ID,
            embedding_dim=settings.EMBEDDING_DIM,
            top_k=top_k,
        )

        valid_rows = [r for r in rows if float(r["similarity"]) >= settings.MIN_SIMILARITY_SCORE]
        RAG_RETRIEVED_CHUNKS.labels(route_mode=settings.ROUTE_MODE).observe(len(valid_rows))

        ops_evidence = None
        if req.include_ops and settings.ROUTE_MODE == "general" and user.role == "ADMIN":
            ops_evidence = self.aws_ops.get_summary()

        # 근거 부족 시 LLM 호출 없이 즉시 반환 (환각 차단 & 비용 절감)
        if not valid_rows:
            elapsed = time.perf_counter() - t0
            RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
            RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="insufficient_evidence").inc()
            self._log_event(req.request_id, "insufficient_evidence", 0, elapsed)
            return ChatResponse(
                request_id=req.request_id,
                route_mode=settings.ROUTE_MODE,
                status="insufficient_evidence",
                answer="권한이 있는 사내 문서에서 질문과 관련된 충분한 근거를 찾지 못했습니다.",
                citations=[],
                ops_evidence=ops_evidence,
            )

        user_prompt = build_user_prompt(req.question, valid_rows, ops_evidence=ops_evidence)
        try:
            answer_text = self.llm.generate(SYSTEM_PROMPT, user_prompt)
        except Exception as e:
            elapsed = time.perf_counter() - t0
            RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
            RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="error").inc()
            self._log_event(req.request_id, "error", len(valid_rows), elapsed)
            raise HTTPException(
                status_code=503,
                detail=f"Model inference failed on {settings.ROUTE_MODE} (Fail-Closed). Error: {e}",
            )

        citations = [
            Citation(
                doc_id=r["doc_id"],
                version=r["version"],
                page=r["page"],
                chunk_id=r["chunk_id"],
                similarity=round(float(r["similarity"]), 4),
            )
            for r in valid_rows
        ]

        elapsed = time.perf_counter() - t0
        RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
        RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="ok").inc()
        self._log_event(req.request_id, "ok", len(valid_rows), elapsed)

        return ChatResponse(
            request_id=req.request_id,
            route_mode=settings.ROUTE_MODE,
            status="ok",
            answer=answer_text,
            citations=citations,
            ops_evidence=ops_evidence,
        )
