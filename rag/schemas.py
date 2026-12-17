from typing import Any, List, Literal, Optional
from pydantic import BaseModel, Field


class VerifiedUserContext(BaseModel):
    user_id: str
    role: Literal["EMPLOYEE", "ADMIN"]
    department: str
    clearance: Literal["GENERAL", "CONFIDENTIAL"]
    classification: Literal["GENERAL", "CONFIDENTIAL", "UNCLASSIFIED"] = "GENERAL"
    route: Literal["INTERNAL", "EXTERNAL"] = "EXTERNAL"

    @property
    def allowed_classifications(self) -> List[str]:
        # C 보안 정책: clearance=general -> GENERAL만, clearance=confidential -> GENERAL+CONFIDENTIAL (UNCLASSIFIED 항상 제외)
        if self.clearance == "CONFIDENTIAL":
            return ["GENERAL", "CONFIDENTIAL"]
        return ["GENERAL"]


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    history: List[str] = Field(default_factory=list)
    attachment: str = Field(default="", max_length=10000)
    # 선택 호환 필드 (미전달 시 X-Request-ID 헤더 및 기본값 사용)
    request_id: Optional[str] = None
    include_ops: bool = False
    top_k: Optional[int] = Field(default=None, ge=1, le=20)


class SourceItem(BaseModel):
    doc_id: str
    version: int
    page: int
    chunk_id: str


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
    answer: str
    sources: List[SourceItem] = Field(default_factory=list)
    ops_evidence: List[AwsOpsEvidence] = Field(default_factory=list)
    request_id: str
