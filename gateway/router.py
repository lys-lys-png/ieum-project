"""D/E가 실제로 받는 HTTP 요청."""

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from .dlp import mask
from .schemas import Answer, Progress, Registration


class Downstream:
    def __init__(self, settings, services):
        self.cfg, self.services = settings, services

    def address(self, service, route):
        url = self.cfg.urls.get((service, route))
        if not url:
            raise HTTPException(503, service + "_ROUTE_UNAVAILABLE")
        return url

    def send(self, user, route, grade, service, method, path, model, **options):
        if route == "external" and grade != "general":
            raise HTTPException(403, "ROUTE_DENIED")
        url = self.address(service, route)
        aud = "D" if service == "D" else self.cfg.e_aud
        token = self.services.issue(user, route, grade, aud)
        try:
            with httpx.Client(
                timeout=self.cfg.timeout,
                trust_env=False,
                follow_redirects=False,
            ) as client:
                reply = client.request(
                    method,
                    url + path,
                    headers={"Authorization": "Bearer " + token},
                    **options,
                )
        except httpx.HTTPError:
            raise HTTPException(503, service + "_UNAVAILABLE") from None
        try:
            data = reply.json()
        except (ValueError, RecursionError):
            data = None
        code = reply.status_code
        if code == 401:
            raise HTTPException(502, service + "_SERVICE_AUTH_FAILED")
        if code in (403, 404, 422, 503):
            raise HTTPException(
                code,
                service
                + "_"
                + {
                    403: "DENIED",
                    404: "NOT_FOUND",
                    422: "INVALID_REQUEST",
                    503: "UNAVAILABLE",
                }[code],
            )
        if code != (202 if model is Registration else 200):
            raise HTTPException(502, service + "_UNEXPECTED_STATUS")
        try:
            return model.model_validate(data)
        except ValidationError:
            raise HTTPException(502, service + "_INVALID_RESPONSE") from None

    def chat(self, user, route, grade, q):
        body = {
            "question": mask(q.question),
            "history": [mask(t) for t in q.history],
            "attachment": mask(q.attachment),
        }
        ans = self.send(user, route, grade, "D", "POST", "/chat", Answer, json=body)
        # D가 거부해야 하는 요청에 잘못 200을 반환해도 사용자에게 전달하지 않는다.
        if (
            grade == "unclassified"
            or grade == "confidential"
            and user.clearance != "confidential"
        ):
            raise HTTPException(403, "RESPONSE_DENIED")
        if ans.ops_evidence:
            raise HTTPException(403, "OPS_NOT_ALLOWED")
        ans.answer = mask(ans.answer)
        return ans

    def register(self, user, route, grade, content):
        return self.send(
            user,
            route,
            grade,
            "E",
            "POST",
            "/documents",
            Registration,
            data={"department": user.department, "classification": grade},
            files={"file": ("document.pdf", content, "application/pdf")},
        )

    def status(self, user, route, grade, job):
        return self.send(user, route, grade, "E", "GET", "/jobs/" + job, Progress)
