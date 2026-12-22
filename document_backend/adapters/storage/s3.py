import os
from uuid import UUID

import boto3


def backend():
    name = os.getenv("STORAGE_BACKEND", "local")
    if name not in ("local", "minio", "s3"):
        raise ValueError("INVALID_BACKEND")
    return name


def object_key(kind, doc, version, classification):
    doc = UUID(str(doc))
    if kind == "local":
        return f"{doc}.pdf"
    if classification not in ("GENERAL", "CONFIDENTIAL", "UNCLASSIFIED") or version < 1:
        raise ValueError("INVALID_METADATA")
    if kind == "s3" and classification != "GENERAL":
        raise ValueError("PRIVATE_ONLY")
    return f"{kind}/{classification.lower()}/{doc}/v{version}.pdf"


class Store:
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    def put(self, key, data, digest):
        result = self.client.put_object(Bucket=self.bucket, Key=key, Body=data,
                                        ContentType="application/pdf", Metadata={"sha256": digest})
        return result.get("VersionId")

    def args(self, key, version):
        args = dict(Bucket=self.bucket, Key=key)
        if version:
            args["VersionId"] = version
        return args

    def get(self, key, version, size):
        body = self.client.get_object(**self.args(key, version))["Body"]
        try:
            return body.read(size + 1)
        finally:
            body.close()

    def delete(self, key, version):
        self.client.delete_object(**self.args(key, version))


def open_store(kind):
    if kind == "minio":
        from adapters.storage.minio import minio
        return minio()
    if kind != "s3":
        raise ValueError("INVALID_BACKEND")
    return Store(boto3.client("s3", region_name=os.environ["AWS_REGION"]), os.environ["S3_BUCKET"])
