import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from backend import FRONTEND, LAUNCHER, ROOT, services, web


class LayoutTest(unittest.TestCase):
    def test_cli_from_outside_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([LAUNCHER, "add", "--help"], cwd=folder, check=True,
                           stdout=subprocess.DEVNULL)

    def test_web_unit_uses_checkout_as_working_directory(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(services, "USER_DIR", Path(folder)), \
                patch.object(services, "run"), patch("builtins.print"):
            web.install(1112)
            unit = (Path(folder) / web.SERVICE).read_text()
            self.assertIn(f"WorkingDirectory={ROOT}\n", unit)
            self.assertIn(f'ExecStart=:"{LAUNCHER}" "serve" "--port" "1112"', unit)

    def test_desktop_shortcut(self):
        try:
            from backend import desktop  # optional GTK dependencies
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([LAUNCHER, "install"], cwd=folder, check=True,
                           env={**os.environ, "XDG_DATA_HOME": folder}, stdout=subprocess.DEVNULL)
            file = Path(folder) / "applications" / (desktop.APP + ".desktop")
            self.assertIn(f'Exec="{LAUNCHER}"', file.read_text())
            self.assertIn(f"Icon={FRONTEND}/icon.svg", file.read_text())
            self.assertTrue((FRONTEND / "icon.svg").is_file())
