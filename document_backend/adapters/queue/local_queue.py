from uuid import uuid4

import psycopg
from worker.retry import limit


def claim(url, kind, message=None):
    """Claim one job. During indexing the row lock also protects long jobs."""
    if (kind == "s3") != (message is not None):
        raise ValueError("INVALID_QUEUE")
    params = [kind]
    match = "AND true"
    if message is not None:
        match = """AND j.id=%s AND d.id=%s AND d.version=%s
                   AND d.external_approved AND d.classification='GENERAL'
                   AND j.dispatched_at IS NOT NULL"""
        params.extend([message["job_id"], message["document_id"], message["version"]])
    with psycopg.connect(url) as db:
        row = db.execute("""
            SELECT j.id,d.id,d.version,j.status,d.status,j.attempts FROM jobs j
            JOIN documents d ON j.document_id=d.id
            WHERE d.backend=%s AND (j.retry_at IS NULL OR j.retry_at<=now()) AND d.version=j.document_version AND d.status <> 'DELETED'
              AND (j.status IN ('PENDING','QUEUED')
                   OR (j.status='PROCESSING' AND j.lease_until < now())
                   OR (j.status='SUCCEEDED' AND d.status='READY' AND d.backend='s3'))
            """ + match + """
            ORDER BY j.created_at LIMIT 1 FOR UPDATE OF j,d SKIP LOCKED
        """, params).fetchone()
        if not row:
            return None
        job, doc, version, status, document_status, attempts = row
        if status == "SUCCEEDED":
            return job, version, None
        if document_status == "READY":
            raise ValueError("INCONSISTENT_STATUS")
        if attempts >= limit():
            db.execute("""UPDATE jobs SET status='FAILED',last_error='LEASE_EXHAUSTED',
                          lease_id=NULL,lease_until=NULL WHERE id=%s""", (job,))
            db.execute("UPDATE documents SET status='FAILED' WHERE id=%s", (doc,))
            return None
        token = uuid4()
        db.execute("""UPDATE jobs SET status='PROCESSING', lease_id=%s,
                      lease_until=now()+interval '2 minutes', attempts=attempts+1,retries=attempts,retry_at=NULL WHERE id=%s""",
                   (token, job))
        db.execute("UPDATE documents SET status='PROCESSING' WHERE id=%s", (doc,))
    return job, version, token
