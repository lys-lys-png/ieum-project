from worker.retry import classify, limit


def failed(db, row, job, exc, automatic):
    code, transient = classify(exc)
    retry = automatic and transient and row["attempts"] < limit()
    delay = min(60, 2 ** min(6, row["attempts"])) if retry else None
    db.execute("""UPDATE jobs SET lease_id=NULL,lease_until=NULL,status=%s,last_error=%s,
                  retry_at=now()+%s::int * interval '1 second' WHERE id=%s""",
               ("QUEUED" if retry else "FAILED", code, delay, job))
    db.execute("UPDATE documents SET status=%s WHERE id=%s",
               ("PENDING" if retry else "FAILED", row["id"]))
