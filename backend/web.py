"""Loopback transport for the same RPCs used by the desktop window."""
import json
import os
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import FRONTEND, LAUNCHER, ROOT
from . import services as sd
from .catalog import Catalog
from .interface import document

SERVICE = "rele.service"
UNIT_MARK = "# Managed by Rele install-web\n"


def install(port):
    folder = sd.USER_DIR
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / SERVICE
    contents = sd.unit_text("Реле", str(ROOT), f"./{LAUNCHER.relative_to(ROOT)} serve --port {port}")
    contents = UNIT_MARK + contents.replace("Type=exec\n", "Type=exec\nRestart=on-failure\nRestartSec=3\nUMask=0077\n")
    if file.is_symlink() or (file.exists() and not file.read_text().startswith(UNIT_MARK)):
        raise ValueError(f"Файл {file} уже занят другой службой")
    file.write_text(contents)
    sd.run([*sd.ctl("user"), "daemon-reload"])
    sd.unit_action("user", SERVICE, "enable")
    sd.unit_action("user", SERVICE, "restart")
    print(f"http://localhost:{port}/")


def same_user(client_port, port):
    # Check the client half of this established connection, not the listener.
    for table, addr in (("tcp", "0100007F"), ("tcp6", "0000000000000000FFFF00000100007F")):
        try:
            with Path("/proc/net", table).open() as connections:
                for line in connections:
                    fields = line.split()
                    if fields[1:4] == [f"{addr}:{client_port:04X}", f"{addr}:{port:04X}", "01"]:
                        return fields[7] == str(os.getuid())
        except OSError:
            continue
    return False


class Server(ThreadingHTTPServer):
    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.hosts = {f"{name}:{self.server_port}" for name in ("localhost", "127.0.0.1")}
        self.sessions = {}
        self.lock = threading.Lock()
        self.last_cleanup = 0

    def service_actions(self):
        now = time.monotonic()
        if now - self.last_cleanup > 30:
            self.last_cleanup = now
            with self.lock:
                for key, (last, catalog) in list(self.sessions.items()):
                    if now - last > 1800:
                        self.sessions.pop(key)
                        catalog.engine.close()

    def session(self, key, *, create=False, close=False):
        with self.lock:
            if create:
                if len(self.sessions) >= 32:
                    return None
                self.sessions[key] = (time.monotonic(), Catalog())
            if key not in self.sessions:
                return None
            _, catalog = self.sessions.pop(key)
            if close:
                catalog.engine.close()
            else:
                self.sessions[key] = (time.monotonic(), catalog)
            return catalog


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *_):
        pass  # do not log request data

    def send(self, code, body=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        if body:
            self.wfile.write(body)
            self.wfile.flush()

    def allowed(self):
        return (self.headers.get("Host") in self.server.hosts
                and same_user(self.client_address[1], self.server.server_port))

    def do_GET(self):
        if not self.allowed():
            return self.send(403)
        if self.path == "/favicon.ico":
            return self.send(200, (FRONTEND / "icon.svg").read_bytes(), "image/svg+xml")
        if self.path.partition("?")[0] != "/":
            return self.send(404)
        key = secrets.token_urlsafe(32)
        if not self.server.session(key, create=True):
            return self.send(429, b"Too many open tabs", "text/plain")
        self.send(200, document(key).encode(), "text/html; charset=utf-8")

    def do_POST(self):
        if (self.path != "/rpc" or not self.allowed()
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                or self.headers.get_content_type() != "application/json"):
            return self.send(403)
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 5 or not 1 <= int(length) <= 32768:
            return self.send(413)
        try:
            data = json.loads(self.rfile.read(int(length)))
            method, params = data["method"], data["params"]
            if not isinstance(method, str) or not isinstance(params, dict):
                raise ValueError()
        except (ValueError, KeyError, TypeError, RecursionError):
            return self.send(400)
        key = self.headers.get("X-Rele-Session")
        catalog = self.server.session(key, close=method == "close")
        if catalog is None:
            return self.send(410)
        if method == "close":
            return self.send(204)
        if (method == "action" and params.get("key") == "user:" + SERVICE
                and params.get("op") in ("stop", "restart")):
            if params.get("confirmed") is not True:
                return self.send(403)
            self.send(200, b'{"value":null}')
            sd.run([*sd.ctl("user"), "--no-block", params["op"], SERVICE])
            return
        try:
            if method == "folder":
                p = subprocess.run(["/usr/bin/zenity", "--file-selection", "--directory",
                                    "--title=Папка проекта"], capture_output=True, text=True, timeout=180)
                if p.returncode not in (0, 1):
                    raise RuntimeError("Не удалось открыть окно выбора папки")
                result = p.stdout.rstrip("\n") or None
            else:
                result = catalog.request(method, params)
            payload = {"value": result}
        except Exception as e:
            payload = {"error": str(e)[:1500]}
        self.send(200, json.dumps(payload).encode())


def serve(port):
    with Server(port) as server:
        server.serve_forever()
