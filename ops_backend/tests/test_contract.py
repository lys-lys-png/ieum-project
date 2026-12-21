from fastapi.testclient import TestClient
from diagnostic_contract import contract
from app.main import app


def test_diagnostic_contract_is_offline():
    assert "/v1/diagnostics" not in app.openapi()["paths"]
    client = TestClient(contract)
    data = dict(
        region="ap-northeast-2",
        resource_type="ec2",
        resource_id="ec2-demo",
        symptom="high_cpu",
    )
    assert client.post("/v1/diagnostics", json=data).json()["is_mock"]
    assert (
        client.post("/v1/diagnostics", json=dict(data, command="restart")).status_code
        == 422
    )
    assert (
        client.post("/v1/diagnostics", json=dict(data, resource_id="other")).status_code
        == 403
    )
