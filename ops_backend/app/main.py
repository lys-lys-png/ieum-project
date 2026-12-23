from datetime import UTC, datetime, timedelta
from typing import Annotated

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import config
from app.auth import resolve
from app.schemas import Error, Lookup, Metric, MetricQuery, Resource
from collectors import cloudwatch, resources
from collectors.errors import ACCESS_DENIED_CODES
from app.diagnosis import install

app = FastAPI(title="IEUM Operations", version="0.1.0")
app.state.mode, app.state.targets, app.state.keys = config.config()
errors = {n: {"model": Error} for n in (401, 403, 404, 429, 502, 503)}


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    if request.url.path.rstrip("/") == "/v1/diagnostics":
        return JSONResponse({"detail": "INVALID_REQUEST"}, status_code=422)
    return await request_validation_exception_handler(request, exc)


def aws(service, region):
    return boto3.client(
        service,
        region_name=region,
        config=Config(
            connect_timeout=2, read_timeout=4, retries={"total_max_attempts": 2}
        ),
    )


@app.exception_handler(ClientError)
def upstream(request: Request, exc: ClientError):
    code = exc.response["Error"]["Code"]
    if code in ACCESS_DENIED_CODES:
        status, reason = 403, "AWS_ACCESS_DENIED"
    elif code in {"Throttling", "ThrottlingException", "RequestLimitExceeded"}:
        status, reason = 429, "AWS_THROTTLED"
    elif code in {
        "DBInstanceNotFound",
        "DBInstanceNotFoundFault",
        "InvalidInstanceID.NotFound",
        "ClusterNotFoundException",
    }:
        status, reason = 404, "NOT_FOUND"
    else:
        status, reason = 502, "UPSTREAM_ERROR"
    return JSONResponse({"detail": reason}, status_code=status)


@app.exception_handler(BotoCoreError)
def unavailable(request: Request, exc: BotoCoreError):
    return JSONResponse({"detail": "AWS_UNAVAILABLE"}, status_code=503)


@app.get("/health")
def health():
    return {"status": "ok", "is_mock": app.state.mode == "stub"}


@app.get("/ready")
def ready():
    if not config.configured(app.state.keys):
        raise HTTPException(503, "AUTH_NOT_CONFIGURED")
    return {"status": "ready", "is_mock": app.state.mode == "stub"}


def register(kind):
    @app.get(
        "/v1/resources/" + kind,
        response_model=Resource,
        responses=errors,
        operation_id="read_" + kind,
    )
    def read(q: Annotated[Lookup, Query()], target=Depends(resolve)):
        if target.service.lower() != kind:
            raise HTTPException(403, "RESOURCE_DENIED")
        mock = app.state.mode == "stub"
        data = (
            resources.SAMPLES[kind]
            if mock
            else resources.READERS[kind](aws(kind, q.region), target.dimensions)
        )
        if not data:
            raise HTTPException(404, "NOT_FOUND")
        return Resource(
            **q.model_dump(),
            resource_type=kind,
            is_mock=mock,
            observed_at=datetime.now(UTC),
            **data,
        )


for kind in resources.READERS:
    register(kind)


@app.get("/v1/metrics", response_model=Metric, responses=errors)
def metrics(q: Annotated[MetricQuery, Query()], target=Depends(resolve)):
    unit = cloudwatch.METRICS[target.service][1].get(q.metric)
    if not unit:
        raise HTTPException(422, "METRIC_DENIED")
    now = datetime.now(UTC)
    mock = app.state.mode == "stub"
    if mock:
        point = dict(
            timestamp=now - timedelta(minutes=5),
            value=10737418240 if unit == "Bytes" else 42.0,
        )
        data = dict(
            resource_id=q.resource_id,
            region=q.region,
            unit=unit,
            metric=q.metric,
            period=300,
            start=now - timedelta(minutes=q.window_minutes),
            end=now,
            status="current",
            points=[point],
            latest=point,
        )
    else:
        data = cloudwatch.collect(
            aws("cloudwatch", q.region),
            {q.resource_id: (q.region, target.service, target.dimensions)},
            q.resource_id,
            q.metric,
            now,
            q.window_minutes,
        )
    data["points"] = data["points"][: q.limit]
    return Metric(**data, is_mock=mock, observed_at=now)


install(app, lambda service, region: aws(service, region), errors)
