"""Threaded standard-library HTTP server for static pages and JSON API."""

import json
import mimetypes
import posixpath
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import api, config

PAGES = {"/": "index.html", "/staff": "staff.html", "/admin": "admin.html"}


class Handler(BaseHTTPRequestHandler):
    server_version = "Team15Canteen/1.0"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self._serve("GET")

    def do_POST(self):
        self._serve("POST")

    def do_DELETE(self):
        self._serve("DELETE")

    def _serve(self, method):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        if path.startswith("/api/"):
            body = self._read_json()
            if body is None:
                self._send_json(400, {"error": "Request body must be a valid JSON object."})
                return
            try:
                status, payload = api.handle(method, path, query, body)
            except Exception:
                traceback.print_exc()
                status, payload = 500, {"error": "Internal server error, see the console."}
            self._send_json(status, payload)
            return
        if method == "GET":
            self._send_static(path)
        else:
            self._send_json(405, {"error": "Method not allowed"})

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0:
            return {}
        if length > 1_000_000:
            return None
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def _send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_static(self, path):
        if path in PAGES:
            target = config.WEB_DIR / PAGES[path]
        elif path.startswith("/assets/"):
            safe = posixpath.normpath(path[len("/assets/"):]).lstrip("/")
            assets_root = (config.WEB_DIR / "assets").resolve()
            target = (assets_root / safe).resolve()
            try:
                target.relative_to(assets_root)
            except ValueError:
                self._send_json(403, {"error": "Forbidden"})
                return
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        else:
            self._send_json(404, {"error": "Not found"})
            return
        if not target.exists() or not target.is_file():
            self._send_json(404, {"error": "Missing file %s" % target.name})
            return
        data = target.read_bytes()
        mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
            mime += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)


def start_background_worker():
    """Simulate terminal heartbeats and advance orders in the background."""
    from . import order_service
    from .db import connect

    def loop():
        last_beat = 0
        while True:
            try:
                conn = connect()
                try:
                    now = int(time.time())
                    if now - last_beat >= config.TERMINAL_HEARTBEAT:
                        conn.execute("UPDATE windows SET last_report = ?", (now,))
                        conn.commit()
                        last_beat = now
                    order_service.advance(conn, now)
                finally:
                    conn.close()
            except Exception:
                traceback.print_exc()
            time.sleep(config.TICK_SECONDS)

    thread = threading.Thread(target=loop, daemon=True, name="ticker")
    thread.start()
    return thread


def serve(host=None, port=None):
    host = host or config.HOST
    port = config.PORT if port is None else port
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    start_background_worker()
    print("=" * 62)
    print(" Team 15 - Canteen Smart Ordering System")
    print(" Student app : http://%s:%d/" % (host, port))
    print(" Window app  : http://%s:%d/staff" % (host, port))
    print(" Dashboard   : http://%s:%d/admin" % (host, port))
    print(" API root    : http://%s:%d/api/meta" % (host, port))
    print("=" * 62)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
