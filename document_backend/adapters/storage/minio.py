import os
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from adapters.storage.s3 import Store


def minio():
    url = os.environ["MINIO_ENDPOINT"]
    endpoint = urlsplit(url)
    if not endpoint.hostname or endpoint.scheme not in ("http", "https") or endpoint.username:
        raise ValueError("INVALID_MINIO_ENDPOINT")
    if endpoint.scheme == "http" and os.getenv("MINIO_ALLOW_HTTP") != "1":
        raise ValueError("MINIO_TLS_REQUIRED")
    client = boto3.client("s3", endpoint_url=url, aws_access_key_id=os.environ["MINIO_ACCESS_KEY"],
                          aws_secret_access_key=os.environ["MINIO_SECRET_KEY"], region_name="us-east-1",
                          config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                                        request_checksum_calculation="when_required"))
    return Store(client, os.environ["MINIO_BUCKET"])
