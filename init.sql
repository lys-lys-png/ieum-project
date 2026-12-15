CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(64) NOT NULL,
    version INT NOT NULL DEFAULT 1,
    department VARCHAR(50) NOT NULL,
    classification VARCHAR(20) NOT NULL, -- 'GENERAL' | 'CONFIDENTIAL'
    status VARCHAR(20) NOT NULL,         -- 'QUEUED' | 'PROCESSING' | 'READY' | 'FAILED' | 'DELETED'
    active_version BOOLEAN NOT NULL DEFAULT TRUE,
    embedding_model_id VARCHAR(100) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY (id, version)
);

CREATE TABLE IF NOT EXISTS chunks (
    id VARCHAR(64) PRIMARY KEY,
    document_id VARCHAR(64) NOT NULL,
    version INT NOT NULL,
    page INT NOT NULL,
    chunk_index INT NOT NULL,
    content TEXT NOT NULL,
    embedding vector(4) NOT NULL,
    embedding_model_id VARCHAR(100) NOT NULL,
    FOREIGN KEY (document_id, version) REFERENCES documents(id, version)
);

INSERT INTO documents (id, version, department, classification, status, active_version, embedding_model_id)
VALUES
    ('doc-hr-001', 1, 'HR', 'GENERAL', 'READY', TRUE, 'mock-embed-v1'),
    ('doc-fin-001', 1, 'FINANCE', 'CONFIDENTIAL', 'READY', TRUE, 'mock-embed-v1'),
    ('doc-hr-old', 1, 'HR', 'GENERAL', 'DELETED', FALSE, 'mock-embed-v1')
ON CONFLICT DO NOTHING;

INSERT INTO chunks (id, document_id, version, page, chunk_index, content, embedding, embedding_model_id)
VALUES
    ('chk-hr-001', 'doc-hr-001', 1, 3, 1,
     '사내 연차 휴가는 입사 1년 차 기준 15일이 부여되며, 사내 포털에서 최소 3일 전 신청해야 합니다.',
     '[0.9, 0.1, 0.0, 0.0]', 'mock-embed-v1'),
    ('chk-fin-001', 'doc-fin-001', 1, 1, 1,
     '[기밀] 2027년 1분기 재무 예산 상한선은 25억 원이며 외부 유출을 엄격히 금지합니다.',
     '[0.1, 0.9, 0.0, 0.0]', 'mock-embed-v1'),
    ('chk-hr-old', 'doc-hr-old', 1, 1, 1,
     '폐기된 구버전 휴가 규정입니다.',
     '[0.9, 0.1, 0.0, 0.0]', 'mock-embed-v1')
ON CONFLICT DO NOTHING;
