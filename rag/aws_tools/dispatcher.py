from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from rag.config import settings
from rag.schemas import AwsOpsEvidence

BOTO_CONFIG = Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 1})
ALLOWED_TOOLS = {"ec2_status", "ecs_status", "rds_status", "cw_alarms"}


class AwsOpsDispatcher:
    def __init__(self, clients: Optional[Dict[str, Any]] = None):
        self._clients = clients or {}

    def _get_client(self, service_name: str):
        if service_name not in self._clients:
            self._clients[service_name] = boto3.client(
                service_name, region_name=settings.AWS_ALLOWED_REGION, config=BOTO_CONFIG
            )
        return self._clients[service_name]

    def get_summary(self, tools: Optional[List[str]] = None) -> List[AwsOpsEvidence]:
        if settings.ROUTE_MODE == "confidential" or settings.AWS_TOOLS_MODE == "disabled":
            return []

        target_tools = [t for t in (tools or ["ec2_status", "ecs_status", "rds_status", "cw_alarms"]) if t in ALLOWED_TOOLS]
        now_iso = datetime.now(timezone.utc).isoformat()

        if settings.AWS_TOOLS_MODE == "mock":
            return [
                AwsOpsEvidence(
                    tool=t,
                    region=settings.AWS_ALLOWED_REGION,
                    resource_id=f"ieum-{t}",
                    observed_at=now_iso,
                    unit="count",
                    status="ok",
                    data={"mock": True, "healthy": True},
                )
                for t in target_tools
            ]

        return [self._run_live_tool(t, now_iso) for t in target_tools]

    def _run_live_tool(self, tool: str, now_iso: str) -> AwsOpsEvidence:
        try:
            if tool == "ec2_status":
                client = self._get_client("ec2")
                resp = client.describe_instances(MaxResults=10)
                instances = [i for r in resp.get("Reservations", []) for i in r.get("Instances", [])]
                running = sum(1 for i in instances if i.get("State", {}).get("Name") == "running")
                return AwsOpsEvidence(
                    tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="ec2-summary",
                    observed_at=now_iso, unit="count", status="ok",
                    data={"instance_count": len(instances), "running_count": running},
                )
            if tool == "ecs_status":
                client = self._get_client("ecs")
                clusters = client.list_clusters(maxResults=10).get("clusterArns", [])
                return AwsOpsEvidence(
                    tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="ecs-summary",
                    observed_at=now_iso, unit="count", status="ok",
                    data={"active_clusters": len(clusters)},
                )
            if tool == "rds_status":
                client = self._get_client("rds")
                dbs = client.describe_db_instances(MaxRecords=20).get("DBInstances", [])
                statuses = [
                    {"id": d.get("DBInstanceIdentifier"), "status": d.get("DBInstanceStatus")}
                    for d in dbs
                ]
                return AwsOpsEvidence(
                    tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="rds-summary",
                    observed_at=now_iso, unit="count", status="ok",
                    data={"db_count": len(dbs), "instances": statuses},
                )
            if tool == "cw_alarms":
                client = self._get_client("cloudwatch")
                alarms = client.describe_alarms(StateValue="ALARM", MaxRecords=10).get("MetricAlarms", [])
                return AwsOpsEvidence(
                    tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="cw-alarms",
                    observed_at=now_iso, unit="count", status="ok",
                    data={"alarm_count": len(alarms), "alarm_names": [a.get("AlarmName") for a in alarms]},
                )
        except ClientError as e:
            code = e.response["Error"].get("Code", "ClientError")
            return AwsOpsEvidence(tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="restricted", observed_at=now_iso, unit="none", status="error", error=f"{code} (판단 불가)")
        except BotoCoreError as e:
            return AwsOpsEvidence(tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="unreachable", observed_at=now_iso, unit="none", status="error", error=f"{type(e).__name__} (조회 실패)")
        return AwsOpsEvidence(tool=tool, region=settings.AWS_ALLOWED_REGION, resource_id="unknown", observed_at=now_iso, unit="none", status="unknown", error="지원하지 않는 조회 항목")
