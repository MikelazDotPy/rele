"""Shared single-file interface for GTK and the local HTTP server."""
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parent


def document(session=""):
    nonce = secrets.token_hex(18)
    return ((ROOT / "index.html").read_text()
            .replace("{{nonce}}", nonce)
            .replace("{{session}}", session)
            .replace("{{connect}}", "'self'" if session else "'none'")
            .replace("{{style}}", (ROOT / "style.css").read_text())
            .replace("{{script}}", (ROOT / "ui.js").read_text())
            .replace("{{logo}}", (ROOT / "icon.svg").read_text()))
