"""Small adapters for systemd and the local project catalogue."""
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

CONFIG = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
USER_DIR = CONFIG / "systemd/user"
SYSTEM_DIR = Path("/etc/systemd/system")
PREFS = CONFIG / "rele"
UNIT = re.compile(r"[a-zA-Z0-9_:.@\\-]+\.service")
PROPS = ("Id,Description,LoadState,ActiveState,SubState,FragmentPath,UnitFileState,"
         "Result,ExecMainStatus,ExecMainCode,ActiveEnterTimestampMonotonic,"
         "MemoryCurrent,CPUUsageNSec,WorkingDirectory,NRestarts,MainPID")
ACTIONS = {"start", "stop", "restart", "enable", "disable"}


def run(argv, timeout=15):
    p = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                       timeout=timeout, stdin=subprocess.DEVNULL,
                       env={**os.environ, "LC_ALL": "C.UTF-8", "SYSTEMD_COLORS": "0"})
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout or f"Код выхода {p.returncode}").strip()[:1500])
    return p.stdout


def ctl(scope):
    if scope not in ("user", "system"):
        raise ValueError("Неизвестная область systemd")
    return ["/usr/bin/systemctl", "--" + scope, "--no-pager"]


def valid(unit):
    return bool(UNIT.fullmatch(unit)) and not unit.endswith("@.service")


def unit_action(scope, name, op):
    if op not in ACTIONS or not valid(name):
        raise ValueError("Недопустимая операция")
    run([*ctl(scope), op, "--", name], timeout=120)


def journal(scope, unit):
    if not valid(unit):
        raise ValueError("Некорректное имя службы")
    return run(["/usr/bin/journalctl", "--" + scope, "--no-pager", "-q",
                "-o", "short-iso", "-n", "80", "-u", unit])[-40000:]


def project_units(scope):
    folder = USER_DIR if scope == "user" else SYSTEM_DIR
    return {p.name for p in folder.glob("*.service") if valid(p.name)
            and (scope == "user" or not p.is_symlink() and not p.name.startswith("snap."))}


def installed(scope):
    rows = run([*ctl(scope), "list-unit-files", "--type=service", "--no-legend"])
    return {s[0]: s[1] for line in rows.splitlines() if len(s := line.split()) >= 2
            and valid(s[0]) and s[1] != "alias"}


def number(value):
    return int(value) if value.isdecimal() and int(value) < 2**63 else None


def service_rows(scope, units, files=None):
    if files is not None:
        loaded = json.loads(run([*ctl(scope), "list-units", "--type=service", "--all", "-o", "json"]))
        states = {d["unit"]: d for d in loaded if valid(d["unit"]) and d["load"] != "not-found"}
        units = units | {n for n, d in states.items() if d["active"] != "inactive"}
        for name in (states.keys() | files.keys()) - units:
            info = states.get(name, {})
            yield dict(key=f"{scope}:{name}", ref=name, kind=scope, name=name[:-8],
                       desc=info.get("description", ""), state="stopped", sub=info.get("sub", "dead"),
                       load=info.get("load", ""), mode=files.get(name, ""),
                       auto=autostart(files.get(name, "")))
    yield from inspect_units(scope, units)


def autostart(mode):
    return mode.startswith("enabled") if mode in ("enabled", "enabled-runtime", "disabled") else None


def project_folder(scope, directory, fragment):
    home = Path.home()
    if directory and directory not in (str(home), "/"):
        return directory
    if not fragment or scope != "user":
        return ""
    unit = Path(fragment)
    try:
        # Linked units often live next to their app, even without WorkingDirectory.
        if unit.is_symlink() and unit.resolve().is_relative_to(home):
            return str(unit.resolve().parent)
        if unit.parent != USER_DIR or not unit.is_file():
            return ""
        for line in unit.read_text(errors="replace").splitlines():
            if not line.startswith("ExecStart="):
                continue
            for arg in shlex.split(line.partition("=")[2].replace("%h/", str(home) + "/")):
                path = Path(arg)
                if not path.is_relative_to(home) or not path.is_file():
                    continue
                rel = path.relative_to(home)
                if rel.parts[0].startswith("."):
                    continue
                for folder in path.parents:
                    if folder.name in (".venv", "venv"):
                        return str(folder.parent)
                return str(path.parent)
    except (ValueError, OSError, RuntimeError):
        pass
    return ""


def open_folder(directory):
    if not directory or not Path(directory).is_absolute():
        raise ValueError("Для этого проекта нет локальной папки")
    folder = Path(directory).resolve()
    if not folder.is_dir():
        raise ValueError("Папка не найдена на этом компьютере")
    run(["/usr/bin/gio", "open", folder.as_uri()])


def inspect_units(scope, units):
    if not units:
        return []
    output = run([*ctl(scope), "show", "-p", PROPS, "--", *sorted(units)])
    result = []
    for block in output.strip().split("\n\n"):
        p = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        name = p.get("Id", "")
        if not valid(name):
            continue
        load, state, sub = p["LoadState"], p["ActiveState"], p["SubState"]
        if load in ("not-found", "error", "bad-setting"):
            status = "missing"
        elif state == "failed" or sub == "auto-restart":
            status = "failed"
        elif state == "active":
            status = "done" if sub == "exited" else "running"
        elif state == "inactive":
            status = "stopped"
        else:
            status = "changing"
        active = status in ("running", "done")
        mode = p.get("UnitFileState", "")
        directory = p.get("WorkingDirectory", "").lstrip("!")
        directory = project_folder(scope, directory, p.get("FragmentPath", ""))
        started = number(p.get("ActiveEnterTimestampMonotonic", ""))
        result.append(dict(
            key=f"{scope}:{name}", ref=name, kind=scope, name=name[:-8],
            desc=p.get("Description", ""), state=status, sub=sub, load=load,
            auto=autostart(mode),
            mode=mode, path=directory, file=p.get("FragmentPath", ""),
            uptime=max(0, int(time.monotonic() - started / 1e6)) if active and started else None,
            memory=number(p.get("MemoryCurrent", "")) if active else None,
            counter=number(p.get("CPUUsageNSec", "")) if active else None,
            code=p.get("ExecMainStatus", ""), signal=p.get("ExecMainCode") in ("2", "3"),
            reason=p.get("Result", ""), restarts=p.get("NRestarts"), pid=p.get("MainPID")
        ))
    return result


