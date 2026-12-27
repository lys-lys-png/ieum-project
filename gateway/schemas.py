# UI 입력과 서버가 검증한 사용자 정보를 분리한다.
from typing import Literal, Annotated
from uuid import UUID

from datetime import datetime
from pydantic import AwareDatetime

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
    can_read_ops: bool = False


# 사용자 채팅 요청 형식
class Question(BaseModel):
    # 클라이언트가 임의로 전달한 role 등의 필드는 무시
    model_config = ConfigDict(extra="ignore")
    session_id: UUID | None = None
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=8)
    question: str = Field(min_length=1, max_length=2000)
    history: list[Annotated[str, Field(max_length=64000)]] = Field(default_factory=list, max_length=12)
    # 첨부 텍스트의 현행 요청 한도
    attachment: str = Field(default="", max_length=10000)
    top_k: int = Field(default=5, ge=1, le=20, strict=True)
    include_ops: bool = Field(default=False, strict=True)


class Source(BaseModel):
    model_config = ConfigDict(strict=True)

    doc_id: str = Field(
        min_length=1,
        max_length=256,
        pattern=r"^[A-Za-z0-9._:-]+$"
    )

    version: int = Field(ge=1)

    page: int = Field(ge=1)

    chunk_id: str = Field(
        min_length=1,
        max_length=512,
        pattern=r"^[A-Za-z0-9._:-]+$"
    )

# AWS 조회 도구별 반환 허용 필드
COUNTS = {
    "ec2_status": (
        "instance_count",
        "running_count",
    ),
    "ecs_status": (
        "active_clusters",
    ),
    "rds_status": (
        "db_count",
    ),
    "cw_alarms": (
        "alarm_count",
    ),
}


class OpsSummary(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
    )

    tool: Literal[
        "ec2_status",
        "ecs_status",
        "rds_status",
        "cw_alarms",
    ]

    region: str = Field(
        pattern=r"^[a-z]{2}-[a-z]+-[0-9]+$",
        max_length=32,
    )

    observed_at: AwareDatetime

    status: Literal["ok", "unknown", "error"]

    data: dict[str, int | bool] | None

    @classmethod
    def project(cls, row):
        tool = row["tool"]
        status = row["status"]

        data = None
        raw = row.get("data")

        # 기존 D의 Mock 응답 호환
        if (
            status == "ok"
            and isinstance(raw, dict)
            and raw.get("mock") is True
            and raw.get("healthy") is True
        ):
            data = {
                "mock": True,
                "healthy": True,
            }

        # 실제 AWS 조회 결과
        elif status == "ok":
            data = {
                key: raw[key]
                for key in COUNTS[tool]
            }

            if any(
                type(value) is not int or value < 0
                for value in data.values()
            ):
                raise ValueError

        return cls(
            tool=tool,
            region=row["region"],
            status=status,
            observed_at=datetime.fromisoformat(
                row["observed_at"]
            ),
            data=data,
        )

class Answer(BaseModel):
    model_config = ConfigDict(strict=True)
    answer: str = Field(max_length=64000)
    sources: list[Source] = Field(max_length=40)
    ops_evidence: list[dict] = Field(max_length=16)
    request_id: str = Field(pattern=r"^[A-Za-z0-9._:/-]{1,128}$")


class ReferencedAnswer(Answer):
    # Required on an augmented call so older D deployments cannot silently
    # ignore reference_evidence and return an ordinary answer.
    reference_sources: list[str] = Field(max_length=8)


class Registration(BaseModel):
    document_id: UUID
    job_id: UUID
    status: Literal["PENDING", "QUEUED", "PROCESSING", "SUCCEEDED", "FAILED"]


class UploadReceipt(Registration):
    classification: Grade
    external_approved: bool


class Document(BaseModel):
    document_id: UUID
    version: int = Field(strict=True, ge=1)
    status: Literal["PENDING", "PROCESSING", "READY", "FAILED"]


class RegisteredDocument(BaseModel):
    document_id: UUID
    classification: Grade


class DocumentPage(BaseModel):
    items: list[RegisteredDocument]
    has_more: bool


class DeletedDocument(BaseModel):
    document_id: UUID
    status: Literal["DELETED"]
