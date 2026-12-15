import os
from pathlib import Path


def save(key, data):
    root = Path(os.getenv("STORAGE_DIR", "storage_data"))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / key
    with path.open("xb") as out:
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except Exception:
            out.close()
            path.unlink(missing_ok=True)
            raise
    return path
