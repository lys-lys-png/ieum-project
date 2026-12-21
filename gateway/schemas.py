# UI 입력과 서버가 검증한 사용자 정보를 분리한다.
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# 문서 보안 등급 정의
Grade = Literal["general", "confidential", "unclassified"]


# Gateway 정상 동작 확인용 응답 모델
class Health(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "security-gateway"


# 인증된 사용자 정보를 저장하는 모델
class User(BaseModel):
    user_id: str
    role: Literal["employee", "admin"]
    department: Literal["IT", "HR", "Finance"]
    clearance: Literal["general", "confidential"]
    name: str
    position: str


# 사용자 채팅 요청 형식
class Question(BaseModel):
    # 클라이언트가 임의로 전달한 role 등의 필드는 무시
    model_config = ConfigDict(extra="ignore")
    question: str = Field(min_length=1, max_length=2000)
    history: list[str] = Field(default_factory=list, max_length=12)
    # 첨부 텍스트의 현행 요청 한도
    attachment: str = Field(default="", max_length=2000)


class Source(BaseModel):
    model_config = ConfigDict(strict=True)
    doc_id: str = Field(min_length=1, max_length=256)
    version: int = Field(ge=1)
    page: int = Field(ge=1)
    chunk_id: str = Field(min_length=1, max_length=512)


class Answer(BaseModel):
    model_config = ConfigDict(strict=True)
    answer: str
    sources: list[Source]
    ops_evidence: list[dict]
    request_id: str = Field(pattern=r"^[A-Za-z0-9._:/-]{1,128}$")


class Registration(BaseModel):
    model_config = ConfigDict(strict=True)
    document_id: str = Field(min_length=1, max_length=256)
    job_id: str = Field(pattern=r"^[a-zA-Z0-9_:-]{1,256}$")
    version: int | None = Field(default=None, ge=1)


class Progress(BaseModel):
    model_config = ConfigDict(strict=True)
    status: Literal["QUEUED", "PROCESSING", "SUCCEEDED", "READY", "FAILED", "DELETED"]
    attempts: int | None = Field(default=None, ge=0)
    error_code: str | None = Field(default=None, pattern=r"^[A-Z0-9_]{1,64}$")
    document_status: (
        Literal["QUEUED", "PROCESSING", "READY", "FAILED", "DELETED"] | None
    ) = None
