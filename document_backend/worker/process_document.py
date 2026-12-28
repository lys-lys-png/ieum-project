"""Process exactly one registered job locally. No queue or outbound storage."""
import argparse
import os
from uuid import UUID

from worker.embedding import E5
from worker.indexer import index_job


def process_document(job_id: UUID, version: int, *, encoder=None):
    if version < 1:
        raise ValueError("INVALID_VERSION")
    # Load the model only after the job is validated. Inference failures are
    # handled by index_job's savepoint, including missing model files.
    class LocalEncoder:
        def passage(self, text):
            nonlocal encoder
            if encoder is None:
                encoder = E5(os.environ["E5_DIR"])
            return encoder.passage(text)

    return index_job(os.environ["DATABASE_URL"], job_id, LocalEncoder(),
                     os.getenv("STORAGE_DIR", "storage_data"), expected_version=version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_id", type=UUID)
    parser.add_argument("--version", required=True, type=int)
    args = parser.parse_args()
    try:
        print(process_document(args.job_id, args.version))
    except Exception:
        parser.exit(1, "Processing failed. Check job status and local configuration.\n")
