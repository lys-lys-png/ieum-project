"""Create deterministic OpenAPI and synthetic examples without using live credentials."""

import json, os, secrets, time
from pathlib import Path
import jwt
from fastapi.testclient import TestClient


def export():
    os.environ.update(
        OPS_MODE="stub",
        OPS_GATEWAY_KEY=secrets.token_hex(32),
        OPS_RAG_KEY=secrets.token_hex(32),
    )
    from app.main import app

    folder = Path(__file__).parent / "docs"
    folder.mkdir(exist_ok=True)

    def write(name, data):
        (folder / name).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )

    write("openapi.json", app.openapi())
    now = int(time.time())
    token = jwt.encode(
        dict(
            iss="rag",
            aud="ieum-ops",
            sub="demo",
            role="admin",
            scope="ops:read",
            resources=list(app.state.targets),
            iat=now,
            exp=now + 60,
        ),
        os.environ["OPS_RAG_KEY"],
        algorithm="HS256",
    )
    c = TestClient(app)
    examples = {}
    for kind in ("ec2", "ecs", "rds", "metrics"):
        url = "/v1/" + ("metrics" if kind == "metrics" else "resources/" + kind)
        url += (
            "?region=ap-northeast-2&resource_id="
            + ("ec2" if kind == "metrics" else kind)
            + "-demo"
        )
        if kind == "metrics":
            url += "&metric=CPUUtilization"
        result = c.get(url, headers={"Authorization": "Bearer " + token})
        result.raise_for_status()
        examples[url] = result.json()
    response = c.post(
        "/v1/diagnostics",
        headers={"Authorization": "Bearer " + token},
        json=dict(
            region="ap-northeast-2",
            resource_id="ec2-demo",
            resource_type="ec2",
            symptom="high_cpu",
        ),
    )
    response.raise_for_status()
    examples["POST /v1/diagnostics"] = response.json()
    write("samples.json", examples)


if __name__ == "__main__":
    export()
