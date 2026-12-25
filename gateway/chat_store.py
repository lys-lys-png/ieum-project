"""Internal-only storage. E owns schema migration. Never recreate a missing session."""

import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import required

IDLE = "interval '30 minutes'"
LOG = logging.getLogger("uvicorn.error")


class Store:
    def __init__(self):
        self.dsn = Path(required("CHAT_DSN_FILE")).read_text().strip()
        if not self.dsn:
            raise RuntimeError("CHAT_DSN_FILE is empty")
        self.limit = int(os.getenv("CHAT_REFERENCE_BYTES", "8192"))
        if not 256 <= self.limit <= 65536:
            raise ValueError("CHAT_REFERENCE_BYTES")
        enabled = os.getenv("CHAT_REFERENCES_ENABLED", "false").lower()
        if enabled not in ("true", "false"):
            raise ValueError("CHAT_REFERENCES_ENABLED")
        self.references = enabled == "true"
        self.resolve_path = os.getenv("CHAT_RESOLVE_PATH", "")
        if self.resolve_path:
            if not re.fullmatch(r"/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)+", self.resolve_path):
                raise ValueError("CHAT_RESOLVE_PATH")

    @contextmanager
    def transaction(self):
        try:
            with psycopg.connect(
                self.dsn,
                connect_timeout=3,
                row_factory=dict_row,
                options="-c lock_timeout=3000 -c statement_timeout=5000",
            ) as db:
                yield db
        except psycopg.Error:
            raise HTTPException(503, "CHAT_STORAGE_UNAVAILABLE") from None

    def ready(self):
        with self.transaction() as db:
            db.execute("""SELECT s.id, owner_id, department, role_name, clearance, state,
                          revision, touched_at, e.id, kind, payload, selected, expires_at
                          FROM ieum_chat.sessions s JOIN ieum_chat.evidence e ON e.session_id=s.id
                          LIMIT 0""")
            for table in ("sessions", "evidence"):
                for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    if not db.execute(
                        "SELECT has_table_privilege(%s,%s) AS ok", ("ieum_chat." + table, privilege)
                    ).fetchone()["ok"]:
                        raise HTTPException(503, "CHAT_STORAGE_UNAVAILABLE")

    def cleanup(self):
        with self.transaction() as db:
            db.execute(f"""DELETE FROM ieum_chat.sessions WHERE id IN
                (SELECT id FROM ieum_chat.sessions WHERE touched_at <= clock_timestamp() - {IDLE}
                 FOR UPDATE SKIP LOCKED)""")
            db.execute("""DELETE FROM ieum_chat.evidence WHERE expires_at <= clock_timestamp()""")

    @asynccontextmanager
    async def lifespan(self, app):
        async def sweep():
            while True:
                try:
                    await asyncio.to_thread(self.cleanup)
                except HTTPException:
                    LOG.error("chat_cleanup_unavailable")
                await asyncio.sleep(30)

        task = asyncio.create_task(sweep())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def invalidate(self, doc):
        with self.transaction() as db:
            db.execute(
                """DELETE FROM ieum_chat.evidence
                          WHERE kind='document' AND payload->>'doc_id'=%s""",
                (str(doc),),
            )


def create(db, user):
    return db.execute(
        """INSERT INTO ieum_chat.sessions
        (id,owner_id,department,role_name,clearance) VALUES (%s,%s,%s,%s,%s) RETURNING *""",
        (uuid4(), user.user_id, user.department, user.role, user.clearance),
    ).fetchone()


def lock(db, user, sid, revision=None):
    # Hold the row lock through dispatch. An in-flight general call must finish
    # before consent commits. Stale requests cannot switch the mode back.
    row = db.execute(
        f"""SELECT * FROM ieum_chat.sessions WHERE id=%s AND owner_id=%s
        AND touched_at > clock_timestamp() - {IDLE} FOR UPDATE""",
        (sid, user.user_id),
    ).fetchone()
    if not row or row["state"] == "CLOSED":
        raise HTTPException(404, "CHAT_NOT_FOUND")
    if (row["department"], row["role_name"], row["clearance"]) != (
        user.department,
        user.role,
        user.clearance,
    ):
        raise HTTPException(403, "CHAT_ACCESS_CHANGED")
    if revision is not None and revision != row["revision"]:
        raise HTTPException(409, "CHAT_STALE")
    return row


def advance(db, row, state):
    return db.execute(
        """UPDATE ieum_chat.sessions SET state=%s, revision=revision+1,
        touched_at=clock_timestamp() WHERE id=%s RETURNING *""",
        (state, row["id"]),
    ).fetchone()


def candidates(db, sid, user):
    rows = db.execute(
        """SELECT id, kind, payload, selected, expires_at FROM ieum_chat.evidence
        WHERE session_id=%s AND expires_at > clock_timestamp()
        ORDER BY expires_at, id""",
        (sid,),
    ).fetchall()
    return [r for r in rows if r["kind"] != "ops" or user.can_read_ops]


def offer(db, sid, kind, payload):
    db.execute(
        """INSERT INTO ieum_chat.evidence (id,session_id,kind,payload)
                  VALUES (%s,%s,%s,%s)""",
        (uuid4(), sid, kind, Jsonb(payload)),
    )


def select(db, sid, eid, payload):
    result = db.execute(
        """UPDATE ieum_chat.evidence SET selected=true,payload=%s
        WHERE session_id=%s AND id=%s AND expires_at > clock_timestamp() AND NOT selected""",
        (Jsonb(payload), sid, eid),
    )
    if not result.rowcount:
        raise HTTPException(409, "EVIDENCE_UNAVAILABLE")
