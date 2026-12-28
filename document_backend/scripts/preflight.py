"""Read-only deployment checks. Never print credentials or access document bodies."""
import os
from pathlib import Path

import psycopg

from adapters.storage.s3 import backend, open_store
from adapters.queue.sqs import Queue
from worker.embedding import E5, MODEL_ID
from worker.bedrock import Bedrock


def check(role):
    kind = os.environ["STORAGE_BACKEND"]
    backend()
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SET TRANSACTION READ ONLY")
        installed = {r[0] for r in db.execute("SELECT name FROM schema_migrations")}
        required = {p.name for p in (Path(__file__).parents[1]/"migrations").glob("*.sql")}
        if not required <= installed:
            raise ValueError("MIGRATION_REQUIRED")
        db.execute("SELECT vector_dims('[1]'::vector)")
        db.execute("SELECT attempts,lease_until,retry_at FROM jobs LIMIT 0")
        db.execute("SELECT storage_key,source_version FROM documents LIMIT 0")
    if role == "api" and (len(os.getenv("GATEWAY_SECRET", "")) < 32 or not os.getenv("DEPARTMENTS")):
        raise ValueError("API_AUTH_CONFIG")
    if kind == "local":
        if not Path(os.environ["STORAGE_DIR"]).is_dir():
            raise ValueError("STORAGE_DIR")
    else:
        store = open_store(kind)
        store.client.head_bucket(Bucket=store.bucket)
    if kind == "s3":
        queue = Queue()
        attrs = queue.client.get_queue_attributes(
            QueueUrl=queue.url, AttributeNames=["RedrivePolicy"]).get("Attributes", {})
        if not attrs.get("RedrivePolicy"):
            raise ValueError("DLQ_NOT_CONFIGURED")
    result = {"storage": kind, "queue": "sqs" if kind == "s3" else "postgresql"}
    if role == "worker":
        if kind == "s3":
            encoder = Bedrock()
            result.update(model=encoder.model, dimensions=encoder.dimensions, inference="not invoked")
        else:
            vector = E5(os.environ["E5_DIR"]).passage("Synthetic pipeline check")
            result.update(model=MODEL_ID, dimensions=len(vector))
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["api", "worker"])
    try:
        print(check(parser.parse_args().role))
    except Exception as exc:
        parser.exit(1, f"Check failed ({type(exc).__name__}). Check configuration and permissions.\n")
