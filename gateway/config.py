"""C의 배포 설정. 실습용 주소와 가상 발급자는 lab에서만 구성한다."""

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


def required(key):
    value = os.getenv(key, "").strip()
    if not value:
        raise RuntimeError(f"{key} 설정이 필요합니다.")
    return value


def base(url):
    if not url:
        return ""
    u = urlsplit(url)
    if (
        not u.hostname
        or u.username is not None
        or u.query
        or u.fragment
        or not (
            u.scheme == "https"
            or u.scheme == "http"
            and u.hostname in ("127.0.0.1", "localhost", "::1")
        )
        or any(x in url for x in ("\\", " ", "\n", "\r", "\t"))
        or u.path.rstrip("/").endswith(("/chat", "/documents", "/jobs"))
    ):
        raise ValueError(
            "HTTPS 또는 루프백 HTTP 기본 주소를 확인하세요. API 경로 제외."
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
    e_aud: str = ""
    questions: frozenset = field(default_factory=frozenset)
    pdfs: frozenset = field(default_factory=frozenset)

    def __post_init__(self):
        seconds(self.timeout)
        for service in ("D", "E"):
            inside = self.urls.get((service, "internal"))
            outside = self.urls.get((service, "external"))
            if inside and outside and inside == outside:
                raise ValueError("내부와 일반 처리 주소가 동일합니다.")
        if self.e_aud == "D":
            raise ValueError("D와 E의 audience를 구분하세요.")

    @classmethod
    def deployment(cls):
        urls = {
            (s, r): base(os.getenv(f"{prefix}_{name}_URL", "").strip())
            for s, name in [("D", "RAG"), ("E", "DOCUMENT")]
            for r, prefix in [("internal", "INTERNAL"), ("external", "AWS")]
        }
        return cls(
            "live",
            urls,
            seconds(required("REQUEST_TIMEOUT")),
            os.getenv("E_JWT_AUDIENCE", "").strip(),
            digests("APPROVED_QUESTIONS_FILE"),
            digests("APPROVED_PDFS_FILE"),
        )
