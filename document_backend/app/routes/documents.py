import os
from uuid import UUID

import jwt
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.services.document_service import register
from app.services.deletion import remove

router = APIRouter()


def admin(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer(auto_error=False))):
    secret = os.getenv("GATEWAY_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "AUTH_NOT_CONFIGURED")
    if not auth:
        raise HTTPException(401, "TOKEN_REQUIRED")
    try:
        c = jwt.decode(auth.credentials, secret, algorithms=["HS256"], issuer="ieum-gateway",
                       audience="document-api", options={"require": ["sub", "exp", "iat"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "INVALID_TOKEN") from None
    if (c.get("role") != "admin" or not c["sub"] or not c.get("department")
            or c["department"] not in os.getenv("DEPARTMENTS", "").split(",")
            or c.get("classification") not in ("GENERAL", "CONFIDENTIAL", "UNCLASSIFIED")):
        raise HTTPException(403, "FORBIDDEN")
    return c


@router.post("/documents", status_code=202)
def upload(file: UploadFile, claims=Depends(admin),
           idempotency_key: str | None = Header(None, pattern=r"^[A-Za-z0-9._-]{1,128}$")):
    return register(file, claims, idempotency_key)


@router.get("/jobs/{job_id}")
def status(job_id: UUID, c=Depends(admin)):
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        row = db.execute("""
            SELECT j.document_id,j.status,j.attempts,j.last_error,j.document_version FROM jobs j JOIN documents d ON d.id=j.document_id
            WHERE j.id=%s AND j.requester=%s AND d.owner_id=j.requester
              AND d.department=%s AND d.classification=%s AND d.status <> 'DELETED'
        """, (job_id, c["sub"], c["department"], c["classification"])).fetchone()
    if not row:
        raise HTTPException(404, "JOB_NOT_FOUND")
    result = dict(document_id=row[0], job_id=job_id, status=row[1])
    if row[2] or row[3]:
        result.update(attempts=row[2], last_error=row[3], version=row[4])
    return result


@router.delete("/documents/{document_id}")
def delete_document(document_id: UUID, c=Depends(admin)):
    return remove(document_id, c)


@router.get("/documents/{document_id}")
def document_status(document_id: UUID, c=Depends(admin)):
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        row = db.execute("""
            SELECT id, version, status FROM documents
            WHERE id=%s AND owner_id=%s AND department=%s AND classification=%s
              AND status <> 'DELETED'
        """, (document_id, c["sub"], c["department"], c["classification"])).fetchone()
    if not row:
        raise HTTPException(404, "DOCUMENT_NOT_FOUND")
    return dict(document_id=row[0], version=row[1], status=row[2])
