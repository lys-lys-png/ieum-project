import os
import unittest
from unittest.mock import patch

from gateway.config import Settings, base


class KubernetesHttpTest(unittest.TestCase):
    def test_base_accepts_only_the_configured_service_hostname(self):
        host = "gateway.app.svc.cluster.local"
        self.assertEqual(base("https://gateway.example"), "https://gateway.example")
        self.assertEqual(base("http://127.0.0.1:8000"), "http://127.0.0.1:8000")
        self.assertEqual(
            base(f"http://{host}:8000/", cluster_http_host=host),
            f"http://{host}:8000",
        )
        for url, allowed in (
            (f"http://{host}:8000", ""),
            (f"http://{host}:8000", "other.app.svc.cluster.local"),
            ("http://gateway.app:8000", "gateway.app"),
            ("http://10.96.0.3:8000", "10.96.0.3"),
            ("http://example.com:8000", "example.com"),
            (f"http://{host}.example.com:8000", f"{host}.example.com"),
            (f"http://user@{host}:8000", host),
            (f"http://{host}:8000?", host),
            (f"http://{host}:8000/documents", host),
        ):
            with self.subTest(url=url, allowed=allowed), self.assertRaises(ValueError):
                base(url, cluster_http_host=allowed)

    def test_deployment_scopes_http_permission_to_each_internal_route(self):
        rag = "rag.app.svc.cluster.local"
        document = "document-api.app.svc.cluster.local"
        env = {
            "REQUEST_TIMEOUT": "2",
            "INTERNAL_RAG_URL": f"http://{rag}:8000",
            "INTERNAL_RAG_HTTP_HOST": rag,
            "INTERNAL_DOCUMENT_URL": f"http://{document}:8000",
            "INTERNAL_DOCUMENT_HTTP_HOST": document,
            "AWS_RAG_URL": "https://rag.example",
            "AWS_DOCUMENT_URL": "https://document.example",
        }
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                Settings.deployment().urls,
                {
                    ("D", "internal"): env["INTERNAL_RAG_URL"],
                    ("E", "internal"): env["INTERNAL_DOCUMENT_URL"],
                    ("D", "external"): env["AWS_RAG_URL"],
                    ("E", "external"): env["AWS_DOCUMENT_URL"],
                },
            )
            os.environ["INTERNAL_DOCUMENT_HTTP_HOST"] = rag
            with self.assertRaises(ValueError):
                Settings.deployment()
            os.environ["INTERNAL_DOCUMENT_HTTP_HOST"] = document
            for key, host in (("AWS_RAG_URL", rag), ("AWS_DOCUMENT_URL", document)):
                with self.subTest(key=key), patch.dict(os.environ, {key: f"http://{host}:8999"}):
                    with self.assertRaises(ValueError):
                        Settings.deployment()
