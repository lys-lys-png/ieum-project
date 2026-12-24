import json
import os
import threading
import logging
from contextlib import contextmanager

import boto3
import psycopg


class Queue:
    def __init__(self):
        self.url = os.environ["SQS_QUEUE_URL"]
        self.client = boto3.client("sqs", region_name=os.environ["AWS_REGION"])

    def receive(self):
        result = self.client.receive_message(QueueUrl=self.url, WaitTimeSeconds=10,
                                             VisibilityTimeout=120, MaxNumberOfMessages=1)
        return next(iter(result.get("Messages", [])), None)

    def delete(self, receipt):
        self.client.delete_message(QueueUrl=self.url, ReceiptHandle=receipt)

    @contextmanager
    def visibility(self, receipt):
        stop = threading.Event()

        def extend():
            while not stop.wait(40):
                try:
                    self.client.change_message_visibility(QueueUrl=self.url, ReceiptHandle=receipt,
                                                          VisibilityTimeout=120)
                except Exception:
                    logging.warning("VISIBILITY_EXTENSION_FAILED")
        thread = threading.Thread(target=extend, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()


def dispatch(url, job=None):
    """Committed jobs form an outbox. A lost send response can produce a duplicate."""
    with psycopg.connect(url) as db:
        row = db.execute("""
            SELECT j.id,d.id,d.version FROM jobs j JOIN documents d ON j.document_id=d.id
            WHERE d.backend='s3' AND d.external_approved AND d.classification='GENERAL'
              AND j.status='PENDING' AND d.status='PENDING' AND j.document_version=d.version
              AND (j.dispatch_after IS NULL OR j.dispatch_after<=now()) AND j.dispatched_at IS NULL AND (%s::uuid IS NULL OR j.id=%s)
            ORDER BY j.created_at LIMIT 1 FOR UPDATE OF j SKIP LOCKED
        """, (job, job)).fetchone()
        if not row:
            return False
        body = dict(job_id=str(row[0]), document_id=str(row[1]), version=row[2])
        try:
            queue = Queue()
            queue.client.send_message(QueueUrl=queue.url, MessageBody=json.dumps(body))
        except Exception:
            db.execute("""UPDATE jobs SET dispatch_failures=dispatch_failures+1,
                          last_error='DISPATCH_FAILED',dispatch_after=now()+interval '5 seconds'
                          WHERE id=%s""", (row[0],))
            logging.warning("DISPATCH_PENDING job_id=%s", row[0])
            return False
        db.execute("UPDATE jobs SET dispatched_at=now(),status='QUEUED' WHERE id=%s", (row[0],))
    return True
