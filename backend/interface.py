"""Shared single-file interface for GTK and the local HTTP server."""
import secrets

from . import FRONTEND


def document(session=""):
    nonce = secrets.token_hex(18)
    return ((FRONTEND / "index.html").read_text()
            .replace("{{nonce}}", nonce)
            .replace("{{session}}", session)
            .replace("{{connect}}", "'self'" if session else "'none'")
            .replace("{{style}}", (FRONTEND / "style.css").read_text())
            .replace("{{script}}", (FRONTEND / "ui.js").read_text())
            .replace("{{logo}}", (FRONTEND / "icon.svg").read_text()))
