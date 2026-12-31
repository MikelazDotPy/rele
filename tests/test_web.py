import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.catalog import Catalog
from backend.interface import document
from backend.services import project_folder
from backend.web import Server


class WebTest(unittest.TestCase):
    def setUp(self):
        self.server = Server(0)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .03},
                         daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.host = f"localhost:{self.server.server_port}"
        self.headers = {"Origin": "http://" + self.host, "Content-Type": "application/json"}

    def fetch(self, data=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            if data is None:
                conn.request("GET", "/", headers={"Host": self.host, **headers})
            else:
                conn.request("POST", "/rpc", json.dumps(data),
                             headers={"Host": self.host, **self.headers, **headers})
            res = conn.getresponse()
            return res.status, res.read().decode()
        finally:
            conn.close()

    def test_allowed_session(self):
        status, html = self.fetch()
        self.assertEqual(status, 200)
        key = re.search('name="rele-session" content="([^"]+)"', html)[1]
        headers = {"X-Rele-Session": key}
        msg = {"method": "snapshot", "params": {}}
        with patch.object(Catalog, "snapshot", return_value={"rows": []}):
            self.assertEqual(self.fetch(msg)[0], 410)
            status, body = self.fetch(msg, **headers)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["value"]["rows"], [])
            self.assertEqual(self.fetch({"method":"close","params":{}}, **headers)[0], 204)
            self.assertEqual(self.fetch(msg, **headers)[0], 410)

    def test_reject_foreign_requests(self):
        self.assertEqual(self.fetch(Host="other.local")[0], 403)
        with patch("backend.web.same_user", return_value=False):
            self.assertEqual(self.fetch()[0], 403)
        msg = {"method":"snapshot","params":{}}
        for changes in ({"Origin":"https://other.invalid"}, {"Content-Type":"text/plain"},
                        {"Sec-Fetch-Site":"cross-site"}):
            self.assertEqual(self.fetch(msg, **changes)[0], 403)

    def test_desktop_still_offline(self):
        html = document()
        self.assertIn("connect-src 'none'", html)
        self.assertIn('name="rele-session" content=""', html)


class DirectoryTest(unittest.TestCase):
    def test_only_known_folder_is_opened(self):
        with tempfile.TemporaryDirectory(prefix="Реле тест ") as d:
            c = Catalog()
            c.known["user:demo.service"] = {"path":d}
            with patch("backend.services.run") as run:
                c.request("open_folder", {"key":"user:demo.service","path":"/tmp"})
                run.assert_called_once_with(["/usr/bin/gio", "open",Path(d).as_uri()])
                with self.assertRaises(ValueError):
                    c.request("open_folder", {"key":"user:missing.service"})
            c.known["user:demo.service"]["path"] = "https://example.org"
            with self.assertRaises(ValueError):
                c.request("open_folder", {"key":"user:demo.service"})

    def test_linked_user_unit(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d) / "project"
            project.mkdir()
            source = project / "demo.service"
            source.touch()
            unit = Path(d) / source.name
            unit.symlink_to(source)
            with patch.object(Path, "home",return_value=Path(d)):
                self.assertEqual(project_folder("user", "", str(unit)), str(project))
                self.assertEqual(project_folder("user", "/tmp", str(unit)), "/tmp")
