CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE documents (
 id uuid PRIMARY KEY, version integer NOT NULL DEFAULT 1 CHECK(version>0),
 owner_id text NOT NULL, department text NOT NULL,
 classification text NOT NULL CHECK(classification IN ('GENERAL','CONFIDENTIAL','UNCLASSIFIED')),
 storage_key text UNIQUE NOT NULL, size_bytes bigint NOT NULL CHECK(size_bytes>0),
 sha256 char(64) NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','PROCESSING','READY','FAILED','DELETED')),
 model_id text, dimensions integer CHECK(dimensions>0),
 CHECK(status <> 'READY' OR (model_id IS NOT NULL AND dimensions IS NOT NULL)),
 UNIQUE(id,version,model_id,dimensions)
);
CREATE INDEX documents_acl ON documents(department,classification) WHERE status='READY';
CREATE TABLE jobs (
 id uuid PRIMARY KEY, document_id uuid NOT NULL REFERENCES documents(id),
 requester text NOT NULL, idempotency_key text NOT NULL,
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','PROCESSING','SUCCEEDED','FAILED')),
 retries integer NOT NULL DEFAULT 0 CHECK(retries>=0),
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(requester,idempotency_key)
);
CREATE TABLE chunks (
 document_id uuid NOT NULL, version integer NOT NULL,
 chunk_index integer NOT NULL CHECK(chunk_index>=0), page integer NOT NULL CHECK(page>0),
 content text NOT NULL, model_id text NOT NULL, dimensions integer NOT NULL,
 embedding vector NOT NULL CHECK(vector_dims(embedding)=dimensions),
 PRIMARY KEY(document_id,version,chunk_index),
 FOREIGN KEY(document_id,version,model_id,dimensions) REFERENCES documents(id,version,model_id,dimensions)
);
