"""Start Streamlit with OIDC settings supplied by the deployment environment."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile


OIDC_ENV = {
    "client_id": "COGNITO_CLIENT_ID",
    "client_secret": "COGNITO_CLIENT_SECRET",
    "cookie_secret": "STREAMLIT_COOKIE_SECRET",
    "redirect_uri": "COGNITO_REDIRECT_URI",
    "server_metadata_url": "COGNITO_SERVER_METADATA_URL",
}


def environment_secrets() -> Path | None:
    if not any(name in os.environ for name in OIDC_ENV.values()):
        return None

    values = {key: os.environ.get(name, "") for key, name in OIDC_ENV.items()}
    missing = [OIDC_ENV[key] for key, value in values.items() if not value.strip()]
    if missing:
        raise SystemExit("Missing Streamlit OIDC environment variables: " + ", ".join(missing))

    with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".toml", delete=False) as secret:
        secret.write('[auth]\nexpose_tokens = ["access"]\n')
        for key, value in values.items():
            quoted = json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
            secret.write(f"{key} = {quoted}\n")
        return Path(secret.name)


def main():
    args = [sys.executable, "-m", "streamlit", "run", "ui/entrypoint/streamlit_app.py"]
    args.extend(sys.argv[1:])
    if (secret := environment_secrets()) is not None:
        args.append(f"--secrets.files={secret}")
    if os.name == "nt":
        try:
            raise SystemExit(subprocess.call(args))
        finally:
            if secret is not None:
                secret.unlink(missing_ok=True)
    os.execv(sys.executable, args)


if __name__ == "__main__":
    main()
