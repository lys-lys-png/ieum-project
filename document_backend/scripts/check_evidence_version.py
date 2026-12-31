"""Read-only document consistency check for DR evidence review."""
import argparse
import json
import os
from uuid import UUID

import psycopg


def check(url: str, document: UUID, version: int) -> dict:
    with psycopg.connect(url) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        row = db.execute(
            """SELECT status, version, model_id, dimensions FROM documents
               WHERE id=%s""", (document,)
        ).fetchone()
        if not row:
            return {"valid": False, "reason": "DOCUMENT_MISSING"}
        status, current, model, dimensions = row
        if status != "READY" or current != version or not model or not dimensions:
            return {"valid": False, "reason": "DOCUMENT_NOT_CURRENT_READY"}
        total, distinct, invalid = db.execute(
            """SELECT count(*), count(DISTINCT chunk_index),
                      count(*) FILTER (WHERE model_id <> %s OR dimensions <> %s
                                       OR vector_dims(embedding) <> %s)
               FROM chunks WHERE document_id=%s AND version=%s""",
            (model, dimensions, dimensions, document, version),
        ).fetchone()
        valid = total > 0 and total == distinct and invalid == 0
        return {"valid": valid, "chunks": total,
                "reason": "OK" if valid else "CHUNK_MISMATCH"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--document", required=True, type=UUID)
    parser.add_argument("--version", required=True, type=int)
    args = parser.parse_args()
    try:
        result = check(os.environ["DATABASE_URL"], args.document, args.version)
    except Exception:
        print('{"valid": false, "reason": "CHECK_UNAVAILABLE"}')
        raise SystemExit(1) from None
    print(json.dumps(result))
    raise SystemExit(0 if result["valid"] else 1)
