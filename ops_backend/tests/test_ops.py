import secrets
import time

import boto3
import jwt
import pytest
from botocore.stub import Stubber
from fastapi.testclient import TestClient

from app import config, main

REGION = "ap-northeast-2"
KEYS = {k: secrets.token_hex(32) for k in ("gateway", "rag")}
client = TestClient(main.app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    from starlette.datastructures import State

    monkeypatch.setattr(main.app, "state", State())
    monkeypatch.setenv("OPS_MODE", "stub")
    monkeypatch.setattr(main.app.state, "targets", config.config()[1], raising=False)
    monkeypatch.setattr(main.app.state, "keys", KEYS, raising=False)
    monkeypatch.setattr(main.app.state, "mode", "stub", raising=False)


def headers(issuer="gateway", **mods):
    now = int(time.time())
    c = dict(
        iss=issuer,
        aud="ieum-ops",
        sub="demo",
        role="admin",
        scope="ops:read",
        resources=list(main.app.state.targets),
        iat=now,
        exp=now + 60,
    )
    c.update(mods)
    return {"Authorization": "Bearer " + jwt.encode(c, KEYS[issuer], algorithm="HS256")}


def get(kind, auth=None, **kwargs):
    params = {"region": REGION, "resource_id": kind + "-demo", **kwargs}
    path = "metrics" if "metric" in params else "resources/" + kind
    return client.get(
        "/v1/" + path, params=params, headers=headers() if auth is None else auth
    )


def live(monkeypatch, kind):
    c = boto3.client(
        kind, region_name=REGION, aws_access_key_id="stub", aws_secret_access_key="stub"
    )
    main.app.state.mode = "live"
    monkeypatch.setattr(main, "aws", lambda *a: c)
    return Stubber(c)


@pytest.mark.parametrize("kind", ["ec2", "ecs", "rds"])
def test_stub(kind):
    assert get(kind, headers("rag")).json()["is_mock"]
    assert get(kind, metric="CPUUtilization").json()["status"] == "current"
    assert get(kind, region="eu-west-1").status_code == 403
    assert get(kind, resource_id="other").status_code == 403
    assert get(kind, command="stop").status_code == 422


def test_auth(monkeypatch):
    for auth, status in [
        ({}, 401),
        (headers(exp=1), 401),
        (headers(role="employee"), 403),
        (headers(resources=[]), 403),
        (headers(aud="D"), 401),
    ]:
        assert get("ec2", auth).status_code == status
    assert get("ec2", metric="MemoryUtilization").status_code == 422
    assert get("ecs", metric="CPUUtilization", window_minutes=1441).status_code == 422
    assert client.get("/ready").status_code == 200
    main.app.state.keys = {"rag": "", "gateway": ""}
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200
    monkeypatch.setenv("OPS_MODE", "live")
    monkeypatch.setenv("OPS_TARGETS", "{}")
    with pytest.raises(ValueError):
        config.config()


@pytest.mark.parametrize("state", ["running", "stopped"])
def test_ec2(monkeypatch, state):
    with live(monkeypatch, "ec2") as s:
        s.add_response(
            "describe_instances",
            {
                "Reservations": [{"Instances": [{"InstanceId": "other"}]}],
                "NextToken": "more",
            },
        )
        s.add_response(
            "describe_instances",
            {
                "Reservations": [
                    {
                        "Instances": [
                            {
                                "InstanceId": "demo",
                                "PrivateIpAddress": "secret",
                                "State": {"Name": state},
                            }
                        ]
                    }
                ]
            },
            {"InstanceIds": ["demo"], "NextToken": "more"},
        )
        s.add_response(
            "describe_instance_status",
            {
                "InstanceStatuses": [
                    {"InstanceId": "demo", "SystemStatus": {"Status": "impaired"}}
                ]
            },
        )
        r = get("ec2")
        assert (
            r.json()["state"] == state
            and r.json()["checks"]["System"] == "impaired"
            and "secret" not in r.text
        )


@pytest.mark.parametrize("desired,running", [(2, 1), (0, 0)])
def test_ecs(monkeypatch, desired, running):
    with live(monkeypatch, "ecs") as s:
        s.add_response(
            "describe_services",
            {
                "services": [
                    dict(
                        serviceName="demo",
                        status="ACTIVE",
                        desiredCount=desired,
                        runningCount=running,
                        pendingCount=0,
                    )
                ]
            },
            {"cluster": "demo", "services": ["demo"]},
        )
        assert get("ecs").json()["checks"] == dict(
            desired=desired, running=running, pending=0
        )


@pytest.mark.parametrize("state", ["available", "creating", "failed"])
def test_rds(monkeypatch, state):
    with live(monkeypatch, "rds") as s:
        s.add_response(
            "describe_db_instances",
            {
                "DBInstances": [
                    dict(
                        DBInstanceIdentifier="demo",
                        DBInstanceStatus=state,
                        MasterUsername="secret",
                    )
                ]
            },
        )
        r = get("rds")
        assert r.json()["state"] == state and "secret" not in r.text


@pytest.mark.parametrize(
    "kind,op,field",
    [
        ("rds", "describe_db_instances", "DBInstances"),
        ("ec2", "describe_instances", "Reservations"),
        ("ecs", "describe_services", "services"),
    ],
)
def test_missing(monkeypatch, kind, op, field):
    with live(monkeypatch, kind) as s:
        s.add_response(op, {field: []})
        assert get(kind).status_code == 404
        s.add_client_error(op, "AccessDenied", "hidden")
        r = get(kind)
        assert r.status_code == 403 and "hidden" not in r.text


@pytest.mark.parametrize(
    "kind,metric,unit",
    [
        ("rds", "FreeStorageSpace", "Bytes"),
        ("ecs", "MemoryUtilization", "Percent"),
        ("ec2", "CPUUtilization", "Percent"),
    ],
)
def test_metrics(monkeypatch, kind, metric, unit):
    with live(monkeypatch, "cloudwatch") as s:
        s.add_response(
            "get_metric_data",
            {
                "MetricDataResults": [
                    {
                        "Id": "m",
                        "StatusCode": "Complete",
                        "Values": [],
                        "Timestamps": [],
                    }
                ]
            },
        )
        data = get(kind, metric=metric).json()
        assert (
            data["unit"] == unit
            and data["status"] == "unknown"
            and data["latest"] is None
        )
        s.add_client_error("get_metric_data", "Throttling")
        assert get(kind, metric=metric).status_code == 429
