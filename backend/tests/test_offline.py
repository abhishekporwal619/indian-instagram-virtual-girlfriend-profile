"""H1/S1: full generation runs with egress denied and asserts zero external requests."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from sqlmodel import Session

from app import netguard
from app.db import get_engine
from app.models import ContentItem


class _StubLLM(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        body = json.dumps({
            "choices": [{"message": {"content": (
                "A quiet caption.\n\n"
                "I'm an AI-generated character — fictional, openly labeled."
            )}}]
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_full_generation_with_egress_denied(persona):
    netguard.BLOCKED_ATTEMPTS.clear()
    server = HTTPServer(("127.0.0.1", 0), _StubLLM)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        from app.config import get_settings, reload_settings

        old_url = get_settings().llm_base_url
        get_settings().llm_base_url = f"http://127.0.0.1:{port}/v1"
        svc = None
        try:
            from app.services.content_service import ContentService

            svc = ContentService()
            ids = svc.generate(persona.slug, "caption", prompt="market run", actor="user")
        finally:
            get_settings().llm_base_url = old_url
        assert ids
        with Session(get_engine()) as s:
            assert s.get(ContentItem, ids[0]).status == "draft"
        # the generation used only loopback; nothing external was attempted
        assert netguard.BLOCKED_ATTEMPTS == []
    finally:
        server.shutdown()
