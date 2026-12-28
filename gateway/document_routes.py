"""Keep the original E target and registration scope across restarts."""
import sqlite3
import time
from contextlib import closing, contextmanager
from hashlib import sha256
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse

from .dlp import PDF_LIMIT, inspect_pdf, scan_pdf
from .policy import allowed, manage, pdf_route
from .schemas import (
    DeletedDocument, Document, DocumentPage, RegisteredDocument, Registration, UploadReceipt, User,
)


@contextmanager
def database(path):
    if not path:
        raise HTTPException(503, "DOCUMENT_STATE_UNAVAILABLE")
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS registrations (
                job TEXT PRIMARY KEY, doc TEXT NOT NULL, owner TEXT NOT NULL,
                dept TEXT NOT NULL, grade TEXT NOT NULL, route TEXT NOT NULL,
                endpoint TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS docs ON registrations(doc)")
            yield db
    except sqlite3.Error:
        raise HTTPException(503, "DOCUMENT_STATE_UNAVAILABLE") from None


REVIEW_AUDIENCE = "ieum:pdf-review"


def review_claims(key, ticket, binding):
    """An upload decision cannot be transferred between files, users or attempts."""
    try:
        claims = jwt.decode(
            ticket, key.public_key(), algorithms=["RS256"],
            audience=REVIEW_AUDIENCE, issuer=REVIEW_AUDIENCE,
            options={"require": ["exp", "sub", "iat", "jti", "kind"]},
        )
    except (jwt.PyJWTError, ValueError, TypeError):
        raise HTTPException(409, "PDF_REVIEW_EXPIRED") from None
    if any(claims.get(k) != v for k, v in binding.items()):
        raise HTTPException(409, "PDF_REVIEW_EXPIRED")
    return claims


def request_review(key, binding, report, can_secret):
    now = int(time.time())
    ticket = jwt.encode(
        {**binding, "iss": REVIEW_AUDIENCE, "aud": REVIEW_AUDIENCE, "kind": report["kind"],
         "iat": now, "exp": now + 300, "jti": uuid4().hex},
        key, algorithm="RS256",
    )
    return JSONResponse(status_code=409, content={
        "code": "CONFIRM_REQUIRED", "type": report["kind"],
        "phone_count": report.get("phones", 0), "email_count": report.get("emails", 0),
        "can_confidential": can_secret, "confirmation": ticket,
    })


def register_document_routes(app, current, api, settings, store=None):
    def endpoint_id(route):
        return sha256(api.address("E", route).encode()).hexdigest()

    @app.post("/documents", status_code=202)
    def upload(
        file: UploadFile,
        u: Annotated[User, Depends(current)],
        department: Annotated[str | None, Form()] = None,
        classification: Annotated[str, Form()] = "unclassified",
        action: Annotated[str | None, Form()] = None,
        confirmation: Annotated[str | None, Form(max_length=4096)] = None,
        idempotency_key: Annotated[str | None, Header(
            pattern=r"^[a-zA-Z0-9._-]{1,128}$"
        )] = None,
    ) -> UploadReceipt:
        dept = u.department if department is None else department
        grade = classification.lower()
        manage(u, dept, grade, "document:upload")
        if file.content_type != "application/pdf":
            raise HTTPException(415, "PDF_REQUIRED")
        raw = file.file.read(PDF_LIMIT + 1)
        if (action or confirmation) and (
            grade != "general" or action not in ("confidential", "redact") or not confirmation
        ):
            raise HTTPException(422, "INVALID_PDF_DECISION")

        if grade != "general":
            # 미분류 및 명시적 기밀 등록은 기존 처리 경로 유지
            restricted = inspect_pdf(raw)
        else:
            can_secret = allowed(u, "document:read_confidential")
            binding = {
                "sub": u.user_id, "dept": dept, "clearance": u.clearance,
                "digest": sha256(raw).hexdigest(), "key": idempotency_key, "grade": grade,
            }
            if action:
                claims = review_claims(api.services.key, confirmation, binding)
                if action == "redact" and claims["kind"] != "contacts":
                    raise HTTPException(403, "DENIED")
                if action == "confidential" and not can_secret:
                    raise HTTPException(403, "DENIED")
                idempotency_key = idempotency_key or claims["jti"]

            # 확정 요청도 원본 전체를 다시 검사한다. 마스킹은 격리된 작업자에서만 수행한다.
            report, output = scan_pdf(raw, "redact" if action == "redact" else "review")
            if action:
                if report["kind"] != claims["kind"]:
                    raise HTTPException(409, "PDF_REVIEW_EXPIRED")
                if action == "redact":
                    raw = output
                else:
                    grade = "confidential"
            elif report["kind"] != "clear":
                # E 호출 및 등록 기록 생성 전 확인 단계
                return request_review(api.services.key, binding, report, can_secret)
            restricted = grade == "confidential"

        # 최종 바이트로 기존 권한 검사, 승인 해시 대조와 E 요청 서명 수행
        route, grade = pdf_route(u, dept, grade, raw, restricted, settings)
        target = endpoint_id(route)
        with database(settings.document_db) as db:
            reg = api.register(u, route, grade, raw, idempotency_key)
            record = (str(reg.job_id), str(reg.document_id), u.user_id,
                      dept, grade, route, target)
            db.execute("INSERT OR IGNORE INTO registrations VALUES (?,?,?,?,?,?,?)", record)
            saved = db.execute("SELECT * FROM registrations WHERE job=?", record[:1]).fetchone()
            if saved != record:
                raise HTTPException(502, "E_ID_MISMATCH")
        return UploadReceipt(
            **reg.model_dump(), classification=grade, external_approved=route == "external"
        )

    def resolve(u, kind, uid, permission):
        if not allowed(u, permission):
            raise HTTPException(403, "DENIED")
        column = "job" if kind == "jobs" else "doc"
        with database(settings.document_db) as db:
            row = db.execute(
                f"SELECT doc, grade, route, endpoint FROM registrations WHERE {column}=? "
                "AND owner=? AND dept=? ORDER BY rowid DESC LIMIT 1",
                (str(uid), u.user_id, u.department),
            ).fetchone()
        if not row:
            raise HTTPException(404, "NOT_FOUND")
        doc, grade, route, target = row
        manage(u, u.department, grade, permission)
        if route not in ("internal", "external") or (route == "external" and grade != "general"):
            raise HTTPException(503, "JOB_TARGET_CHANGED")
        if endpoint_id(route) != target:
            raise HTTPException(503, "JOB_TARGET_CHANGED")
        return doc, grade, route, target

    def lookup(u, kind, uid):
        doc, grade, route, _ = resolve(u, kind, uid, "document:status")
        result = api.lookup(u, route, grade, kind, uid)
        if str(result.document_id) != doc or (kind == "jobs" and result.job_id != uid):
            raise HTTPException(502, "E_ID_MISMATCH")
        return result

    @app.get("/documents")
    def registrations(
        u: Annotated[User, Depends(current)],
        offset: Annotated[int, Query(ge=0, le=2147483647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> DocumentPage:
        # Only registrations owned by this caller. Fetch live detail from E on selection.
        if not allowed(u, "document:list"):
            raise HTTPException(403, "DENIED")
        with database(settings.document_db) as db:
            rows = db.execute("""
                SELECT doc, grade FROM registrations
                WHERE rowid IN (
                    SELECT MAX(rowid) FROM registrations
                    WHERE owner=? AND dept=? GROUP BY doc
                )
                AND (grade IN ('general','unclassified') OR
                     (grade='confidential' AND ?))
                ORDER BY rowid DESC LIMIT ? OFFSET ?
            """, (u.user_id, u.department, allowed(u, "document:read_confidential"),
                  limit + 1, offset)).fetchall()
        items = []
        for doc, grade in rows[:limit]:
            manage(u, u.department, grade, "document:list")
            items.append(RegisteredDocument(document_id=doc, classification=grade))
        return DocumentPage(items=items, has_more=len(rows) > limit)

    @app.delete("/documents/{document_id}")
    def delete_document(
        document_id: UUID, u: Annotated[User, Depends(current)],
    ) -> DeletedDocument:
        doc, grade, route, target = resolve(u, "documents", document_id, "document:delete")
        if store:
            # Revoke locally before issuing a deletion, including ambiguous timeouts.
            store.invalidate(document_id)
        result = api.delete_document(u, route, grade, document_id)
        if result.document_id != document_id or result.status != "DELETED":
            raise HTTPException(502, "E_ID_MISMATCH")
        # E owns the original and index. Only clear this registration after confirmation.
        with database(settings.document_db) as db:
            db.execute("""
                DELETE FROM registrations
                WHERE owner=? AND dept=? AND doc=? AND grade=? AND route=? AND endpoint=?
            """, (u.user_id, u.department, doc, grade, route, target))
        return result

    @app.get("/jobs/{job_id}")
    def status(job_id: UUID, u: Annotated[User, Depends(current)]) -> Registration:
        return lookup(u, "jobs", job_id)

    @app.get("/documents/{document_id}")
    def document(document_id: UUID, u: Annotated[User, Depends(current)]) -> Document:
        return lookup(u, "documents", document_id)
