ALTER TABLE documents
 ADD COLUMN backend text NOT NULL DEFAULT 'local' CHECK (backend IN ('local','minio','s3')),
 ADD COLUMN object_version text,
 ADD COLUMN external_approved boolean NOT NULL DEFAULT false,
 ADD CHECK (backend <> 's3' OR (classification='GENERAL' AND external_approved));
ALTER TABLE jobs
 ADD COLUMN lease_until timestamptz,
 ADD COLUMN lease_id uuid,
 ADD COLUMN dispatched_at timestamptz,
 ADD COLUMN document_version integer NOT NULL DEFAULT 1,
 DROP CONSTRAINT jobs_status_check,
 ADD CHECK(status IN ('PENDING','QUEUED','PROCESSING','SUCCEEDED','FAILED'));
UPDATE jobs SET document_version=d.version FROM documents d WHERE d.id=jobs.document_id;
CREATE INDEX jobs_waiting ON jobs(created_at) WHERE status IN ('PENDING','QUEUED','PROCESSING');
