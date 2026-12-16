-- E(role/e-aws-sre) document_backend/migrations/001.sql 스키마 100% 정렬
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id uuid PRIMARY KEY,
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    owner_id text NOT NULL,
    department text NOT NULL,
    classification text NOT NULL CHECK (classification IN ('GENERAL', 'CONFIDENTIAL', 'UNCLASSIFIED')),
    storage_key text UNIQUE NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    sha256 char(64) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED', 'DELETED')),
    model_id text,
    dimensions integer CHECK (dimensions > 0),
    CHECK (status <> 'READY' OR (model_id IS NOT NULL AND dimensions IS NOT NULL)),
    UNIQUE (id, version, model_id, dimensions)
);

CREATE INDEX IF NOT EXISTS documents_acl
    ON documents (department, classification)
    WHERE status = 'READY';

CREATE TABLE IF NOT EXISTS chunks (
    document_id uuid NOT NULL,
    version integer NOT NULL,
    chunk_index integer NOT NULL CHECK (chunk_index >= 0),
    page integer NOT NULL CHECK (page > 0),
    content text NOT NULL,
    model_id text NOT NULL,
    dimensions integer NOT NULL,
    embedding vector NOT NULL CHECK (vector_dims(embedding) = dimensions),
    PRIMARY KEY (document_id, version, chunk_index),
    FOREIGN KEY (document_id, version, model_id, dimensions)
        REFERENCES documents (id, version, model_id, dimensions)
);

-- 로컬 테스트용 시드 데이터 4종 (HR 일반 / FINANCE 기밀 / HR 삭제 / HR 미분류)
INSERT INTO documents (id, version, owner_id, department, classification, storage_key, size_bytes, sha256, status, model_id, dimensions)
VALUES
    ('11111111-1111-1111-1111-111111111111', 1, 'seed-hr', 'HR', 'GENERAL', 'seed/hr-leave-v1.pdf', 1024, repeat('a', 64), 'READY', 'mock-embed-v1', 4),
    ('22222222-2222-2222-2222-222222222222', 1, 'seed-fin', 'FINANCE', 'CONFIDENTIAL', 'seed/fin-budget-2027.pdf', 2048, repeat('b', 64), 'READY', 'mock-embed-v1', 4),
    ('33333333-3333-3333-3333-333333333333', 1, 'seed-hr', 'HR', 'GENERAL', 'seed/hr-leave-old.pdf', 512, repeat('c', 64), 'DELETED', 'mock-embed-v1', 4),
    ('44444444-4444-4444-4444-444444444444', 1, 'seed-hr', 'HR', 'UNCLASSIFIED', 'seed/hr-draft-unclassified.pdf', 768, repeat('d', 64), 'READY', 'mock-embed-v1', 4)
ON CONFLICT DO NOTHING;

INSERT INTO chunks (document_id, version, chunk_index, page, content, model_id, dimensions, embedding)
VALUES
    ('11111111-1111-1111-1111-111111111111', 1, 0, 3,
     '사내 연차 휴가는 입사 1년 차 기준 15일이 부여되며, 사내 포털에서 최소 3일 전 신청해야 합니다.',
     'mock-embed-v1', 4, '[0.9, 0.1, 0.0, 0.0]'),
    ('22222222-2222-2222-2222-222222222222', 1, 0, 1,
     '[기밀] 2027년 1분기 재무 예산 상한선은 25억 원이며 외부 유출을 엄격히 금지합니다.',
     'mock-embed-v1', 4, '[0.1, 0.9, 0.0, 0.0]'),
    ('33333333-3333-3333-3333-333333333333', 1, 0, 1,
     '폐기된 구버전 휴가 규정입니다.',
     'mock-embed-v1', 4, '[0.9, 0.1, 0.0, 0.0]'),
    ('44444444-4444-4444-4444-444444444444', 1, 0, 1,
     '[미분류] 분류 미확정 인사 검토 메모로 일반 외부 경로 노출을 금지합니다.',
     'mock-embed-v1', 4, '[0.9, 0.1, 0.0, 0.0]')
ON CONFLICT DO NOTHING;
