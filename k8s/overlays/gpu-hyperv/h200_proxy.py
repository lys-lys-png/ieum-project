import json
import os
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = os.environ["H200_UPSTREAM"].rstrip("/")
API_KEY = os.environ["LLM_API_KEY"]
TIMEOUT = int(os.getenv("H200_TIMEOUT_SECONDS", "60"))
MAX_BODY = int(os.getenv("PROXY_MAX_BODY_BYTES", "1048576"))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    NoRedirect()
)


class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def reply(self, status, data):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def forward(self, path, data=None):
        request = urllib.request.Request(
            UPSTREAM + path,
            data=data,
            headers={
                "Authorization": "Bearer " + API_KEY,
                "Content-Type": "application/json"
            }
        )

        try:
            with OPENER.open(request, timeout=TIMEOUT) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as e:
            return e.code, {"error": "H200 request rejected"}
        except Exception:
            return 503, {"error": "H200 unavailable"}

    def do_GET(self):
        if self.path == "/healthz":
            self.reply(200, {"status": "ok"})

        elif self.path in ("/readyz", "/v1/models"):
            status, result = self.forward("/v1/models")
            self.reply(status, result)

        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.reply(404, {"error": "Not found"})
            return

        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.reply(400, {"error": "Invalid content length"})
            return

        if size <= 0 or size > MAX_BODY:
            self.reply(413, {"error": "Request size rejected"})
            return

        data = self.rfile.read(size)

        try:
            payload = json.loads(data)
            if not isinstance(payload, dict):
                raise ValueError()
        except ValueError:
            self.reply(400, {"error": "Invalid JSON"})
            return

        if payload.get("stream", False):
            self.reply(400, {"error": "Streaming not supported"})
            return

        if payload.get("model") != "safedesk-local":
            self.reply(400, {"error": "Invalid model ID"})
            return

        status, result = self.forward(self.path, data)
        self.reply(status, result)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
