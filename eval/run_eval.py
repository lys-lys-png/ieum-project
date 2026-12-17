import json
import os
import statistics
import sys
import time
from pathlib import Path
import httpx

BASE_URL = os.getenv("RAG_BASE_URL", "http://localhost:8000").rstrip("/")
TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN", "")
DATASET_PATH = Path(os.getenv("EVAL_DATASET_PATH", "eval/dataset.json"))
RESULT_PATH = Path(os.getenv("EVAL_RESULT_PATH", "eval/last_result.json"))


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def main() -> int:
    with DATASET_PATH.open("r", encoding="utf-8") as f:
        cases = json.load(f)

    passed = 0
    latencies_ms: list[float] = []
    details = []

    with httpx.Client(timeout=20.0) as client:
        for c in cases:
            t0 = time.perf_counter()
            clearance = "confidential" if "CONFIDENTIAL" in c["classifications"].upper() else "general"
            headers = (
                {"Authorization": f"Bearer {TOKEN}", "X-Request-ID": c["id"]}
                if TOKEN
                else {
                    "X-Request-ID": c["id"],
                    "x-dev-user": "eval-runner",
                    "x-dev-role": c["role"].lower(),
                    "x-dev-dept": c["department"],
                    "x-dev-clearance": clearance,
                }
            )
            payload = {
                "question": c["question"],
                "history": [],
                "attachment": "",
                "include_ops": c["include_ops"],
            }
            resp = client.post(f"{BASE_URL}/chat", json=payload, headers=headers)
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            latencies_ms.append(elapsed_ms)

            if resp.status_code != 200:
                print(f"[FAIL] {c['id']} ({elapsed_ms}ms) | HTTP {resp.status_code}: {resp.text[:120]}")
                details.append({"id": c["id"], "ok": False, "http_status": resp.status_code, "latency_ms": elapsed_ms})
                continue

            body = resp.json()
            doc_ids = [src["doc_id"] for src in body.get("sources", [])]
            expected_has_doc = c["expected_status"] == "ok"
            status_ok = (len(doc_ids) > 0) if expected_has_doc else (len(doc_ids) == 0)
            doc_ok = (c["expected_doc_id"] is None and len(doc_ids) == 0) or (c["expected_doc_id"] in doc_ids)
            forbidden = set(c.get("forbidden_doc_ids", []))
            leak_free = forbidden.isdisjoint(doc_ids)

            ok = status_ok and doc_ok and leak_free
            passed += int(ok)
            mark = "PASS" if ok else "FAIL"
            print(f"[{mark}] {c['id']} ({elapsed_ms}ms) | {c['desc']} -> sources={doc_ids}")
            details.append({
                "id": c["id"],
                "category": c.get("category"),
                "ok": ok,
                "status": "ok" if doc_ids else "insufficient_evidence",
                "docs": doc_ids,
                "leak_free": leak_free,
                "latency_ms": elapsed_ms,
            })

    summary = {
        "base_url": BASE_URL,
        "total": len(cases),
        "passed": passed,
        "pass_rate_pct": round(passed / len(cases) * 100, 1) if cases else 0.0,
        "p50_ms": round(statistics.median(latencies_ms), 1) if latencies_ms else 0.0,
        "p95_ms": round(percentile(latencies_ms, 95), 1) if latencies_ms else 0.0,
        "details": details,
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        f"\n=== 평가 결과: {passed}/{len(cases)} 통과 ({summary['pass_rate_pct']}%) | "
        f"P50={summary['p50_ms']}ms, P95={summary['p95_ms']}ms ==="
    )
    print(f"리포트 저장: {RESULT_PATH}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
