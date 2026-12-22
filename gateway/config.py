"""C의 배포 설정. 실습용 주소와 가상 발급자는 lab에서만 구성한다."""

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


KUBERNETES_SERVICE_HOST = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){2}svc\.cluster\.local"
)


def required(key):
    value = os.getenv(key, "").strip()
    if not value:
        raise RuntimeError(f"{key} 설정이 필요합니다.")
    return value


def base(url, *, cluster_http_host=""):
    if not url:
        return ""
    u = urlsplit(url)
    host = u.hostname
    cluster_http_allowed = (
        host == cluster_http_host.strip().lower()
        and KUBERNETES_SERVICE_HOST.fullmatch(host) is not None
    )
    if (
        not host
        or u.username is not None
        or "?" in url
        or "#" in url
        or not (
            u.scheme == "https"
            or u.scheme == "http"
            and (host in ("127.0.0.1", "localhost", "::1") or cluster_http_allowed)
        )
        or re.search(r"[\\\x00-\x20\x7f]", url)
        or u.path.rstrip("/").endswith(("/chat", "/documents", "/jobs"))
    ):
        raise ValueError(
            "HTTPS, 루프백 HTTP 또는 명시적으로 허용한 Kubernetes 서비스 HTTP "
            "기본 주소를 확인하세요. API 경로 제외."
        )
    return url.rstrip("/")


def seconds(value):
    t = float(value)
    if not math.isfinite(t) or t <= 0:
        raise ValueError("REQUEST_TIMEOUT은 양의 초 단위 값이어야 합니다.")
    return t


def digests(name):
    f = os.getenv(name)
    if not f:
        return frozenset()
    hashes = Path(f).read_text().split()
    if not all(re.fullmatch("[a-f0-9]{64}", s) for s in hashes):
        raise ValueError(name)
    return frozenset(hashes)


@dataclass(frozen=True)
class Settings:
    mode: str
    urls: dict
    timeout: float
    document_db: str = ""
    questions: frozenset = field(default_factory=frozenset)
    pdfs: frozenset = field(default_factory=frozenset)

    def __post_init__(self):
        seconds(self.timeout)
        for service in ("D", "E"):
            inside = self.urls.get((service, "internal"))
            outside = self.urls.get((service, "external"))
            if inside and outside and inside == outside:
                raise ValueError("내부와 일반 처리 주소가 동일합니다.")

    @classmethod
    def deployment(cls):
        urls = {
            (s, r): base(
                os.getenv(f"{prefix}_{name}_URL", "").strip(),
                cluster_http_host=(
                    os.getenv(f"INTERNAL_{name}_HTTP_HOST", "") if r == "internal" else ""
                ),
            )
            for s, name in [("D", "RAG"), ("E", "DOCUMENT")]
            for r, prefix in [("internal", "INTERNAL"), ("external", "AWS")]
        }
        return cls(
            "live",
            urls,
            seconds(required("REQUEST_TIMEOUT")),
            os.getenv("DOCUMENT_STATE_DB", "").strip(),
            digests("APPROVED_QUESTIONS_FILE"),
            digests("APPROVED_PDFS_FILE"),
        )
