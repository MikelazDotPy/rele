"""Shared paths for the browser, desktop and command-line interfaces."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
LAUNCHER = ROOT / "bin" / "rele"
