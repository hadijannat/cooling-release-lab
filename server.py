"""Small read-only HTTP adapter for local use and container smoke tests."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from gate import infer, pack, resolve

REPORT = json.loads((Path(__file__).parent / "site" / "report.json").read_bytes())
resolve(REPORT, "stable")


def handle(url):
    path = urlsplit(url)
    if path.path == "/health":
        return 200, {"ok": True, "stable": resolve(REPORT, "stable")[0]}
    if path.path != "/v1/estimate":
        return 404, {"error": "unknown path"}
    try:
        pairs = parse_qsl(
            path.query, keep_blank_values=True, strict_parsing=True, max_num_fields=3
        )
        if len(pairs) != len(dict(pairs)):
            raise ValueError("duplicate key")
        return 200, infer(REPORT, dict(pairs))
    except (ValueError, OverflowError):
        return 400, {"error": "invalid inputs or unavailable model"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, payload = handle(self.path)
        data = pack(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(
        (os.environ.get("BIND", "127.0.0.1"), 8080), Handler
    ).serve_forever()
