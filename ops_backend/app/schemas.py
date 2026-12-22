from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: str = Field(min_length=1, max_length=128)
    region: str = Field(min_length=1, max_length=40)


class MetricQuery(Lookup):
    metric: Literal["CPUUtilization", "MemoryUtilization", "FreeStorageSpace"]
    window_minutes: int = Field(default=60, ge=5, le=1440)
    limit: int = Field(default=12, ge=1, le=288)


class Observation(Lookup):
    observed_at: datetime
    is_mock: bool


class Resource(Observation):
    resource_type: Literal["ec2", "ecs", "rds"]
    state: str
    checks: dict[str, str | int]


class Point(BaseModel):
    timestamp: datetime
    value: float


class Metric(Observation):
    metric: str
    unit: str
    period: int
    start: datetime
    end: datetime
    status: Literal["current", "delayed", "unknown"]
    points: list[Point]
    latest: Point | None


class Error(BaseModel):
    detail: str
