"""D/E가 실제로 받는 HTTP 요청."""

from hashlib import sha256

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from . import audit
from .policy import allowed
from .dlp import mask, protect_answer, sensitive
from .schemas import (
    Answer, ReferencedAnswer,
    DeletedDocument,
    Document,
    Registration,
    OpsSummary,
)
from .service_auth import DOCUMENT_AUDIENCE


class Downstream:
    def __init__(self, settings, services):
        self.cfg, self.services = settings, services

    def address(self, service, route):
        url = self.cfg.urls.get((service, route))
        if not url:
            raise HTTPException(503, service + "_ROUTE_UNAVAILABLE")
        return url

    def send(self, user, route, grade, service, method, path, model,
             headers=None, pdf_sha256=None, **options):
        if route == "external" and grade != "general":
            raise HTTPException(403, "ROUTE_DENIED")
        url = self.address(service, route)
        aud = "D" if service == "D" else DOCUMENT_AUDIENCE
        token = self.services.issue(user, route, grade, aud, pdf_sha256=pdf_sha256)
        try:
            with httpx.Client(
                timeout=self.cfg.timeout,
                trust_env=False,
                follow_redirects=False,
            ) as client:
                if service == "D":
                    audit.sent(route)
                reply = client.request(
                    method,
                    url + path,
                    headers={**(headers or {}), "Authorization": "Bearer " + token},
                    **options,
                )
        except httpx.TimeoutException:
            raise HTTPException(503, service + "_TIMEOUT") from None
        except httpx.HTTPError:
            raise HTTPException(503, service + "_UNAVAILABLE") from None
        try:
            data = reply.json()
        except (ValueError, RecursionError):
            data = None
        code = reply.status_code
        if service == "E" and method == "DELETE":
            if code == 204 and not reply.content:
                return DeletedDocument(document_id=path.rsplit("/", 1)[1], status="DELETED")
            if code in (405, 501):
                raise HTTPException(502, "DOCUMENT_DELETE_UNSUPPORTED")
            if code == 409:
                raise HTTPException(409, "DOCUMENT_CONFLICT")
        if code in (408, 504):
            raise HTTPException(503, service + "_TIMEOUT")
        if code == 401:
            raise HTTPException(502, service + "_SERVICE_AUTH_FAILED")
        if service == "D" and code == 413:
            error = data.get("error") if isinstance(data, dict) else None
            if (options.get("json", {}).get("reference_evidence")
                    or (isinstance(error, dict) and error.get("code") == "EVIDENCE_TOO_LARGE")
                    or (isinstance(data, dict) and data.get("detail") == "EVIDENCE_TOO_LARGE")):
                raise HTTPException(413, "EVIDENCE_TOO_LARGE")
            raise HTTPException(413, "D_REQUEST_TOO_LARGE")
        if code in (403, 404, 409, 413, 415, 422, 500, 503):
            detail = data.get("detail") if isinstance(data, dict) else None
            if service == "E" and isinstance(detail, str) and detail in {
                "FORBIDDEN", "JOB_NOT_FOUND", "DOCUMENT_NOT_FOUND", "KEY_CONFLICT",
                "PDF_TOO_LARGE", "PDF_REQUIRED", "INVALID_PDF", "INVALID_REQUEST",
                "AUTH_NOT_CONFIGURED", "STORAGE_UNAVAILABLE",
            }:
                raise HTTPException(code, detail)
            raise HTTPException(
                code,
                service
                + "_"
                + {
                    403: "DENIED",
                    404: "NOT_FOUND",
                    409: "KEY_CONFLICT", 413: "PDF_TOO_LARGE", 415: "PDF_REQUIRED",
                    422: "INVALID_REQUEST", 500: "INTERNAL_SERVER_ERROR",
                    503: "UNAVAILABLE",
                }[code],
            )
        if code != (202 if method == "POST" and service == "E" else 200):
            raise HTTPException(502, service + "_UNEXPECTED_STATUS")
        try:
            return model.model_validate(data)
        except ValidationError:
            raise HTTPException(502, service + "_INVALID_RESPONSE") from None

    def chat(self, user, route, grade, q, rid, references=None):
        if grade == "unclassified" or (
            grade == "confidential" and user.clearance != "confidential"
        ):
            raise HTTPException(403, "CLASSIFICATION_DENIED")
        if q.include_ops and (not allowed(user, "infra:read") or route != "external"):
            raise HTTPException(403, "OPS_NOT_ALLOWED")
        body = {
            "question": mask(q.question),
            "history": [mask(t) for t in q.history],
            "attachment": mask(q.attachment),
            "top_k": q.top_k, "include_ops": q.include_ops,
        }
        model = Answer
        if references:
            if route != "internal" or q.include_ops:
                raise HTTPException(403, "ROUTE_DENIED")
            body["reference_evidence"] = references
            model = ReferencedAnswer
        ans = self.send(user, route, grade, "D", "POST", "/chat", model,
                        headers={"X-Request-ID": rid}, json=body)
        if references:
            sent = {r["evidence_id"] for r in references}
            used = set(ans.reference_sources)
            if (used != sent or len(used) != len(ans.reference_sources)
                    or ans.request_id != rid):
                raise HTTPException(502, "D_INVALID_REFERENCES")
        if ans.ops_evidence and not q.include_ops:
            raise HTTPException(403, "OPS_NOT_ALLOWED")

        # 문서 출처 민감정보 검사 추가
        for source in ans.sources:
            if sensitive(source.doc_id) or sensitive(source.chunk_id):
                raise HTTPException(502, "D_UNSAFE_RESPONSE")

        try:
            # AI 응답 인증정보 검사 및 개인정보 마스킹
            ans.answer = protect_answer(
                ans.answer,
                ans.ops_evidence,
            )

            # AWS 운영 근거 허용 필드만 추출
            ans.ops_evidence = [
                OpsSummary.project(row).model_dump(
                    mode="json"
                )
                for row in ans.ops_evidence
            ]

        except (KeyError, ValueError, TypeError, OverflowError):
            raise HTTPException(
                502, "D_INVALID_RESPONSE"
            ) from None

        ans.request_id = rid
        return ans

    def register(self, user, route, grade, content, key):
        digest = sha256(content).hexdigest()
        if route == "external" and digest not in self.cfg.pdfs:
            raise HTTPException(403, "ROUTE_DENIED")
        return self.send(
            user, route, grade, "E", "POST", "/documents", Registration,
            headers={"Idempotency-Key": key} if key else {},
            pdf_sha256=digest,
            data={"external_approved": "true" if route == "external" else "false"},
            files={"file": ("document.pdf", content, "application/pdf")},
        )

    def lookup(self, user, route, grade, kind, uid):
        model = Registration if kind == "jobs" else Document
        return self.send(user, route, grade, "E", "GET", f"/{kind}/{uid}", model)

    def delete_document(self, user, route, grade, uid):
        return self.send(
            user, route, grade, "E", "DELETE", f"/documents/{uid}", DeletedDocument
        )
