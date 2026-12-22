import boto3
from botocore.stub import Stubber
from rag.config import settings
from rag.aws_tools.dispatcher import AwsOpsDispatcher


def test_aws_tools_stubber_normal_and_empty(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "general")
    monkeypatch.setattr(settings, "AWS_TOOLS_MODE", "live")

    ec2 = boto3.client("ec2", region_name="ap-northeast-2")
    cw = boto3.client("cloudwatch", region_name="ap-northeast-2")

    with Stubber(ec2) as ec2_stub, Stubber(cw) as cw_stub:
        ec2_stub.add_response(
            "describe_instances",
            {"Reservations": [{"Instances": [{"InstanceId": "i-1234", "State": {"Name": "running"}}]}]},
            {"MaxResults": 10},
        )
        cw_stub.add_response("describe_alarms", {"MetricAlarms": []}, {"StateValue": "ALARM", "MaxRecords": 10})

        dispatcher = AwsOpsDispatcher(clients={"ec2": ec2, "cloudwatch": cw})
        results = dispatcher.get_summary(tools=["ec2_status", "cw_alarms"])

    assert results[0].status == "ok" and results[0].data["running_count"] == 1
    assert results[1].status == "ok" and results[1].data["alarm_count"] == 0


def test_aws_tools_stubber_access_denied(monkeypatch):
    monkeypatch.setattr(settings, "ROUTE_MODE", "general")
    monkeypatch.setattr(settings, "AWS_TOOLS_MODE", "live")

    rds = boto3.client("rds", region_name="ap-northeast-2")
    with Stubber(rds) as rds_stub:
        rds_stub.add_client_error("describe_db_instances", service_error_code="AccessDenied")
        dispatcher = AwsOpsDispatcher(clients={"rds": rds})
        results = dispatcher.get_summary(tools=["rds_status"])

    assert results[0].status == "error"
    assert "AccessDenied" in (results[0].error or "")
