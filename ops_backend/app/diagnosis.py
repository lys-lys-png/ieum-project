from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from botocore.exceptions import ClientError
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

from app.auth import authorize, resolve_target
from app.schemas import Error, Lookup, Observation, Point
from collectors import cloudwatch, resources
from collectors.errors import ACCESS_DENIED_CODES


class DiagnosisRequest(Lookup):
    resource_type: Literal["ec2", "ecs", "rds"]
    symptom: Literal["high_cpu", "low_storage", "task_shortage", "missing_data"]


class Evidence(BaseModel):
    source: Literal["ec2", "ecs", "rds", "cloudwatch"]
    state: str
    metric: str | None = None
    unit: str | None = None
    period_seconds: int | None = None
    points: list[Point] = []
    checks: dict[str, str | int] = {}


class Diagnosis(Observation):
    status: Literal["ok", "warning", "critical", "unknown"]
    evidence: list[Evidence]
    candidates: list[str]
    recommended_checks: list[str]


def assess(kind, row, metric, symptom):
    checks = row["checks"]
    if kind == "ec2" and "impaired" in checks.values():
        return (
            "critical",
            ["EC2 상태 검사 실패"],
            ["시스템·인스턴스 검사 결과와 이벤트 확인"],
        )
    if kind == "rds" and row["state"] in {
        "failed",
        "incompatible-restore",
        "storage-full",
    }:
        return "critical", ["RDS 장애 상태 관측"], ["RDS 이벤트와 스토리지 상태 확인"]
    if symptom is None and kind == "ecs" and checks["desired"] > checks["running"]:
        return assess(kind, row, None, "task_shortage")
    if symptom == "task_shortage":
        if checks["desired"] > checks["running"]:
            return (
                "warning",
                ["실행 태스크 수가 목표보다 적음"],
                ["ECS 서비스 이벤트와 최근 배포 확인"],
            )
        return "ok", [], []
    if not metric or metric["status"] != "current" or not metric["points"]:
        return "unknown", [], ["CloudWatch 수집 상태와 데이터 시각 확인"]
    if symptom == "missing_data":
        return "ok", [], []
    points = metric["points"]
    if (
        kind == "rds"
        and symptom in (None, "low_storage")
        and points[0]["value"] < 5 * 1024**3
    ):
        return (
            "warning",
            ["RDS 여유 저장공간 부족 가능성"],
            ["용량 추이와 스토리지 자동 확장 설정 확인"],
        )
    if metric["metric"] == "CPUUtilization":
        recent = points[:3]
        if len(recent) != 3 or any(
            left["timestamp"] - right["timestamp"] != timedelta(minutes=5)
            for left, right in zip(recent, recent[1:])
        ):
            return "unknown", [], ["최근 5분 CPU 관측값 3개가 연속인지 확인"]
        if all(point["value"] >= 85 for point in recent):
            return (
                "warning",
                ["지속적인 CPU 부하 증가 가능성"],
                ["CPU 사용률 추세와 최근 변경 이력 확인"],
            )
    if symptom is None and (
        (
            kind == "ec2"
            and (row["state"] != "running" or any(v != "ok" for v in checks.values()))
        )
        or (kind == "rds" and row["state"] != "available")
    ):
        return "unknown", [], ["리소스의 현재 상태 및 최근 이벤트 확인"]
    return "ok", [], []


def install(app: FastAPI, aws, errors):
    def unknown_from_aws(q, exc, source, evidence=()):
        if exc.response["Error"]["Code"] not in ACCESS_DENIED_CODES:
            raise exc
        return Diagnosis(
            region=q.region,
            resource_id=q.resource_id,
            observed_at=datetime.now(UTC),
            is_mock=False,
            status="unknown",
            evidence=[*evidence, Evidence(source=source, state="access_denied")],
            candidates=[],
            recommended_checks=["운영 API 실행 역할의 AWS 읽기 권한 확인"],
        )

    def run(q, request, allowed, symptom=None):
        target = resolve_target(request, allowed, q.region, q.resource_id)
        kind = target.service.lower()
        if symptom is not None and q.resource_type != kind:
            raise HTTPException(403, "RESOURCE_DENIED")
        if (symptom == "task_shortage" and kind != "ecs") or (
            symptom == "low_storage" and kind != "rds"
        ):
            raise HTTPException(422, "SYMPTOM_NOT_SUPPORTED")
        mock = app.state.mode == "stub"
        try:
            row = (
                resources.SAMPLES[kind]
                if mock
                else resources.READERS[kind](aws(kind, q.region), target.dimensions)
            )
        except ClientError as exc:
            return unknown_from_aws(q, exc, kind)
        if row is None:
            raise HTTPException(404, "NOT_FOUND")
        now = datetime.now(UTC)
        evidence = [Evidence(source=kind, state=row["state"], checks=row["checks"])]
        metric = None
        if symptom != "task_shortage" and not (
            symptom is None and kind == "ecs" and row["checks"]["desired"] == 0
        ):
            name = (
                "FreeStorageSpace"
                if kind == "rds" and symptom in (None, "low_storage")
                else "CPUUtilization"
            )
            if mock:
                value = 2 * 1024**3 if name == "FreeStorageSpace" else 91
                points = (
                    []
                    if symptom == "missing_data"
                    else [
                        {"timestamp": now - timedelta(minutes=i * 5), "value": value}
                        for i in range(1, 4)
                    ]
                )
                metric = dict(
                    metric=name,
                    unit=cloudwatch.METRICS[target.service][1][name],
                    period=300,
                    status="current" if points else "unknown",
                    points=points,
                )
            else:
                try:
                    metric = cloudwatch.collect(
                        aws("cloudwatch", q.region),
                        {q.resource_id: (q.region, target.service, target.dimensions)},
                        q.resource_id,
                        name,
                        now,
                    )
                except ClientError as exc:
                    return unknown_from_aws(q, exc, "cloudwatch", evidence)
            evidence.append(
                Evidence(
                    source="cloudwatch",
                    state=metric["status"],
                    metric=name,
                    unit=metric["unit"],
                    period_seconds=metric["period"],
                    points=metric["points"][:3],
                )
            )
        outcome = (
            ("ok", [], [])
            if symptom is None and kind == "ecs" and row["checks"]["desired"] == 0
            else assess(kind, row, metric, symptom)
        )
        status, candidates, recommended_checks = outcome
        return Diagnosis(
            region=q.region,
            resource_id=q.resource_id,
            observed_at=now,
            is_mock=mock,
            status=status,
            evidence=evidence,
            candidates=candidates,
            recommended_checks=recommended_checks,
        )

    @app.get("/v1/health/summary", response_model=Diagnosis, responses=errors)
    def health_summary(
        q: Annotated[Lookup, Query()], request: Request, allowed=Depends(authorize)
    ):
        return run(q, request, allowed)

    @app.post(
        "/v1/diagnostics",
        response_model=Diagnosis,
        responses={**errors, 422: {"model": Error}},
    )
    def diagnose(q: DiagnosisRequest, request: Request, allowed=Depends(authorize)):
        return run(q, request, allowed, q.symptom)
