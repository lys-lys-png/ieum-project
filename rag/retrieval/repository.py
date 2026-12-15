from contextlib import contextmanager
from typing import List, Dict, Any, Optional
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool
from rag.config import settings


class VectorRepository:
    def __init__(self, dsn: str = settings.DATABASE_URL):
        self.dsn = dsn
        self._pool: Optional[ThreadedConnectionPool] = None

    def _get_pool(self) -> ThreadedConnectionPool:
        if self._pool is None:
            self._pool = ThreadedConnectionPool(
                minconn=settings.DB_POOL_MIN,
                maxconn=settings.DB_POOL_MAX,
                dsn=self.dsn,
            )
        return self._pool

    def close(self) -> None:
        if self._pool is not None:
            self._pool.closeall()
            self._pool = None

    @contextmanager
    def _connection(self):
        pool = self._get_pool()
        conn = pool.getconn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            pool.putconn(conn)

    def check_connection(self) -> bool:
        try:
            with self._connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
            return True
        except Exception:
            return False

    def verify_embedding_contract(self, expected_model_id: str, expected_dim: int) -> None:
        """기동 시 DB의 모든 READY 활성 벡터 모델 ID·차원이 설정과 일치하는지 검사 (Fail-Fast)"""
        sql = """
            SELECT DISTINCT c.embedding_model_id, vector_dims(c.embedding) AS dim
            FROM chunks c
            JOIN documents d ON c.document_id = d.id AND c.version = d.version
            WHERE d.status = 'READY' AND d.active_version = TRUE;
        """
        with self._connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql)
                rows = cur.fetchall()
                if not rows:
                    return
                mismatches = [
                    (r["embedding_model_id"], int(r["dim"]))
                    for r in rows
                    if r["embedding_model_id"] != expected_model_id or int(r["dim"]) != expected_dim
                ]
                if mismatches:
                    raise RuntimeError(
                        f"Embedding contract mismatch! DB_mismatches={mismatches} "
                        f"vs Config=({expected_model_id}, {expected_dim})"
                    )

    def search_chunks(
        self,
        query_embedding: List[float],
        department: str,
        is_admin: bool,
        allowed_classifications: List[str],
        embedding_model_id: str,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        vector_str = "[" + ",".join(str(x) for x in query_embedding) + "]"
        sql = """
            SELECT
                c.id AS chunk_id,
                c.document_id AS doc_id,
                c.version,
                c.page,
                c.content,
                1 - (c.embedding <=> %s::vector) AS similarity
            FROM chunks c
            JOIN documents d
              ON c.document_id = d.id AND c.version = d.version
            WHERE d.status = 'READY'
              AND d.active_version = TRUE
              AND (d.department = %s OR %s = TRUE)
              AND d.classification = ANY(%s)
              AND c.embedding_model_id = %s
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s;
        """
        with self._connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    sql,
                    (vector_str, department, is_admin, allowed_classifications, embedding_model_id, vector_str, top_k),
                )
                return [dict(r) for r in cur.fetchall()]
