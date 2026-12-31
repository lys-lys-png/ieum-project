import json
import logging
import time
from fastapi import HTTPException
from rag.config import settings
from rag.schemas import (
    ChatRequest,
    ChatResponse,
    EvidenceResolveRequest,
    EvidenceResolveResponse,
    SourceItem,
    VerifiedUserContext,
)
from rag.retrieval.repository import VectorRepository
from rag.providers.embedding import EmbeddingProvider
from rag.providers.llm import BaseLLMProvider, get_llm_provider
from rag.providers.prompt import SYSTEM_PROMPT, build_user_prompt_with_meta
from rag.aws_tools.dispatcher import AwsOpsDispatcher
from rag.metrics import RAG_LATENCY, RAG_REQUESTS, RAG_RETRIEVED_CHUNKS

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

    def answer_question(
        self,
        req: ChatRequest,
        user: VerifiedUserContext,
        request_id: str = "unknown",
    ) -> ChatResponse:
        t0 = time.perf_counter()
        eff_req_id = req.request_id or request_id

        # 이중 보안 가드 1: 미분류(UNCLASSIFIED) 요청은 경로와 무관하게 차단
        if user.classification == "UNCLASSIFIED":
            raise HTTPException(status_code=403, detail="FORBIDDEN")

        # 이중 보안 가드 2: 외부(general) 경로 인스턴스에 내부/기밀 요청 유입 차단
        if settings.ROUTE_MODE == "general":
            if user.route == "INTERNAL" or user.classification == "CONFIDENTIAL":
                raise HTTPException(status_code=403, detail="FORBIDDEN")

        # 이중 보안 가드 3: 기밀(CONFIDENTIAL) 데이터 요청인데 사용자 clearance가 GENERAL이면 차단
        if user.classification == "CONFIDENTIAL" and user.clearance != "CONFIDENTIAL":
            raise HTTPException(status_code=403, detail="FORBIDDEN")

        # 이중 보안 가드 4 (대안 ⑤): 사전 근거 주입은 내부(confidential) 경로 + include_ops=False에서만 허용
        refs = req.reference_evidence
        if refs:
            if settings.ROUTE_MODE != "confidential" or req.include_ops:
                raise HTTPException(status_code=403, detail="FORBIDDEN")
            ref_bytes = len(json.dumps(refs, ensure_ascii=False).encode("utf-8"))
            if ref_bytes > settings.MAX_REFERENCE_EVIDENCE_BYTES:
                raise HTTPException(status_code=413, detail="EVIDENCE_TOO_LARGE")

        # 일반 경로는 항상 GENERAL만 허용, 기밀 경로는 사용자 clearance 기반 허용 등급 사용
        allowed_classes = ["GENERAL"] if settings.ROUTE_MODE == "general" else user.allowed_classifications

        try:
            query_vec = self.embedder.embed_query(req.question)
            top_k = req.top_k or settings.TOP_K
            rows = self.repo.search_chunks(
                query_embedding=query_vec,
                department=user.department,
                allowed_classifications=allowed_classes,
                embedding_model_id=settings.EMBEDDING_MODEL_ID,
                embedding_dim=settings.EMBEDDING_DIM,
                top_k=top_k,
            )
        except Exception:
            elapsed = time.perf_counter() - t0
            RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
            RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="error").inc()
            self._log_event(eff_req_id, "error", 0, elapsed)
            raise HTTPException(status_code=503, detail="SERVICE_UNAVAILABLE")

        valid_rows = [r for r in rows if float(r["similarity"]) >= settings.MIN_SIMILARITY_SCORE]
        RAG_RETRIEVED_CHUNKS.labels(route_mode=settings.ROUTE_MODE).observe(len(valid_rows))

        ops_evidence = []
        if req.include_ops and settings.ROUTE_MODE == "general" and user.role == "ADMIN":
            ops_evidence = self.aws_ops.get_summary()

        # 근거 부족 시 LLM 호출 없이 빈 sources 배열과 안내 문구 반환
        if not valid_rows and not refs:
            elapsed = time.perf_counter() - t0
            RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
            RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="insufficient_evidence").inc()
            self._log_event(eff_req_id, "insufficient_evidence", 0, elapsed)
            return ChatResponse(
                answer="권한이 있는 사내 문서에서 질문과 관련된 충분한 근거를 찾지 못했습니다.",
                sources=[],
                ops_evidence=ops_evidence,
                request_id=eff_req_id,
                reference_sources=[] if refs is not None else None,
            )

        user_prompt, included_rows, included_ref_ids = build_user_prompt_with_meta(
            req.question,
            valid_rows,
            ops_evidence=ops_evidence or None,
            reference_evidence=refs,
            history=req.history,
            attachment=req.attachment,
        )
        used_ref_ids = included_ref_ids if refs is not None else None

        try:
            answer_text = self.llm.generate(SYSTEM_PROMPT, user_prompt)
        except Exception:
            elapsed = time.perf_counter() - t0
            RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
            RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="error").inc()
            self._log_event(eff_req_id, "error", len(included_rows), elapsed)
            raise HTTPException(status_code=503, detail="SERVICE_UNAVAILABLE")

        sources = [
            SourceItem(
                doc_id=r["doc_id"],
                version=r["version"],
                page=r["page"],
                chunk_id=r["chunk_id"],
            )
            for r in included_rows
        ]

        elapsed = time.perf_counter() - t0
        RAG_LATENCY.labels(route_mode=settings.ROUTE_MODE, stage="total").observe(elapsed)
        RAG_REQUESTS.labels(route_mode=settings.ROUTE_MODE, status="ok").inc()
        self._log_event(eff_req_id, "ok", len(valid_rows), elapsed)

        return ChatResponse(
            answer=answer_text,
            sources=sources,
            ops_evidence=ops_evidence,
            request_id=eff_req_id,
            reference_sources=used_ref_ids,
        )

    def resolve_evidence(
        self,
        req: EvidenceResolveRequest,
        user: VerifiedUserContext,
    ) -> EvidenceResolveResponse:
        if settings.ROUTE_MODE != "general" or user.classification == "UNCLASSIFIED":
            raise HTTPException(status_code=403, detail="FORBIDDEN")
        try:
            row = self.repo.resolve_chunk(
                doc_id=req.doc_id,
                version=req.version,
                page=req.page,
                chunk_id=req.chunk_id,
                department=user.department,
            )
        except Exception:
            raise HTTPException(status_code=503, detail="SERVICE_UNAVAILABLE")
        if not row or not str(row.get("excerpt", "")).strip():
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return EvidenceResolveResponse(
            doc_id=row["doc_id"],
            version=int(row["version"]),
            page=int(row["page"]),
            chunk_id=row["chunk_id"],
            status="READY",
            classification="GENERAL",
            excerpt=str(row["excerpt"]),
        )
