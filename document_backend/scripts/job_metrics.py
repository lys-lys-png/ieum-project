"""Render a bounded, DB-backed Prometheus snapshot for local scraping."""
import argparse
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import psycopg


def snapshot(url: str) -> str:
    with psycopg.connect(url) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        counts = dict(db.execute("SELECT status, count(*) FROM jobs GROUP BY status").fetchall())
        retries, seconds, attempts = db.execute("""
            SELECT coalesce(sum(greatest(attempts - 1, 0)), 0),
                   coalesce(sum(processing_seconds), 0),
                   coalesce(sum(measured_attempts), 0)
            FROM jobs
        """).fetchone()
    lines = ["# TYPE document_jobs gauge"]
    for status in ("PENDING", "QUEUED", "PROCESSING", "SUCCEEDED", "FAILED"):
        lines.append(f'document_jobs{{status="{status}"}} {counts.get(status, 0)}')
    lines.extend([
        "# TYPE document_jobs_waiting gauge",
        f"document_jobs_waiting {counts.get('PENDING', 0) + counts.get('QUEUED', 0)}",
        "# TYPE document_job_retries gauge",
        f"document_job_retries {int(retries)}",
        "# TYPE document_processing_seconds gauge",
        f"document_processing_seconds {float(seconds):.6f}",
        "# TYPE document_measured_attempts gauge",
        f"document_measured_attempts {int(attempts)}",
    ])
    return "\n".join(lines) + "\n"


def serve(url: str, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/metrics":
                self.send_error(404)
                return
            try:
                body = snapshot(url).encode("utf-8")
            except Exception:
                self.send_error(503, "Metrics unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=9108)
    args = parser.parse_args()
    url = os.environ["DATABASE_URL"]
    if args.serve:
        serve(url, args.port)
    else:
        print(snapshot(url), end="")
