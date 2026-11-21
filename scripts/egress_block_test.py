#!/usr/bin/env python3
"""Egress-block proof (task t_a2ada28c / GUARDRAILS H1, S1).

Runs a FULL generation (text → draft) against local-only stub services with the studio's
netguard active, and asserts that **zero** non-loopback connection attempts were made.

It also proves the fail-closed config: a non-loopback model endpoint is rejected at startup.

Exit 0 = proof passed. No admin rights, no real network needed.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


class _StubLLM(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        body = json.dumps({"choices": [{"message": {
            "content": "A quiet caption.\n\nI'm an AI-generated character — fictional, openly labeled."}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="egress_proof_"))
    os.environ["STUDIO_DB_PATH"] = str(tmp / "studio.db")
    os.environ["STUDIO_ASSETS_DIR"] = str(tmp / "assets")
    os.environ["STUDIO_MODELS_DIR"] = str(tmp / "models")
    os.environ["STUDIO_DRY_RUN"] = "true"

    from app import netguard
    from app.config import Settings, get_settings, reload_settings

    results = []

    # 1. fail-closed config
    try:
        Settings(llm_base_url="https://api.openai.com/v1")
        results.append(("non-loopback endpoint rejected at config", False, "accepted an external URL"))
    except ValueError as exc:
        results.append(("non-loopback endpoint rejected at config", True, str(exc)[:60]))

    reload_settings()
    server = HTTPServer(("127.0.0.1", 0), _StubLLM)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    get_settings().llm_base_url = f"http://127.0.0.1:{port}/v1"

    # 2. full generation with the guard active
    netguard.BLOCKED_ATTEMPTS.clear()
    try:
        from app.db import init_db
        from app.main import seed_personas
        from app.models import ContentItem
        from app.services.content_service import ContentService
        from sqlmodel import Session

        from app.db import get_engine

        init_db()
        seed_personas()
        svc = ContentService()
        ids = svc.generate("ananya-iyer", "caption", prompt="the 6 am market run", actor="user")
        with Session(get_engine()) as s:
            item = s.get(ContentItem, ids[0])
            ok = item is not None and item.status == "draft"
        results.append(("full generation completed (text → draft)", bool(ok), f"item {ids[0][:8]}"))
    except Exception as exc:  # noqa: BLE001
        results.append(("full generation completed (text → draft)", False, f"{type(exc).__name__}: {exc}"))
    finally:
        server.shutdown()

    # 3. zero external attempts
    blocked = list(netguard.BLOCKED_ATTEMPTS)
    results.append(("zero non-loopback connection attempts", not blocked,
                    f"{len(blocked)} blocked: {blocked[:3]}"))

    print("=" * 68)
    print(" EGRESS-BLOCK PROOF")
    print("=" * 68)
    all_ok = True
    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name} — {detail}")
        all_ok = all_ok and ok
    print("=" * 68)
    print(" RESULT:", "PASS — generation is local-only" if all_ok else "FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
