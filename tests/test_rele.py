import http.server
import json
import os
from pathlib import Path
import socketserver
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend import containers, services
from backend.catalog import Catalog


class Units(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for key in ("USER_DIR", "PREFS"):
            p = patch.object(services, key, self.root)
            p.start()
            self.addCleanup(p.stop)

    def test_create_once(self):
        with patch.object(services, "run") as call:
            key = services.register("demo", "Проект", str(self.root), 'true "a b"')
            self.assertEqual(call.call_args.args[0][-1], "daemon-reload")
            self.assertEqual(key, "user:rele-demo.service")
            self.assertIn("rele-demo.service",services.project_units("user"))
            with self.assertRaises(ValueError):
                services.register("demo", "Не менять", str(self.root), "false")
        self.assertIn("Проект", (self.root / "rele-demo.service").read_text())

    def test_reject_injection(self):
        for name in ("../outside", "-foo", "a\n[Install]"):
            with self.assertRaises(ValueError):
                services.register(name, "A", str(self.root), "true")
        for value in ("A\nExecStart=/bin/test", "A\\"):
            with self.assertRaises(ValueError):
                services.unit_text(value, str(self.root), "true")
        for name in ("*", "../x.service", "@.service", "a.service --all"):
            with self.assertRaises(ValueError):
                services.unit_action("user",name,"start")

    def test_settings(self):
        cfg = self.root / "projects.toml"
        cfg.write_text('[project."system:abc.service"]\nname="Демо"\npin=true\n')
        services.save_choice("system:abc.service", {"pin":False})
        prefs, errors = services.preferences()
        self.assertFalse(errors)
        self.assertEqual(prefs["system:abc.service"],dict(project=True, pin=False, name="Демо"))
        cfg.write_text('broken =')
        self.assertTrue(services.preferences()[1])

    def test_discovery_and_metrics(self):
        (self.root / "x.service").touch()
        c = Catalog()
        with patch.object(services, "SYSTEM_DIR", self.root / "none"), patch.object(c.engine,"rows",return_value=[]), patch.object(services,"run") as run:
            def output(counter):
                return ("Id=x.service\nLoadState=loaded\nActiveState=active\nSubState=running\n"
                        f"CPUUsageNSec={counter}\nMemoryCurrent=4096\nUnitFileState=disabled\n")
            run.return_value=output(0)
            with patch("time.monotonic",return_value=1):
                self.assertIsNone(c.snapshot()["rows"][0]["cpu"])
            run.return_value=output(500000000)
            with patch("time.monotonic",return_value=3):
                row=c.snapshot()["rows"][0]
                self.assertEqual(row["cpu"],25.0)
                self.assertEqual(row["memory"],4096)
                self.assertTrue(row["project"])
            with self.assertRaises(ValueError):
                c.request("action", {"key":"system:unknown.service","op":"start"})


CID = "a"*64


class API(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send(self, data):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/version":
            self.send({"ApiVersion":"1.51"})
        elif self.path == "/v1.51/containers/json?all=1":
            self.send([dict(Id=CID, Names=["/demo"], Image="test", State="running",
                            Labels={"com.docker.compose.project":"demo-app"})])
        elif self.path == "/v1.51/containers/"+CID+"/json":
            self.send(dict(State=dict(Pid=os.getpid(),ExitCode=0,StartedAt="2026-01-01T10:00:00.123456789Z"),
                           HostConfig={"RestartPolicy":{"Name":"unless-stopped"}},
                           Config={"Env":["PRIVATE=never-export-this"]}))
        elif "/logs?" in self.path:
            self.send(b"\x01\0\0\0\0\0\0\x04demo\x02\0\0\0\0\0\0\x02!!")
        else:
            self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.calls.append((self.path, data))
        self.send({})


class Docker(unittest.TestCase):
    def test_local_socket(self):
        self.exercise(False)

    @unittest.skipUnless(Path("/usr/bin/socat").exists(),"socat")
    def test_authorized_pipe_transport_without_privileges(self):
        self.exercise(True)

    def exercise(self, pipe):
        with tempfile.TemporaryDirectory() as d:
            sock = str(Path(d) / 'docker.sock')
            with socketserver.UnixStreamServer(sock,API) as server:
                server.calls = []
                threading.Thread(target=server.serve_forever,daemon=True).start()
                client = containers.Engine()
                popen = subprocess.Popen
                def simulate_auth(args, **kw):
                    self.assertEqual(args[:2],["/usr/bin/pkexec","/usr/bin/socat"])
                    return popen(args[1:], **kw)
                try:
                    with patch.object(containers, "SOCKET", sock),patch.object(subprocess,"Popen",simulate_auth):
                        row = client.rows(authorize=pipe)[0]
                        self.assertTrue(row["auto"])
                        self.assertEqual(row["compose"],"demo-app")
                        self.assertNotIn("never-export-this", json.dumps(row))
                        self.assertEqual(client.operate(CID,"logs"),"demo!!")
                        for op in ("start","restart","stop","disable","enable","unpause"):
                            client.rows()
                            client.operate(CID,op)
                        self.assertEqual([x.rsplit("/",1)[1] for x,_ in server.calls],
                                         ["start","restart","stop","update","update","unpause"])
                        self.assertEqual(server.calls[3][1]["RestartPolicy"]["Name"],"no")
                        self.assertEqual(server.calls[4][1]["RestartPolicy"]["Name"],"unless-stopped")
                finally:
                    client.close()
                    server.shutdown()


if __name__ == "__main__":
    unittest.main()
