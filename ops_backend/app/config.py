import json
import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from collectors.cloudwatch import METRICS


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    region: str = Field(pattern=r"^[a-z]{2}(-[a-z]+)+-[0-9]+$")
    service: Literal["EC2", "ECS", "RDS"]
    dimensions: dict[str, str]

    @model_validator(mode="after")
    def check_dimensions(self):
        if set(self.dimensions) != set(METRICS[self.service][0]) or not all(
            x.strip() for x in self.dimensions.values()
        ):
            raise ValueError("Invalid target dimensions")
        return self


def config():
    mode = os.getenv("OPS_MODE", "stub")
    if mode not in ("stub", "live"):
        raise ValueError("OPS_MODE must be stub or live")
    if mode == "stub":
        targets = {
            s.lower() + "-demo": Target(
                region="ap-northeast-2", service=s, dimensions={k: "demo" for k in keys}
            )
            for s, (keys, _) in METRICS.items()
        }
    else:
        targets = {
            k: Target.model_validate(v)
            for k, v in json.loads(os.getenv("OPS_TARGETS", "{}")).items()
        }
        if not targets:
            raise ValueError("Live mode requires an approved registry")
    keys = {
        s: os.environ.get("OPS_" + s.upper() + "_KEY", "") for s in ("gateway", "rag")
    }
    return mode, targets, keys


def configured(keys):
    return (
        all(len(v.strip().encode()) >= 32 for v in keys.values())
        and len(set(keys.values())) == 2
    )
