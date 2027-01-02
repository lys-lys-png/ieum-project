"""Opt-in integration test against an empty, disposable PostgreSQL database."""
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from scripts.check_internal import check


@pytest.mark.skipif(
    not os.getenv("TEST_INTERNAL_DATABASE_URL"),
    reason="requires a disposable PostgreSQL database",
)
def test_option5_contract():
    sql = (Path(__file__).resolve().parents[1] / "internal_migrations" /
           "001_option5_chat.sql").read_text(encoding="utf-8")
    with psycopg.connect(os.environ["TEST_INTERNAL_DATABASE_URL"]) as db:
        # Refuse to touch an existing schema. All changes are rolled back.
        with db.transaction(force_rollback=True):
            assert db.execute("SELECT to_regnamespace('ieum_chat')").fetchone()[0] is None
            assert "SCHEMA_MISSING" in check(db)
            db.execute(sql)
            assert check(db) == []
            session, evidence = uuid4(), uuid4()
            db.execute(
                """INSERT INTO ieum_chat.sessions
                   (id, owner_id, department, role_name, clearance)
                   VALUES (%s, 'synthetic', 'test', 'test', 'test')""",
                (session,),
            )
            db.execute(
                """INSERT INTO ieum_chat.evidence(id, session_id, kind, payload)
                   VALUES (%s, %s, 'document', '{}'::jsonb)""",
                (evidence, session),
            )
            assert db.execute(
                """SELECT state, revision FROM ieum_chat.sessions WHERE id=%s""",
                (session,),
            ).fetchone() == ("GENERAL", 0)
            assert db.execute(
                """SELECT expires_at > clock_timestamp()
                   FROM ieum_chat.evidence WHERE id=%s""", (evidence,)
            ).fetchone()[0]
            with pytest.raises(psycopg.errors.CheckViolation):
                with db.transaction():
                    db.execute("UPDATE ieum_chat.sessions SET state='INVALID' WHERE id=%s", (session,))
            with pytest.raises(psycopg.errors.CheckViolation):
                with db.transaction():
                    db.execute("UPDATE ieum_chat.evidence SET kind='invalid' WHERE id=%s", (evidence,))
            db.execute("DELETE FROM ieum_chat.sessions WHERE id=%s", (session,))
            assert db.execute(
                "SELECT count(*) FROM ieum_chat.evidence WHERE id=%s", (evidence,)
            ).fetchone()[0] == 0
