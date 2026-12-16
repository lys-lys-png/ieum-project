import csv
import json
from datetime import datetime
from pathlib import Path


def build_final_report(
    eval_path: Path = Path("eval/last_result.json"),
    load_csv_path: Path = Path("load/results_stats.csv"),
    out_path: Path = Path("REPORT_FINAL.md"),
) -> str:
    lines = [
        "# IEUM AI — Role D (AI · RAG) 최종 검증 리포트",
        "",
        f"- 생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## 1. 고정 평가 세트 결과 (`eval/run_eval.py`)",
    ]

    if eval_path.exists():
        ev = json.loads(eval_path.read_text(encoding="utf-8"))
        lines.extend([
            f"- 대상 서버: `{ev.get('base_url')}`",
            f"- 통과율: **{ev.get('passed')}/{ev.get('total')} ({ev.get('pass_rate_pct')}%)**",
            f"- 응답 지연: P50 **{ev.get('p50_ms')}ms**, P95 **{ev.get('p95_ms')}ms**",
            "",
            "| ID | 분류 | 결과 | 상태 | 지연(ms) |",
            "| :--- | :--- | :---: | :--- | ---: |",
        ])
        for d in ev.get("details", []):
            mark = "PASS" if d.get("ok") else "FAIL"
            lines.append(
                f"| {d.get('id')} | {d.get('category', '-')} | {mark} | {d.get('status', d.get('http_status'))} | {d.get('latency_ms')} |"
            )
    else:
        lines.append("- 아직 `eval/last_result.json`이 없습니다. (`python eval/run_eval.py` 실행 후 재생성)")

    lines.extend(["", "## 2. Locust 부하 테스트 결과 (`load/locust_rag.py`)"])
    if load_csv_path.exists():
        lines.extend([
            "| 엔드포인트 | 요청 수 | 실패 수 | 평균(ms) | P50(ms) | P95(ms) | RPS |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        with load_csv_path.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                lines.append(
                    f"| {row.get('Name')} | {row.get('Request Count')} | {row.get('Failure Count')} "
                    f"| {row.get('Average Response Time')} | {row.get('50%')} | {row.get('95%')} | {row.get('Requests/s')} |"
                )
    else:
        lines.append("- 아직 `load/results_stats.csv`가 없습니다. (`locust --csv=load/results` 실행 후 재생성)")

    content = "\n".join(lines) + "\n"
    out_path.write_text(content, encoding="utf-8")
    return content


if __name__ == "__main__":
    build_final_report()
    print("REPORT_FINAL.md 생성 완료!")
