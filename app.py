"""HydRide HTTP server: serves the Mobile-First PWA frontend and REST API."""

import http.cookies
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from api import APIError, handle_api
from db import init_db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, "public")

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")


class HydRideHandler(BaseHTTPRequestHandler):
    server_version = "HydRide/1.0"

    def log_message(self, fmt, *args):
        sys.stdout.write(f"[HydRide] {self.address_string()} - {fmt % args}\n")
        sys.stdout.flush()

    def _get_session_token(self) -> str:
        cookie_hdr = self.headers.get("Cookie", "")
        if not cookie_hdr:
            return ""
        c = http.cookies.SimpleCookie()
        try:
            c.load(cookie_hdr)
        except Exception:
            return ""
        morsel = c.get("hydride_session")
        return morsel.value if morsel else ""

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 256_000:
            raise APIError(413, "Request payload too large.")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            raise APIError(400, "Invalid JSON payload.")

    def _send_json(self, status: int, payload: dict, extra_headers: dict = None):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _dispatch_api(self, method: str):
        parsed = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            body = self._read_json_body() if method in ("POST", "PUT", "PATCH") else {}
            status, payload, extra_headers = handle_api(
                method=method,
                path=parsed.path,
                query=query,
                body=body,
                token=self._get_session_token(),
            )
            self._send_json(status, payload, extra_headers)
        except APIError as err:
            self._send_json(err.status, {"error": err.message, "code": err.code})
        except Exception as exc:
            sys.stderr.write(f"[HydRide ERROR] {exc}\n")
            self._send_json(500, {"error": "Internal server error. Please try again."})

    def _serve_static(self, req_path: str):
        clean = req_path.split("?")[0].lstrip("/")
        if not clean:
            clean = "index.html"
        elif clean in ("privacy", "terms"):
            clean = "privacy.html"
        target = os.path.abspath(os.path.join(PUBLIC_DIR, clean))
        if not target.startswith(os.path.abspath(PUBLIC_DIR)):
            self.send_error(403, "Forbidden")
            return
        if not os.path.isfile(target):
            # SPA fallback to index.html for non-asset paths
            if "." not in os.path.basename(clean):
                target = os.path.join(PUBLIC_DIR, "index.html")
            else:
                self.send_error(404, "File not found")
                return
        ctype, _ = mimetypes.guess_type(target)
        if target.endswith(".json"):
            ctype = "application/json; charset=utf-8"
        elif target.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif target.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif target.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        with open(target, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if target.endswith("sw.js"):
            self.send_header("Service-Worker-Allowed", "/")
            self.send_header("Cache-Control", "no-cache")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/api/"):
            self._dispatch_api("GET")
        else:
            self._serve_static(self.path)

    def do_POST(self):
        if self.path.startswith("/api/"):
            self._dispatch_api("POST")
        else:
            self.send_error(405, "Method Not Allowed")


def run_server(host: str = "127.0.0.1", port: int = 8080):
    init_db()
    httpd = ThreadingHTTPServer((host, port), HydRideHandler)
    print(f"HydRide PWA running at http://{host}:{port}")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down HydRide...")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    cloud_port = os.environ.get("PORT")
    host = os.environ.get("HYDRIDE_HOST", "0.0.0.0" if cloud_port else "127.0.0.1")
    port = int(cloud_port or os.environ.get("HYDRIDE_PORT", "8080"))
    run_server(host, port)
