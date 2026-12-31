"""Opt-in real service lifecycle. Only touches a fresh randomly named test unit."""
import sys
import time
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import services as sd
from backend.catalog import Catalog

def smoke():
    slug = "qa-" + uuid.uuid4().hex[:12]
    name = "rele-" + slug + ".service"
    path = sd.USER_DIR / name
    # The second invocation exits unsuccessfully to exercise diagnostics.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="rele тест ") as d:
        script = Path(d) / "check.py"
        script.write_text('''from pathlib import Path
import sys,time
print("QA-RELE",flush=True)
assert sys.argv[1:] == ["two words", "100%", "$HOME"]
if Path("fail").exists():
    sys.exit(7)
time.sleep(120)
''')
        key = sd.register(slug, "Реле QA 100%", d, '/usr/bin/python3 check.py "two words" 100% $HOME')
        c = Catalog()

        def request(op):
            return c.request("action", {"key":key, "op":op})

        def read():
            state = c.snapshot()
            assert not state["errors"], state["errors"]
            r = c.known[key]
            print(r["state"], r["auto"], r["cpu"], r["memory"], r["reason"], r["code"])
            return r
        try:
            assert read()["state"] == "stopped"
            request("start")
            time.sleep(.25)
            first = read()
            assert first["state"] == "running" and first["memory"]
            assert read()["cpu"] is not None
            request("restart")
            time.sleep(.25)
            assert read()["pid"] != first["pid"]
            request("enable")
            assert read()["auto"]
            request("disable")
            assert not read()["auto"]
            request("stop")
            assert read()["state"] == "stopped"
            Path(d, "fail").touch()
            request("start")
            time.sleep(.4)
            r = read()
            assert r["state"] == "failed" and r["code"] == "7"
            assert "QA-RELE" in request("logs")
        finally:
            sd.unit_action("user",name,"stop")
            sd.unit_action("user",name,"disable")
            path.unlink()
            sd.run([*sd.ctl("user"), "daemon-reload"])
            assert not path.exists()
            print("Temporary service removed")

if __name__ == "__main__":
    smoke()
