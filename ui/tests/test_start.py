import os
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest
from click.testing import CliRunner
from streamlit import auth_util, config
from streamlit.runtime.secrets import Secrets
from streamlit.web import cli

from ui import start


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    for name in start.OIDC_ENV.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def test_file_configuration_remains_available():
    assert start.environment_secrets() is None


def test_partial_environment_rejects_missing_fields_without_printing_values(monkeypatch):
    monkeypatch.setenv("COGNITO_CLIENT_SECRET", "sensitive-test-value")
    with pytest.raises(SystemExit, match="COGNITO_CLIENT_ID") as error:
        start.environment_secrets()
    assert "sensitive-test-value" not in str(error.value)


def test_environment_launch_passes_valid_credentials_to_streamlit(monkeypatch):
    settings = {
        "client_id": "test-client",
        "client_secret": 'quoted"with\\backslash-한글',
        "cookie_secret": "test-cookie-secret",
        "redirect_uri": "http://127.0.0.1:18501/oauth2callback",
        "server_metadata_url": "https://issuer.invalid/.well-known/openid-configuration",
    }
    for key, value in settings.items():
        monkeypatch.setenv(start.OIDC_ENV[key], value)

    launched = []
    monkeypatch.setattr(
        sys, "argv", ["ui.start", "--server.port=18501", "--browser.gatherUsageStats=false"]
    )

    def run_streamlit(args):
        launched.extend(args)
        assert "--server.port=18501" in args
        assert not any(settings["client_secret"] in arg for arg in args)
        secret_path = Path(args[-1].split("=", 1)[1])
        with secret_path.open("rb") as secret:
            assert tomllib.load(secret) == {"auth": {**settings, "expose_tokens": ["access"]}}

        def validate_launch(_script, _is_hello, _args, _flags):
            assert list(config.get_option("secrets.files")) == [str(secret_path)]
            auth_util.validate_auth_credentials("default")

        monkeypatch.setattr(auth_util, "secrets_singleton", Secrets())
        monkeypatch.setattr(cli, "check_credentials", lambda: None)
        monkeypatch.setattr(cli.bootstrap, "run", validate_launch)
        try:
            result = CliRunner().invoke(cli.main, args[3:])
            assert result.exit_code == 0, result.exception
        finally:
            config.get_config_options(force_reparse=True)
        return 0

    if os.name == "nt":
        monkeypatch.setattr(start.subprocess, "call", run_streamlit)
        with pytest.raises(SystemExit) as error:
            start.main()
        assert error.value.code == 0
        assert not Path(launched[-1].split("=", 1)[1]).exists()
    else:
        monkeypatch.setattr(os, "execv", lambda executable, args: run_streamlit(args))
        start.main()
    assert launched
