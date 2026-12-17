import os
import uuid
from locust import HttpUser, between, task

ROUTE = os.getenv("TEST_ROUTE", "general")  # general | confidential
TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN", "")


class IeumRagUser(HttpUser):
    wait_time = between(1.0, 2.5)

    def _build_headers(self, req_id: str) -> dict[str, str]:
        if TOKEN:
            return {"Authorization": f"Bearer {TOKEN}", "X-Request-ID": req_id}
        return {
            "X-Request-ID": req_id,
            "x-dev-user": "load-tester",
            "x-dev-role": "employee",
            "x-dev-dept": "HR",
            "x-dev-clearance": "general",
        }

    @task(3)
    def ask_rag_normal(self):
        req_id = f"REQ-{uuid.uuid4().hex[:8]}"
        payload = {"question": "연차 휴가는 며칠인가요?", "history": [], "attachment": ""}
        with self.client.post(
            "/chat", json=payload, headers=self._build_headers(req_id), name=f"/chat[{ROUTE}:ok]", catch_response=True
        ) as res:
            if res.status_code != 200:
                res.failure(f"HTTP {res.status_code}")
            elif not res.json().get("sources"):
                res.failure("Expected non-empty sources")

    @task(1)
    def ask_rag_insufficient(self):
        req_id = f"REQ-{uuid.uuid4().hex[:8]}"
        payload = {"question": "오늘 구내식당 메뉴는 무엇인가요?", "history": [], "attachment": ""}
        with self.client.post(
            "/chat", json=payload, headers=self._build_headers(req_id), name=f"/chat[{ROUTE}:reject]", catch_response=True
        ) as res:
            if res.status_code != 200:
                res.failure(f"HTTP {res.status_code}")
            elif res.json().get("sources"):
                res.failure("Expected empty sources")
