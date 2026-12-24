import os

import psycopg
from botocore.exceptions import ClientError, ConnectionError, HTTPClientError
from worker.parser import PDFError


def limit():
    return max(1, int(os.getenv("WORKER_MAX_ATTEMPTS", "3")))


def classify(exc):
    if isinstance(exc, PDFError):
        return str(exc), False
    if isinstance(exc, ClientError):
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
        code = exc.response.get("Error", {}).get("Code")
        transient = status >= 500 or status in (408, 429) or code in (
            "Throttling", "ThrottlingException", "SlowDown", "ModelNotReadyException")
        return ("UPSTREAM_BUSY" if transient else "UPSTREAM_REJECTED"), transient
    if isinstance(exc, (ConnectionError, HTTPClientError, TimeoutError, psycopg.OperationalError)):
        return "TEMPORARY_IO", True
    if isinstance(exc, ValueError) and str(exc) in (
            "PDF_HASH_MISMATCH", "INVALID_VECTOR", "DIMENSION_MISMATCH", "INVALID_STORAGE_KEY"):
        return str(exc), False
    return "INDEX_ERROR", False
