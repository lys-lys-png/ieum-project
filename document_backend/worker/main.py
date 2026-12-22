import json
import logging
import os
import sys
import time

from adapters.queue.local_queue import claim
from adapters.queue.sqs import Queue, dispatch
from adapters.storage.s3 import backend
from worker.bedrock import Bedrock
from worker.embedding import E5
from worker.indexer import index_job


def consume(url, encoder, queue=None):
    kind = backend()
    if (kind == "s3") != isinstance(encoder, Bedrock):
        raise ValueError("BACKEND_MISMATCH")

    def process(message=None):
        task = claim(url, kind, message)
        if not task:
            return False
        job, version, token = task
        if token:
            index_job(url, job, encoder, os.getenv("STORAGE_DIR", "storage_data"),
                      expected_version=version, lease=token)
        return True

    if kind != "s3":
        return process()
    received = queue.receive()
    if not received:
        return False
    receipt = received["ReceiptHandle"]
    with queue.visibility(receipt):
        done = process(json.loads(received["Body"]))
    if done:
        queue.delete(receipt)
    return done


def main():
    url = os.environ["DATABASE_URL"]
    cloud = backend() == "s3"
    relay = sys.argv[1:] == ["--dispatch"]
    if relay and not cloud:
        raise ValueError("S3_ONLY")
    if not relay:
        encoder = Bedrock() if cloud else E5(os.environ["E5_DIR"])
        queue = Queue() if cloud else None
    while True:
        try:
            if not (dispatch(url) if relay else consume(url, encoder, queue)):
                time.sleep(1)
        except Exception as exc:
            logging.error("WORKER_ERROR %s", type(exc).__name__)
            time.sleep(3)


if __name__ == "__main__":
    main()
