from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from app import config, main
from app.diagnosis import assess
from test_ops import REGION, client, headers, setup  # noqa: F401


@pytest.mark.parametrize(
    "kind,symptom,status",
    [
        ("ec2", "high_cpu", "warning"),
        ("ecs", "task_shortage", "warning"),
        ("rds", "low_storage", "warning"),
        ("ec2", "missing_data", "unknown"),
    ],
)
def test_diagnosis(kind, symptom, status):
    payload = dict(
        region=REGION, resource_id=kind + "-demo", resource_type=kind, symptom=symptom
    )
    response = client.post("/v1/diagnostics", json=payload, headers=headers("rag"))
    assert response.status_code == 200
    body = response.json()
    assert body["is_mock"] and body["status"] == status and body["evidence"]
    assert bool(body["candidates"]) == (status == "warning")


def test_contract_restricts_access():
    payload = dict(
        region=REGION, resource_id="ec2-demo", resource_type="ec2", symptom="high_cpu"
    )
    for data, auth, expected in [
        (payload, {}, 401),
        (payload, headers(resources=[]), 403),
        (dict(payload, region="us-east-1"), headers(), 403),
        (dict(payload, resource_type="rds"), headers(), 403),
        (dict(payload, symptom="restart"), headers(), 422),
        (dict(payload, command="restart"), headers(), 422),
        (dict(payload, body="CONFIDENTIAL"), headers(), 422),
    ]:
        r = client.post("/v1/diagnostics", json=data, headers=auth)
        assert r.status_code == expected
        assert "CONFIDENTIAL" not in r.text


def test_summary():
    response = client.get(
        "/v1/health/summary",
        params=dict(region=REGION, resource_id="ecs-demo"),
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "warning"


def test_cpu_gap_and_stale_values_remain_unknown():
    row = {"state": "running", "checks": {"System": "ok", "Instance": "ok"}}
    now = datetime.now(UTC)
    metric = dict(
        metric="CPUUtilization",
        status="current",
        points=[
            dict(timestamp=now - timedelta(minutes=i), value=99) for i in (5, 15, 20)
        ],
    )
    assert assess("ec2", row, metric, "high_cpu")[0] == "unknown"
    metric["status"] = "delayed"
    assert assess("ec2", row, metric, "high_cpu")[0] == "unknown"


@pytest.mark.parametrize("denied_service", ["ec2", "cloudwatch"])
@pytest.mark.parametrize(
    "endpoint,issuer", [("summary", "gateway"), ("diagnostics", "rag")]
)
def test_aws_permission_error_is_unknown(monkeypatch, denied_service, endpoint, issuer):
    main.app.state.mode = "live"

    def aws(service, region):
        if service == denied_service:
            raise ClientError(
                {
                    "Error": {
                        "Code": "AccessDeniedException",
                        "Message": "private AWS detail",
                    }
                },
                "Lookup",
            )

    monkeypatch.setattr(main, "aws", aws)
    monkeypatch.setitem(
        main.resources.READERS, "ec2", lambda *_: main.resources.SAMPLES["ec2"]
    )
    target = dict(region=REGION, resource_id="ec2-demo")
    if endpoint == "summary":
        response = client.get(
            "/v1/health/summary", params=target, headers=headers(issuer)
        )
    else:
        response = client.post(
            "/v1/diagnostics",
            headers=headers(issuer),
            json=dict(target, resource_type="ec2", symptom="high_cpu"),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "unknown" and body["is_mock"] is False
    assert body["candidates"] == []
    assert body["evidence"][-1]["source"] == denied_service
    assert body["evidence"][-1]["state"] == "access_denied"
    assert "private AWS detail" not in response.text


def test_seoul_registry_is_explicit_live_configuration(monkeypatch):
    sample = Path(__file__).resolve().parents[1] / "docs/ops-targets.seoul.example.json"
    monkeypatch.setenv("OPS_TARGETS", sample.read_text(encoding="utf8"))
    monkeypatch.setenv("OPS_MODE", "live")
    _, targets, _ = config.config()
    assert len(targets) == 4
    assert all(
        target.region == REGION and target.service != "EC2"
        for target in targets.values()
    )
    registry = json.loads(sample.read_text(encoding="utf8"))
    monkeypatch.setenv("OPS_MODE", "stub")
    assert not registry.keys() & config.config()[1].keys()
