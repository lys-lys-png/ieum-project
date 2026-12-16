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
        """기동 시 E 스키마(model_id, dimensions) 기준 READY 청크의 모델·차원 일치 검증 (Fail-Fast)"""
        sql = """
            SELECT DISTINCT
                c.model_id,
                c.dimensions,
                vector_dims(c.embedding) AS actual_dim
            FROM chunks c
            JOIN documents d
              ON c.document_id = d.id AND c.version = d.version
            WHERE d.status = 'READY';
        """
        with self._connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql)
                rows = cur.fetchall()
                if not rows:
                    return
                mismatches = [
                    (r["model_id"], int(r["dimensions"]), int(r["actual_dim"]))
                    for r in rows
                    if r["model_id"] != expected_model_id
                    or int(r["dimensions"]) != expected_dim
                    or int(r["actual_dim"]) != expected_dim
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
        embedding_dim: int = settings.EMBEDDING_DIM,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        vector_str = "[" + ",".join(str(x) for x in query_embedding) + "]"
        sql = """
            SELECT
                c.document_id::text || ':v' || c.version::text || ':' || c.chunk_index::text AS chunk_id,
                c.document_id::text AS doc_id,
                c.version,
                c.page,
                c.content,
                1 - (c.embedding <=> %s::vector) AS similarity
            FROM chunks c
            JOIN documents d
              ON c.document_id = d.id AND c.version = d.version
            WHERE d.status = 'READY'
              AND (d.department = %s OR %s = TRUE)
              AND d.classification = ANY(%s)
              AND c.model_id = %s
              AND c.dimensions = %s
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s;
        """
        with self._connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    sql,
                    (
                        vector_str,
                        department,
                        is_admin,
                        allowed_classifications,
                        embedding_model_id,
                        embedding_dim,
                        vector_str,
                        top_k,
                    ),
                )
                return [dict(r) for r in cur.fetchall()]
