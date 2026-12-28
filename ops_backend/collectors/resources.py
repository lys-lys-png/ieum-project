"""Only normalized fields may cross the API boundary."""


def pages(call, key, **kwargs):
    while True:
        response = call(**kwargs)
        yield from response.get(key, [])
        if not response.get("NextToken"):
            break
        kwargs["NextToken"] = response["NextToken"]


def ec2(client, dims):
    iid = dims["InstanceId"]
    args = dict(InstanceIds=[iid])
    item = next(
        (
            i
            for r in pages(client.describe_instances, "Reservations", **args)
            for i in r.get("Instances", [])
            if i["InstanceId"] == iid
        ),
        None,
    )
    if not item:
        return None
    row = next(
        (
            i
            for i in pages(
                client.describe_instance_status,
                "InstanceStatuses",
                IncludeAllInstances=True,
                **args,
            )
            if i["InstanceId"] == iid
        ),
        {},
    )
    return dict(
        state=item["State"]["Name"],
        checks={
            k: row.get(k + "Status", {}).get("Status", "unknown")
            for k in ("System", "Instance")
        },
    )


def ecs(client, dims):
    name = dims["ServiceName"]
    res = client.describe_services(cluster=dims["ClusterName"], services=[name])
    row = next((s for s in res["services"] if s["serviceName"] == name), None)
    if not row:
        return None
    return dict(
        state=row["status"],
        checks={k: row[k + "Count"] for k in ("desired", "running", "pending")},
    )


def rds(client, dims):
    name = dims["DBInstanceIdentifier"]
    response = client.describe_db_instances(**dims)
    for row in response["DBInstances"]:
        if row["DBInstanceIdentifier"] == name:
            children = row.get("ReadReplicaDBInstanceIdentifiers", [])
            role = (
                "replica"
                if row.get("ReadReplicaSourceDBInstanceIdentifier")
                else "source"
                if children
                else "unknown"
            )
            return dict(
                state=row["DBInstanceStatus"],
                checks=dict(role=role, replicas=len(children)),
            )
    return None


READERS = {"ec2": ec2, "ecs": ecs, "rds": rds}
SAMPLES = {
    "ec2": dict(state="running", checks=dict(System="ok", Instance="ok")),
    "ecs": dict(state="ACTIVE", checks=dict(desired=2, running=1, pending=1)),
    "rds": dict(state="available", checks=dict(role="unknown", replicas=0)),
}
