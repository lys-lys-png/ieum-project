"""Read-only readiness check for the Option 5 Gateway database role."""
import json
import os

import psycopg

EXPECTED = {
    "sessions": {
        "id": "uuid", "owner_id": "text", "department": "text",
        "role_name": "text", "clearance": "text", "state": "text",
        "revision": "int8", "touched_at": "timestamptz",
    },
    "evidence": {
        "id": "uuid", "session_id": "uuid", "kind": "text", "payload": "jsonb",
        "selected": "bool", "expires_at": "timestamptz",
    },
}


def check(db) -> list[str]:
    issues = []
    if not db.execute("SELECT has_database_privilege(current_database(), 'CONNECT')").fetchone()[0]:
        issues.append("DATABASE_CONNECT")
    if not db.execute("SELECT to_regnamespace('ieum_chat') IS NOT NULL").fetchone()[0]:
        return issues + ["SCHEMA_MISSING"]
    if not db.execute("SELECT has_schema_privilege('ieum_chat', 'USAGE')").fetchone()[0]:
        issues.append("SCHEMA_USAGE")
    for table, columns in EXPECTED.items():
        qualified = f"ieum_chat.{table}"
        if not db.execute("SELECT to_regclass(%s) IS NOT NULL", (qualified,)).fetchone()[0]:
            issues.append(f"{table}:MISSING")
            continue
        actual = dict(db.execute(
            """SELECT column_name, udt_name FROM information_schema.columns
               WHERE table_schema='ieum_chat' AND table_name=%s AND is_nullable='NO'""",
            (table,),
        ).fetchall())
        for name, kind in columns.items():
            if actual.get(name) != kind:
                issues.append(f"{table}.{name}:TYPE_OR_NULLABILITY")
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            if not db.execute("SELECT has_table_privilege(%s, %s)",
                              (qualified, privilege)).fetchone()[0]:
                issues.append(f"{table}:{privilege}")
    return issues


if __name__ == "__main__":
    try:
        with psycopg.connect(os.environ["INTERNAL_DATABASE_URL"]) as db:
            db.execute("SET TRANSACTION READ ONLY")
            issues = check(db)
    except Exception:
        print(json.dumps({"ready": False, "issues": ["CHECK_UNAVAILABLE"]}))
        raise SystemExit(1) from None
    print(json.dumps({"ready": not issues, "issues": issues}))
    raise SystemExit(1 if issues else 0)
