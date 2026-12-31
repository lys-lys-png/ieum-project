from contextlib import asynccontextmanager
import logging
import uuid
from typing import List
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from rag.config import settings
from rag.schemas import (
    AwsOpsEvidence,
    ChatRequest,
    ChatResponse,
    EvidenceResolveRequest,
    EvidenceResolveResponse,
    VerifiedUserContext,
)
from rag.auth import verify_internal_token
from rag.service import RagService
from rag.retrieval.repository import VectorRepository
from rag.aws_tools.dispatcher import AwsOpsDispatcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("ieum.api")

repo = VectorRepository()
aws_dispatcher = AwsOpsDispatcher()
rag_service: RagService = None

DEFAULT_ERROR_CODES = {
    401: "INVALID_TOKEN",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    413: "EVIDENCE_TOO_LARGE",
    422: "INVALID_REQUEST",
    503: "SERVICE_UNAVAILABLE",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global rag_service
    settings.validate_security()
    if settings.STARTUP_VERIFY_EMBEDDING:
        repo.verify_embedding_contract(settings.EMBEDDING_MODEL_ID, settings.EMBEDDING_DIM)
    rag_service = RagService(repo=repo, aws_ops=aws_dispatcher)
    try:
        yield
    finally:
        repo.close()


app = FastAPI(title="IEUM AI - RAG Backend (Role D)", lifespan=lifespan)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or f"REQ-{uuid.uuid4().hex[:12]}"
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    request_id = getattr(request.state, "request_id", "unknown")
    code = DEFAULT_ERROR_CODES.get(exc.status_code, f"HTTP_{exc.status_code}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": code}, "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "INVALID_REQUEST"}, "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception("Unhandled error request_id=%s", request_id)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "INTERNAL_SERVER_ERROR"}, "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "ieum-rag", "route_mode": settings.ROUTE_MODE, "llm_mode": settings.LLM_MODE}


@app.get("/ready")
def ready():
    if not repo.check_connection():
        raise HTTPException(status_code=503, detail="SERVICE_UNAVAILABLE")
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/chat", response_model=ChatResponse, response_model_exclude_none=True)
def chat(
    req: ChatRequest,
    request: Request,
    user: VerifiedUserContext = Depends(verify_internal_token),
):
    service = rag_service or RagService(repo=repo, aws_ops=aws_dispatcher)
    req_id = getattr(request.state, "request_id", "unknown")
    return service.answer_question(req, user, request_id=req_id)


@app.get("/ops/summary", response_model=List[AwsOpsEvidence])
def ops_summary(user: VerifiedUserContext = Depends(verify_internal_token)):
    if user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="FORBIDDEN")
    return aws_dispatcher.get_summary()


@app.post("/rag/evidence/resolve", response_model=EvidenceResolveResponse)
def resolve_evidence(
    req: EvidenceResolveRequest,
    user: VerifiedUserContext = Depends(verify_internal_token),
):
    service = rag_service or RagService(repo=repo, aws_ops=aws_dispatcher)
    return service.resolve_evidence(req, user)
