import os
import socket
import threading
import time
from pathlib import Path

from . import services as sd
from .containers import Engine


class Catalog:
    def __init__(self):
        self.engine = Engine()
        self.samples = {}
        self.units = {}
        self.known = {}
        self.lock = threading.Lock()
        self.host_prev = None

    def machine(self):
        ticks = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
        total, idle = sum(ticks), sum(ticks[3:5])
        cpu = None
        if self.host_prev:
            dt = total - self.host_prev[0]
            if dt > 0:
                cpu = round(100 * (1 - (idle - self.host_prev[1]) / dt), 1)
        self.host_prev = total, idle
        mem = {s.split(":")[0]: int(s.split()[1]) * 1024
               for s in Path("/proc/meminfo").read_text().splitlines()}
        return dict(name=socket.gethostname(), cpu=cpu, total=mem["MemTotal"],
                    memory=mem["MemTotal"] - mem["MemAvailable"], cores=os.cpu_count())

    def snapshot(self, page="projects", force=False, authorize=False, focus=""):
        with self.lock:
            prefs, errors = sd.preferences()
            rows = {}
            for scope in ("user", "system"):
                projects = sd.project_units(scope)
                wanted = {k.partition(":")[2] for k, v in prefs.items()
                          if k.startswith(scope + ":") and sd.valid(k.partition(":")[2])
                          and (v.get("pin") or v.get("project"))}
                query = projects | wanted
                if focus.startswith(scope + ":") and sd.valid(focus.partition(":")[2]):
                    query.add(focus.partition(":")[2])
                files = None
                try:
                    if page == scope:
                        old = self.units.get(scope)
                        if force or not old or time.monotonic() - old[0] > 60:
                            self.units[scope] = (time.monotonic(), sd.installed(scope))
                        files = self.units[scope][1]
                    for r in sd.service_rows(scope, query, files):
                        r["project"] = r["ref"] in projects
                        if scope == "user" and (r["name"] == "rele" or r["name"].startswith("rele-")):
                            r["name"] = r["desc"] or r["name"]
                        rows[r["key"]] = r
                except Exception as e:
                    errors.append(scope + " · " + str(e))
            docker = ""
            try:
                for r in self.engine.rows(authorize, force):
                    r["project"] = bool(r["compose"])
                    rows[r["key"]] = r
            except PermissionError:
                docker = "locked"
            except FileNotFoundError:
                docker = "Нет сокета Docker. Проверьте, запущена ли служба docker.service."
            except Exception as e:
                docker = "Не удалось подключиться к Docker. " + str(e)
            now = time.monotonic()
            for key, row in rows.items():
                opt = prefs.get(key, {})
                row["pin"] = bool(opt.get("pin"))
                row["project"] = bool(opt.get("project", row["project"]))
                if isinstance(opt.get("name"), str) and opt["name"].strip():
                    row["name"] = opt["name"]
                prev = self.samples.get(key)
                current = row.pop("counter", None)
                row["cpu"] = None
                if current is not None:
                    if prev and current >= prev[1] and prev[2] == row["pid"]:
                        row["cpu"] = round((current - prev[1]) / (now - prev[0]) / 1e7, 1)
                    self.samples[key] = (now, current, row["pid"])
                else:
                    self.samples.pop(key, None)
            self.known = rows
            return dict(rows=list(rows.values()), errors=errors, docker=docker, host=self.machine())

    def request(self, method, params):
        if method == "snapshot":
            return self.snapshot(**params)
        if method == "suggestions":
            return sd.suggestions({r.get("path") for r in self.known.values()})
        if method == "register":
            return sd.register(**params)
        row = self.known.get(params["key"])
        if not row:
            raise ValueError("Список обновился. Выберите проект ещё раз.")
        if method == "open_folder":
            return sd.open_folder(row.get("path"))
        if method == "save":
            return sd.save_choice(row["key"], params["changes"])
        op = params["op"]
        if method != "action":
            raise ValueError("Неизвестный запрос")
        if row["kind"] == "docker":
            return self.engine.operate(row["ref"], op)
        if op == "logs":
            return sd.journal(row["kind"], row["ref"])
        return sd.unit_action(row["kind"], row["ref"], op)
