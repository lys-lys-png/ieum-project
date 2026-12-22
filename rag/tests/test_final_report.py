import json
from pathlib import Path
from rag.scripts.generate_final_report import build_final_report


def test_build_final_report_renders_eval_and_load_tables(tmp_path: Path):
    eval_file = tmp_path / "last_result.json"
    eval_file.write_text(
        json.dumps(
            {
                "base_url": "http://localhost:8000",
                "total": 6,
                "passed": 6,
                "pass_rate_pct": 100.0,
                "p50_ms": 12.5,
                "p95_ms": 24.0,
                "details": [
                    {"id": "eval-01", "category": "rag_normal", "ok": True, "status": "ok", "latency_ms": 12.5}
                ],
            }
        ),
        encoding="utf-8",
    )

    csv_file = tmp_path / "results_stats.csv"
    csv_file.write_text(
        "Type,Name,Request Count,Failure Count,Median Response Time,Average Response Time,Min Response Time,Max Response Time,Average Content Size,Requests/s,Failures/s,50%,66%,75%,80%,90%,95%,98%,99%,99.9%,99.99%,100%\n"
        "POST,/chat[general:ok],30,0,15,16.2,10,35,200,2.0,0.0,15,17,19,20,25,30,33,35,35,35,35\n",
        encoding="utf-8",
    )

    out_file = tmp_path / "REPORT_FINAL.md"
    md = build_final_report(eval_path=eval_file, load_csv_path=csv_file, out_path=out_file)
    assert out_file.exists()
    assert "6/6 (100.0%)" in md
    assert "/chat[general:ok]" in md
