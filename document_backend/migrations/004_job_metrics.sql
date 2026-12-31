ALTER TABLE jobs
 ADD COLUMN processing_started_at timestamptz,
 ADD COLUMN processing_seconds double precision NOT NULL DEFAULT 0
   CHECK (processing_seconds >= 0),
 ADD COLUMN measured_attempts bigint NOT NULL DEFAULT 0;

CREATE FUNCTION measure_job_processing() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ended_at timestamptz;
BEGIN
  IF OLD.status = 'PROCESSING' AND
     (NEW.status <> 'PROCESSING' OR NEW.lease_id IS DISTINCT FROM OLD.lease_id) THEN
    IF OLD.processing_started_at IS NOT NULL THEN
      ended_at := clock_timestamp();
      -- A reclaimed lease may have belonged to a dead worker.
      IF NEW.status = 'PROCESSING' AND OLD.lease_until IS NOT NULL THEN
        ended_at := least(ended_at, OLD.lease_until);
      END IF;
      NEW.processing_seconds := OLD.processing_seconds +
        greatest(0, extract(epoch FROM ended_at - OLD.processing_started_at));
      NEW.measured_attempts := OLD.measured_attempts + 1;
    END IF;
    NEW.processing_started_at := NULL;
  END IF;
  IF NEW.status = 'PROCESSING' AND
     (OLD.status <> 'PROCESSING' OR NEW.lease_id IS DISTINCT FROM OLD.lease_id) THEN
    NEW.processing_started_at := clock_timestamp();
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER jobs_measure_processing BEFORE UPDATE ON jobs
 FOR EACH ROW EXECUTE FUNCTION measure_job_processing();
