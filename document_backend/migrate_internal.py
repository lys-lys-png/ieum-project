"""Apply Option 5 chat migrations only to the explicitly selected internal DB."""
import os
from pathlib import Path

import psycopg


def migrate(url: str) -> None:
    if not url:
        raise ValueError("INTERNAL_DATABASE_URL is required")
    with psycopg.connect(url) as db:
        db.execute("SELECT pg_advisory_xact_lock(121502)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS public.ieum_internal_migrations (
                name text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
            )
        """)
        for file in sorted(Path(__file__).with_name("internal_migrations").glob("*.sql")):
            if not db.execute(
                "SELECT 1 FROM public.ieum_internal_migrations WHERE name = %s",
                (file.name,),
            ).fetchone():
                db.execute(file.read_text(encoding="utf-8"))
                db.execute(
                    "INSERT INTO public.ieum_internal_migrations(name) VALUES (%s)",
                    (file.name,),
                )


if __name__ == "__main__":
    migrate(os.environ["INTERNAL_DATABASE_URL"])
