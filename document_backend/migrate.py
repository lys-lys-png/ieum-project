import os
from pathlib import Path
import psycopg


def migrate(url):
    with psycopg.connect(url) as db:
        db.execute("SELECT pg_advisory_xact_lock(121501)")
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(name text primary key)")
        for file in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            if not db.execute("SELECT 1 FROM schema_migrations WHERE name=%s", (file.name,)).fetchone():
                db.execute(file.read_text(encoding="utf8"))
                db.execute("INSERT INTO schema_migrations VALUES (%s)", (file.name,))


if __name__ == "__main__":
    migrate(os.environ["DATABASE_URL"])
