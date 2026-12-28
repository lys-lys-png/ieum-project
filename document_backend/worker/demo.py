"""Reproducible synthetic fixture for D/E local integration. Use a dedicated DB."""
import os
from pathlib import Path
from uuid import UUID
import hashlib

import pymupdf
import psycopg
from worker.embedding import E5
from worker.indexer import index_job

DOC = UUID("70da9a9b-9732-45dd-98b7-c98b55dd1217")
JOB = UUID("286a5cac-e845-4adc-b225-8e3687611217")


def seed(url, root, encoder):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    key = f"{DOC}.pdf"
    with psycopg.connect(url) as db:
        exists = db.execute("SELECT owner_id FROM documents WHERE id=%s", (DOC,)).fetchone()
        if exists and exists[0] != "demo-e5":
            raise ValueError("DOCUMENT_COLLISION")
        if not exists:
            with pymupdf.open() as pdf:
                for text in ("회의실예약은총무팀에문의합니다", "연차휴가는사내포털에서신청합니다"):
                    pdf.new_page().insert_text((40, 60), text, fontname="korea")
                data = pdf.tobytes(no_new_id=True)
            path = root / key
            if path.exists() and path.read_bytes() != data:
                raise ValueError("FILE_COLLISION")
            if not path.exists():
                with path.open("xb") as out:
                    out.write(data)
            db.execute("""
                INSERT INTO documents(id,owner_id,department,classification,storage_key,size_bytes,sha256)
                VALUES (%s,'demo-e5','HR','GENERAL',%s,%s,%s)
            """, (DOC, key, len(data), hashlib.sha256(data).hexdigest()))
            db.execute("""
                INSERT INTO jobs(id,document_id,requester,idempotency_key)
                VALUES (%s,%s,'demo-e5','day4')
            """, (JOB, DOC))
    return index_job(url, JOB, encoder, root, expected_version=1)


if __name__ == "__main__":
    print(seed(os.environ["DEMO_DATABASE_URL"], os.getenv("STORAGE_DIR", "storage_data"),
               E5(os.environ["E5_DIR"])))
