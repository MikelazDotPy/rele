"""Local Docker Engine over a Unix socket or an explicitly authorized pipe."""
import datetime
import http.client
import json
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

from .services import ACTIONS

SOCKET = "/run/docker.sock"


def demux(raw):
    parts = []
    pos = 0
    while pos < len(raw):
        header = raw[pos:pos+8]
        if len(header) < 8 or header[0] > 3 or header[1:4] != b"\0\0\0":
            return raw
        size = int.from_bytes(header[4:], "big")
        pos += 8
        parts.append(raw[pos:pos+size])
        pos += size
    return b"".join(parts)


def usage(pid):
    if not isinstance(pid, int) or pid <= 0:
        return None, None
    try:
        path = Path(f"/proc/{pid}/cgroup").read_text().split("0::", 1)[1].splitlines()[0]
        if not path.startswith("/") or path == "/" or ".." in path.split("/"):
            return None, None
        folder = Path("/sys/fs/cgroup") / path.lstrip("/")
        cpu = dict(s.split() for s in (folder / "cpu.stat").read_text().splitlines())
        return int(cpu["usage_usec"]) * 1000, int((folder / "memory.current").read_text())
    except (OSError, KeyError, ValueError, IndexError):
        return None, None


class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.http = None
        self.proc = None
        self.version = ""
        self.details = {}

    def close(self):
        if self.http:
            self.http.close()
        if self.proc:
            try:
                self.proc.wait(timeout=0.4)
            except subprocess.TimeoutExpired:
                pass  # socat exits when its pipe closes
        self.http = self.proc = None
        self.details.clear()

    def connect(self, authorize=False):
        self.close()
        if authorize:
            sock, child = socket.socketpair()
            with child:
                self.proc = subprocess.Popen(
                    ["/usr/bin/pkexec", "/usr/bin/socat", "STDIO", "UNIX-CONNECT:" + SOCKET],
                    stdin=child, stdout=child, stderr=subprocess.DEVNULL)
            sock.settimeout(100)
        else:
            sock = socket.socket(socket.AF_UNIX)
            sock.settimeout(4)
            try:
                sock.connect(SOCKET)
            except Exception:
                sock.close()
                raise
        self.http = http.client.HTTPConnection("localhost")
        self.http.sock = sock
        self.http.auto_open = False
        self.version = ""
        v = self.call("/version")["ApiVersion"]
        if not re.fullmatch(r"1\.\d+", v):
            raise ValueError("Неизвестная версия Docker API")
        self.version = "/v" + v
        sock.settimeout(5)

    def call(self, path, body=None, raw=False):
        try:
            self.http.request("GET" if body is None else "POST", self.version + path,
                              body=json.dumps(body).encode() if body is not None else None,
                              headers={"Content-Type": "application/json"})
            res = self.http.getresponse()
            data = res.read(8 * 1024 * 1024 + 1)
            if len(data) > 8 * 1024 * 1024:
                self.close()
                raise ValueError("Слишком большой ответ Docker")
        except (OSError, http.client.HTTPException):
            self.close()
            raise
        if res.status >= 400:
            raise RuntimeError(json.loads(data).get("message", str(res.status))[:1000])
        if raw:
            return data
        return json.loads(data) if data else {}

    def rows(self, authorize=False, force=False):
        with self.lock:
            if force:
                self.details.clear()
            if not self.http or not self.http.sock or authorize:
                self.connect(authorize)
            result = []
            details = {}
            now = time.time()
            for item in self.call("/containers/json?all=1"):
                cid = item["Id"]
                if not re.fullmatch("[a-f0-9]{64}", cid):
                    continue
                name = item["Names"][0].lstrip("/")
                labels = item.get("Labels") or {}
                compose = labels.get("com.docker.compose.project", "")
                state = item["State"]
                old = self.details.get(cid)
                if old and old[0] == state and now - old[1] < 15:
                    _, _, mode, pid, code, error, start = old
                    details[cid] = old
                else:
                    doc = self.call("/containers/" + cid + "/json")
                    mode = doc["HostConfig"]["RestartPolicy"]["Name"]
                    info = doc["State"]
                    pid, code = info["Pid"], info["ExitCode"]
                    error = "OOMKilled" if info.get("OOMKilled") else info.get("Error", "")
                    start = datetime.datetime.fromisoformat(info["StartedAt"]).timestamp()
                    details[cid] = (state, now, mode, pid, code, error, start)
                counter, memory = usage(pid)
                status = {"running": "running", "created": "stopped", "exited": "stopped",
                          "paused": "paused", "dead": "failed", "restarting": "failed"}.get(state, "changing")
                if state == "exited" and code or "(unhealthy)" in item.get("Status", ""):
                    status = "failed"
                result.append(dict(
                    key="docker:" + name, ref=cid, kind="docker", name=name, desc=item["Image"],
                    state=status, sub=state, auto=mode in ("always", "unless-stopped"),
                    mode=mode, path=labels.get("com.docker.compose.project.working_dir", ""),
                    compose=compose, reason=error or item.get("Status"), code=code, pid=pid,
                    uptime=max(0, int(now - start)) if state in ("running", "paused") else None,
                    counter=counter, memory=memory
                ))
            self.details = details
            return result

    def operate(self, cid, op):
        with self.lock:
            if cid not in self.details or op not in ACTIONS | {"logs", "unpause"}:
                raise ValueError("Обновите список контейнеров")
            path = "/containers/" + cid
            if op == "logs":
                raw = self.call(path + "/logs?stdout=1&stderr=1&tail=80&timestamps=1", raw=True)
                return demux(raw)[-40000:].decode(errors="replace")
            self.details.pop(cid)
            if op in ("enable", "disable"):
                mode = "unless-stopped" if op == "enable" else "no"
                self.call(path + "/update", {"RestartPolicy": {"Name": mode, "MaximumRetryCount": 0}})
            else:
                self.http.sock.settimeout(45)
                try:
                    self.call(path + "/" + op, {})
                finally:
                    if self.http and self.http.sock:
                        self.http.sock.settimeout(5)
