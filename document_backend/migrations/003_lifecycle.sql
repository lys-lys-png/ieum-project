ALTER TABLE jobs
 ADD COLUMN attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0),
 ADD COLUMN last_error text,
 ADD COLUMN retry_at timestamptz,
 ADD COLUMN dispatch_failures integer NOT NULL DEFAULT 0,
 ADD COLUMN dispatch_after timestamptz;
UPDATE jobs SET attempts=retries+1 WHERE status IN ('PROCESSING','SUCCEEDED','FAILED');
ALTER TABLE documents ADD COLUMN source_version integer NOT NULL DEFAULT 1,
 ADD COLUMN deleted_at timestamptz, ADD COLUMN purged_at timestamptz;
UPDATE documents SET source_version=version;
