from datetime import UTC, datetime, timedelta

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from collectors.cloudwatch import collect

END = datetime(2026, 12, 21, 8, tzinfo=UTC)
REGION = "ap-northeast-2"
ACL = {"demo": (REGION, "EC2", {"InstanceId": "i-demo"})}


@pytest.fixture
def cw():
    return boto3.client(
        "cloudwatch",
        region_name=REGION,
        aws_access_key_id="stub",
        aws_secret_access_key="stub",
    )


@pytest.mark.parametrize(
    "age,state", [(None, "unknown"), (5, "current"), (15, "delayed")]
)
def test_data(cw, age, state):
    with Stubber(cw) as stub:
        row = dict(
            Id="m",
            StatusCode="Complete",
            Values=[0.0] if age else [],
            Timestamps=[END - timedelta(minutes=age)] if age else [],
        )
        stub.add_response("get_metric_data", {"MetricDataResults": [row]})
        data = collect(cw, ACL, "demo", "CPUUtilization", END)
        assert data["status"] == state
        assert (data["latest"] is None) == (age is None)


@pytest.mark.parametrize("code", ["AccessDenied", "Throttling"])
def test_error(cw, code):
    with Stubber(cw) as stub:
        stub.add_client_error("get_metric_data", code)
        with pytest.raises(ClientError) as caught:
            collect(cw, ACL, "demo", "CPUUtilization", END)
        assert caught.value.response["Error"]["Code"] == code


def test_reject(cw):
    with Stubber(cw):
        with pytest.raises(PermissionError):
            collect(cw, ACL, "other", "CPUUtilization", END)
        with pytest.raises(ValueError):
            collect(cw, ACL, "demo", "MemoryUtilization", END)
