"""Read-only CloudWatch collector. The caller supplies the authorized targets."""

from datetime import timedelta
from math import isfinite

METRICS = {
    "EC2": (("InstanceId",), {"CPUUtilization": "Percent"}),
    "ECS": (
        ("ClusterName", "ServiceName"),
        {"CPUUtilization": "Percent", "MemoryUtilization": "Percent"},
    ),
    "RDS": (
        ("DBInstanceIdentifier",),
        {"CPUUtilization": "Percent", "FreeStorageSpace": "Bytes"},
    ),
}


def collect(client, authorized, resource, metric, end, window_minutes=60):
    """authorized maps application IDs to trusted (region, service, dimensions)."""
    if resource not in authorized:
        raise PermissionError("RESOURCE_DENIED")
    region, service, dims = authorized[resource]
    if client.meta.region_name != region:
        raise PermissionError("REGION_DENIED")
    keys, allowed = METRICS[service]
    if set(dims) != set(keys) or metric not in allowed or end.utcoffset() is None:
        raise ValueError("INVALID_REQUEST")
    unit = allowed[metric]
    start = end - timedelta(minutes=window_minutes)
    query = dict(
        Namespace="AWS/" + service,
        MetricName=metric,
        Dimensions=[dict(Name=k, Value=dims[k]) for k in keys],
    )
    spec = dict(Metric=query, Unit=unit, Period=300, Stat="Average")
    args = dict(
        StartTime=start,
        EndTime=end,
        ScanBy="TimestampDescending",
        MetricDataQueries=[dict(Id="m", MetricStat=spec, ReturnData=True)],
    )
    values = {}
    complete = True
    while True:
        result = client.get_metric_data(**args)
        for row in result["MetricDataResults"]:
            if row["Id"] != "m":
                continue
            complete &= row["StatusCode"] == "Complete"
            for ts, val in zip(row["Timestamps"], row["Values"], strict=True):
                if isfinite(val) and start <= ts < end:
                    values[ts] = val
        if not result.get("NextToken"):
            break
        args["NextToken"] = result["NextToken"]
    points = [dict(timestamp=t, value=values[t]) for t in sorted(values, reverse=True)]
    state = "unknown"
    if points and complete:
        state = (
            "delayed"
            if end - points[0]["timestamp"] > timedelta(minutes=10)
            else "current"
        )
    return dict(
        resource_id=resource,
        region=region,
        metric=metric,
        unit=unit,
        period=300,
        start=start,
        end=end,
        status=state,
        points=points,
        latest=points[0] if points else None,
    )
