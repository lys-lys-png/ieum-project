"""Offline contract only. This app is never mounted in the AWS service."""

from datetime import datetime
from typing import Literal
from fastapi import FastAPI, HTTPException
from app.schemas import Lookup


class DiagnosisRequest(Lookup):
    resource_type: Literal["ec2", "ecs", "rds"]
    symptom: Literal["high_cpu", "low_storage", "task_shortage", "missing_data"]


class DiagnosisResponse(Lookup):
    status: Literal["ok", "warning", "critical", "unknown"]
    observed_at: datetime
    evidence: list[dict]
    candidates: list[str]
    recommended_checks: list[str]
    is_mock: Literal[True]


contract = FastAPI(title="Offline diagnostics contract", version="draft")


@contract.post("/v1/diagnostics", response_model=DiagnosisResponse)
def preview(request: DiagnosisRequest):
    if (
        request.region != "ap-northeast-2"
        or request.resource_id != request.resource_type + "-demo"
    ):
        raise HTTPException(403, "DEMO_ONLY")
    return dict(
        region=request.region,
        resource_id=request.resource_id,
        status="unknown",
        observed_at="2026-12-21T00:00:00Z",
        evidence=[],
        candidates=[],
        recommended_checks=["Check metric freshness"],
        is_mock=True,
    )