def preferences():
    data = {}
    errors = []
    try:
        if (PREFS / "projects.toml").exists():
            doc = tomllib.loads((PREFS / "projects.toml").read_text())
            for key, entry in doc.get("project", {}).items():
                kind, _, ref = key.partition(":")
                if not ((kind in ("system", "user") and valid(ref)) or
                        (kind == "docker" and re.fullmatch(r"[a-zA-Z0-9_.-]+", ref))):
                    errors.append("Некорректная цель " + key)
                    continue
                data[key] = {"project": True, **entry}
        if (PREFS / "choices.json").exists():
            for key, entry in json.loads((PREFS / "choices.json").read_text()).items():
                data.setdefault(key, {}).update(entry)
    except (ValueError, TypeError, OSError, AttributeError) as e:
        errors.append("Настройки Реле · " + str(e))
    return data, errors


def save_choice(key, changes):
    PREFS.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = PREFS / "choices.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    entry = data.setdefault(key, {})
    for field in ("pin", "project", "name"):
        if field in changes:
            value = changes[field]
            if field == "name":
                value = str(value).strip()[:90]
                if not value:
                    entry.pop(field, None)
                    continue
            elif not isinstance(value, bool):
                raise ValueError("Некорректная настройка")
            entry[field] = value
    with tempfile.NamedTemporaryFile(mode="w", dir=PREFS, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, path)


def single_line(s):
    if not s or any(ord(c) < 32 or ord(c) == 127 for c in s):
        raise ValueError("Заполните все поля без переносов строк")
    return s


def unit_text(title, directory, command):
    title = single_line(title.strip())
    directory = Path(single_line(directory.strip())).expanduser().resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Укажите папку проекта")
    args = shlex.split(single_line(command.strip()))
    if not args or not args[0]:
        raise ValueError("Укажите исполняемый файл")
    exe = args[0]
    if "/" in exe:
        exe = str((directory / Path(exe).expanduser()).absolute())
    resolved = shutil.which(exe)
    if not resolved:
        raise ValueError("Программа не найдена или недоступна для запуска · " + exe)
    # Keep virtualenv symlinks intact. systemd interprets % even inside quotes.
    args[0] = os.path.abspath(resolved)
    single_line(str(directory))
    single_line(args[0])
    if str(directory).endswith("\\") or title.endswith("\\"):
        raise ValueError("Путь и название не могут заканчиваться обратной косой чертой")
    def quote(arg):
        return '"' + arg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'
    return ("[Unit]\nDescription=" + title.replace("%", "%%") +
            "\n\n[Service]\nType=exec\nWorkingDirectory=" + str(directory).replace("%", "%%") +
            "\nExecStart=:" + " ".join(map(quote, args)) +
            "\n\n[Install]\nWantedBy=default.target\n")


def register(slug, title, directory, command):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", slug):
        raise ValueError("ID должен содержать от 1 до 63 латинских строчных букв, цифр, _ или -")
    text = unit_text(title, directory, command)
    USER_DIR.mkdir(parents=True, exist_ok=True)
    path = USER_DIR / ("rele-" + slug + ".service")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Этот ID уже занят")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        run([*ctl("user"), "daemon-reload"])
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return "user:" + path.name


def suggestions(known):
    """Offer local entry points on demand. Never import or run discovered code."""
    roots = {Path(__file__).resolve().parent.parent}
    if shutil.which("xdg-user-dir"):
        desktop = Path(run(["xdg-user-dir", "DESKTOP"]).strip())
        if desktop.is_absolute() and desktop != Path.home():
            roots.add(desktop)
    options = []
    for root in roots:
        for folder in root.glob("*"):
            if (folder.name.startswith(".") or folder.is_symlink() or not folder.is_dir()
                    or str(folder) in known or folder == Path(__file__).resolve().parent):
                continue
            command = ""
            for entry in ("main.py", "bot.py", "app.py"):
                if (folder / entry).is_file():
                    exe = ".venv/bin/python" if (folder / ".venv/bin/python").is_file() else "python3"
                    command = exe + " " + entry
                    break
            package = folder / "package.json"
            if not command and package.is_file() and not package.is_symlink():
                try:
                    if package.stat().st_size <= 262144:
                        scripts = json.loads(package.read_bytes()).get("scripts", {})
                        if "start" in scripts:
                            command = "npm start"
                        elif "dev" in scripts:
                            command = "npm run dev"
                except (ValueError, OSError, TypeError, AttributeError):
                    pass
            if not command and not any((folder / f).is_file() for f in
                                       ("pyproject.toml", "package.json", "Cargo.toml", "go.mod")):
                continue
            slug = re.sub("[^a-z0-9_-]+", "-", folder.name.lower()).strip("_-")[:63]
            options.append(dict(title=folder.name, directory=str(folder), command=command, slug=slug))
    return sorted(options, key=lambda x: x["title"].casefold())
