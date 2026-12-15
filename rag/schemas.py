from typing import List, Optional, Literal, Any
from pydantic import BaseModel, Field


class VerifiedUserContext(BaseModel):
    user_id: str
    role: Literal["EMPLOYEE", "ADMIN"]
    department: str
    allowed_classifications: List[Literal["GENERAL", "CONFIDENTIAL"]]


class ChatRequest(BaseModel):
    request_id: str
    question: str = Field(..., min_length=1, max_length=2000)
    include_ops: bool = False
    top_k: Optional[int] = Field(default=None, ge=1, le=20)


class Citation(BaseModel):
    doc_id: str
    version: int
    page: int
    chunk_id: str
    similarity: float


class AwsOpsEvidence(BaseModel):
    tool: str
    region: str
    resource_id: str
    observed_at: str
    unit: str
    status: Literal["ok", "unknown", "error"]
    data: Optional[Any] = None
    error: Optional[str] = None


class ChatResponse(BaseModel):
    request_id: str
    route_mode: Literal["general", "confidential"]
    status: Literal["ok", "insufficient_evidence"]
    answer: str
    citations: List[Citation] = []
    ops_evidence: Optional[List[AwsOpsEvidence]] = None
    error: Optional[str] = None
