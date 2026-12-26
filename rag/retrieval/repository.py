from contextlib import contextmanager
from typing import Any, Dict, List, Optional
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
        allowed_classifications: List[str],
        embedding_model_id: str,
        embedding_dim: int = settings.EMBEDDING_DIM,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """C 보안 정책 ACL 선필터:
        - 관리자 여부와 무관하게 동일 부서(UPPER(d.department)=department)만 허용 (타 부서 차단)
        - clearance 기반 allowed_classifications만 허용 + UNCLASSIFIED 명시적 제외
        - READY 상태, 활성 문서 버전, model_id, dimensions 선필터링 후 코사인 거리(<=>) 정렬
        """
        safe_classes = [c for c in allowed_classifications if c in ("GENERAL", "CONFIDENTIAL")]
        if not safe_classes:
            return []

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
              AND UPPER(d.department) = %s
              AND d.classification <> 'UNCLASSIFIED'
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
                        department.strip().upper(),
                        safe_classes,
                        embedding_model_id,
                        embedding_dim,
                        vector_str,
                        top_k,
                    ),
                )
                return [dict(r) for r in cur.fetchall()]


    def resolve_chunk(
        self,
        doc_id: str,
        version: int,
        page: int,
        chunk_id: str,
        department: str,
    ) -> Optional[Dict[str, Any]]:
        """대안 ⑤: 외부 일반 경로에서 선택된 청크의 부서·READY·GENERAL·활성 버전 재검증"""
        sql = """
            SELECT
                c.document_id::text AS doc_id,
                c.version,
                c.page,
                c.document_id::text || ':v' || c.version::text || ':' || c.chunk_index::text AS chunk_id,
                d.status,
                d.classification,
                c.content AS excerpt
            FROM chunks c
            JOIN documents d
              ON c.document_id = d.id AND c.version = d.version
            WHERE d.status = 'READY'
              AND d.classification = 'GENERAL'
              AND UPPER(d.department) = %s
              AND c.document_id::text = %s
              AND c.version = %s
              AND c.page = %s
              AND (c.document_id::text || ':v' || c.version::text || ':' || c.chunk_index::text) = %s
            LIMIT 1;
        """
        with self._connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, (department.strip().upper(), doc_id, version, page, chunk_id))
                row = cur.fetchone()
                return dict(row) if row else None
