"""Opt-in real-process crash recovery test using a disposable database schema."""
import os
import subprocess
import sys
import time

import psycopg
import pytest

from tests.test_api import setup
from tests.test_process_document import register
from tests.test_worker import pdf


@pytest.mark.skipif(
    os.getenv("RUN_WORKER_CRASH_TEST") != "1" or not os.getenv("E5_DIR"),
    reason="requires explicit RUN_WORKER_CRASH_TEST=1 and CPU E5",
)
def test_worker_kill_and_recover(setup, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    url = os.environ["DATABASE_URL"]
    data = pdf("Synthetic meeting room booking", "Synthetic leave policy")
    recovered_doc, recovered_job = register(monkeypatch, data)
    env = os.environ.copy()
    children = []

    def start(args):
        child = subprocess.Popen(
            [sys.executable, *args], env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        children.append(child)
        return child

    def wait_for(job, expected, child, timeout):
        deadline = time.monotonic() + timeout
        with psycopg.connect(url, autocommit=True) as db:
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    pytest.fail("worker exited before expected state")
                row = db.execute("SELECT status FROM jobs WHERE id=%s", (job,)).fetchone()
                if row and row[0] == expected:
                    return
                time.sleep(0.25)
        pytest.fail("worker did not reach expected state before timeout")

    def chunks(doc):
        with psycopg.connect(url) as db:
            return db.execute(
                """SELECT chunk_index, page, content, model_id, dimensions, embedding::text
                   FROM chunks WHERE document_id=%s ORDER BY chunk_index""", (doc,)
            ).fetchall()

    try:
        # Instrument only the first test process after the real claim commits.
        # Its lease is never edited. The replacement uses the unmodified entry point.
        first = start(["-c", "import time, worker.main as m; "
                       "m.index_job=lambda *a, **k: time.sleep(300); m.main()"])
        wait_for(recovered_job, "PROCESSING", first, 120)
        first.kill()
        first.wait(timeout=15)
        killed_at = time.monotonic()
        replacement = start(["-m", "worker.main"])
        wait_for(recovered_job, "SUCCEEDED", replacement, 240)
        recovery_seconds = time.monotonic() - killed_at
        normal_doc, normal_job = register(monkeypatch, data)
        wait_for(normal_job, "SUCCEEDED", replacement, 120)
        with psycopg.connect(url) as db:
            status, attempts = db.execute(
                """SELECT d.status, j.attempts FROM documents d JOIN jobs j
                   ON j.document_id=d.id WHERE j.id=%s""", (recovered_job,)
            ).fetchone()
            normal_status, normal_attempts = db.execute(
                """SELECT d.status, j.attempts FROM documents d JOIN jobs j
                   ON j.document_id=d.id WHERE j.id=%s""", (normal_job,)
            ).fetchone()
        recovered, normal = chunks(recovered_doc), chunks(normal_doc)
        assert status == normal_status == "READY"
        assert attempts == 2 and normal_attempts == 1
        assert recovered and recovered == normal
        assert len({row[0] for row in recovered}) == len(recovered)
        print(f"recovery_seconds={recovery_seconds:.2f} attempts={attempts} "
              f"normal_attempts={normal_attempts} document=READY job=SUCCEEDED "
              f"chunks={len(recovered)} duplicates=0 vectors_match=true")
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=15)
