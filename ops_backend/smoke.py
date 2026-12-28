"""Run inside a disposable stub container, without network access."""

import os, secrets, subprocess, sys, time, json
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
import jwt


def smoke():
    env = dict(
        os.environ,
        OPS_MODE="stub",
        OPS_GATEWAY_KEY=secrets.token_hex(32),
        OPS_RAG_KEY=secrets.token_hex(32),
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8000"], env=env
    )

    def call(path, token=None):
        headers = {"Authorization": "Bearer " + token} if token else {}
        with urlopen(
            Request("http://127.0.0.1:8000" + path, headers=headers), timeout=3
        ) as r:
            return json.load(r)

    try:
        for _ in range(60):
            try:
                assert call("/health")["is_mock"]
                break
            except URLError:
                time.sleep(0.2)
        assert call("/ready")["status"] == "ready"
        now = int(time.time())
        token = jwt.encode(
            dict(
                iss="gateway",
                aud="ieum-ops",
                sub="demo",
                role="admin",
                scope="ops:read",
                resources=["ec2-demo"],
                iat=now,
                exp=now + 60,
            ),
            env["OPS_GATEWAY_KEY"],
            algorithm="HS256",
        )
        path = "/v1/metrics?region=ap-northeast-2&resource_id=ec2-demo&metric=CPUUtilization"
        assert call(path, token)["is_mock"]
        try:
            call(path)
        except HTTPError as exc:
            assert exc.code == 401
        else:
            raise AssertionError("Unauthenticated access")
        print("Container smoke passed")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    smoke()
