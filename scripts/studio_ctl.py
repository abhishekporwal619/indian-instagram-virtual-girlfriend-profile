#!/usr/bin/env python
"""Idempotent, localhost-only controller for the studio stack.

Starts each service only when its port is empty, launches it detached with
logs under logs/, and verifies liveness over HTTP. Used by
scripts/start_studio.sh and by the Windows keep-alive scheduled task.

No cloud calls: every endpoint below is 127.0.0.1 (GUARDRAILS H1).
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
LOGDIR = ROOT / "logs"
PIDDIR = LOGDIR / "pids"

PY = ROOT / ".venv" / "Scripts" / "pythonw.exe"
if not PY.exists():
    PY = ROOT / ".venv" / "Scripts" / "python.exe"
COMFY_ROOT = LOCAL / "Comfy-Desktop" / "ComfyUI-Installs" / "ComfyUI"
COMFY_PY = COMFY_ROOT / "standalone-env" / "python.exe"
GGUF = LOCAL / "hermes" / "models" / "Qwen3.5-9B-Q4_K_M.gguf"
LLM_KEY = ROOT / "data" / ".studio_llm_key"
TTS_PY = ROOT / "models" / "chatterbox" / ".venv" / "Scripts" / "python.exe"
# Kokoro lives in its own venv (CPU torch + misaki + pyworld ≈ 1 GB) so it never drags
# the app venv's dependency set around. scripts/bootstrap_kokoro.sh creates it.
KOKORO_PY = ROOT / "models" / "kokoro" / ".venv" / "Scripts" / "python.exe"
# IndicF5 likewise: it pins its own torch plus the ai4bharat fork of f5_tts and a 1.4 GB
# checkpoint. The stack is shared with the audition workbench, so its home is
# configurable (STUDIO_INDICF5_HOME) and defaults to the workbench checkout.
INDICF5_HOME = Path(os.environ.get("STUDIO_INDICF5_HOME", r"C:/HERMES/chatterbox-spike/f5"))
INDICF5_PY = Path(os.environ.get(
    "STUDIO_INDICF5_PY", str(INDICF5_HOME / ".." / "f5-venv" / "Scripts" / "python.exe")
)).resolve()
INDICF5_WEIGHTS = INDICF5_HOME / "weights" / "indicf5-orig.safetensors"
INDICF5_FORK = INDICF5_HOME / "indicf5_repo" / "f5_tts"
TTS_WEIGHTS = ROOT / "models" / "chatterbox" / "weights"
TTS_REQUIRED = ("ve.pt", "t3_mtl23ls_v2.safetensors", "s3gen.pt",
                "grapheme_mtl_merged_expanded_v1.json", "conds.pt", "Cangjie5_TC.json")

_llama_candidates = sorted((LOCAL / "hermes" / "tools").glob("llamacpp-*/llama-server.exe"))
LLAMA_EXE = _llama_candidates[0] if _llama_candidates else (LOCAL / "hermes" / "tools" / "llamacpp-cuda-12144-win32-x64" / "llama-server.exe")

SERVICES: dict[str, dict] = {
    "llm": {
        "port": 18435,
        "probe": "/health",
        "cwd": str(GGUF.parent),
        "cmd": [str(LLAMA_EXE), "-m", str(GGUF), "--host", "127.0.0.1",
                "--port", "18435", "--api-key-file", str(LLM_KEY),
                "--alias", "studio-llm", "-ngl", "0", "-c", "8192"],
        "timeout": 180,
    },
    "comfy": {
            "port": 8188,
            "probe": "/system_stats",
            "cwd": str(COMFY_ROOT),
            "cmd": [str(COMFY_PY), "ComfyUI/main.py", "--listen", "127.0.0.1",
                    "--port", "8188", "--lowvram", "--disable-auto-launch"],
            "timeout": 240,
        },
        "tts": {
            # Optional expressive voice: loopback only, model loaded lazily on first render.
            # Skipped cleanly (not failed) until scripts/bootstrap_chatterbox.sh has run.
            "port": 8001,
            "probe": "/health",
            "cwd": str(ROOT),
            "cmd": [str(TTS_PY), str(ROOT / "scripts" / "chatterbox_server.py")],
            "timeout": 30,
            "optional": True,
        },
        "kokoro": {
            # Default voice: warm young-adult female, EN + Hindi, CPU. Model weights are
            # fetched to models/kokoro/hf on first render (~330 MB), not at boot.
            "port": 8002,
            "probe": "/health",
            "cwd": str(ROOT),
            "cmd": [str(KOKORO_PY), str(ROOT / "scripts" / "kokoro_server.py")],
            "timeout": 30,
            "optional": True,
        },
        "indicf5": {
            # Hindi voice: ai4bharat IndicF5 cloned from the studio Hindi reference.
            # Loopback only, model loaded lazily on the first Hindi render.
            # Skipped cleanly (not failed) until scripts/bootstrap_indicf5.sh has run.
            "port": 8003,
            "probe": "/health",
            "cwd": str(ROOT),
            "cmd": [str(INDICF5_PY), str(ROOT / "scripts" / "indicf5_server.py")],
            "env": {"STUDIO_INDICF5_HOME": str(INDICF5_HOME)},
            "timeout": 30,
            "optional": True,
        },
    "backend": {
        "port": 8000,
        "probe": "/api/health",
        "cwd": str(ROOT / "backend"),
        "cmd": [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        "timeout": 120,
    },
    "frontend": {
        "port": 5173,
        "probe": "/",
        "cwd": str(ROOT / "frontend"),
        "cmd": [shutil.which("node") or "node", "node_modules/vite/bin/vite.js",
                "--host", "127.0.0.1", "--port", "5173"],
        "timeout": 90,
    },
}
# RUNBOOK 2. kokoro, indicf5 and tts are all optional loopback voice services; the
# backend routes Hindi to indicf5, English/Hinglish to tts, and falls back to kokoro.
ORDER = ["llm", "comfy", "backend", "indicf5", "kokoro", "tts", "frontend"]


def listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6):
            return True
    except OSError:
        return False


def http_status(port: int, path: str = "/") -> str:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
            return str(r.status)
    except urllib.error.HTTPError as e:
        return str(e.code)  # up, route/auth expected
    except Exception:
        return "down"


def missing_prereqs(name: str) -> list[str]:
    s = SERVICES[name]
    bad = []
    if not Path(s["cmd"][0]).exists() and shutil.which(s["cmd"][0]) is None:
        bad.append(f"missing executable: {s['cmd'][0]}")
    if not Path(s["cwd"]).is_dir():
        bad.append(f"missing working dir: {s['cwd']}")
    if name == "llm" and not GGUF.exists():
        bad.append(f"missing GGUF: {GGUF}")
    if name == "llm" and not LLM_KEY.exists():
        bad.append(f"missing API key file: {LLM_KEY}")
    if name == "kokoro":
        if not KOKORO_PY.is_file():
            bad.append(
                f"missing Kokoro venv: {KOKORO_PY} (run scripts/bootstrap_kokoro.sh)"
            )
    if name == "tts":
        if not TTS_PY.is_file():
            bad.append(f"missing TTS venv: {TTS_PY} (run scripts/bootstrap_chatterbox.sh)")
        missing = [n for n in TTS_REQUIRED if not (TTS_WEIGHTS / n).is_file()]
        if missing:
            bad.append(f"missing Chatterbox weights: {', '.join(missing)}")
    if name == "indicf5":
        if not INDICF5_PY.is_file():
            bad.append(
                f"missing IndicF5 venv: {INDICF5_PY} (run scripts/bootstrap_indicf5.sh)"
            )
        for label, path in (("weights", INDICF5_WEIGHTS), ("f5_tts fork", INDICF5_FORK),
                            ("vocab", INDICF5_HOME / "vocab.txt")):
            if not path.exists():
                bad.append(f"missing IndicF5 {label}: {path}")
    return bad


def start_one(name: str, quiet: bool = False) -> bool:
    s = SERVICES[name]
    port = s["port"]
    if listening(port):
        if not quiet:
            print(f"[SKIP] {name}: port {port} already listening")
        return True
    bad = missing_prereqs(name)
    if bad:
        if s.get("optional"):
            print(f"[SKIP] {name}: optional — " + "; ".join(bad))
            return True
        print(f"[FAIL] {name}: " + "; ".join(bad), file=sys.stderr)
        return False
    LOGDIR.mkdir(parents=True, exist_ok=True)
    PIDDIR.mkdir(parents=True, exist_ok=True)
    out = open(LOGDIR / f"{name}.log", "ab", buffering=0)
    child_env = {**os.environ, **s["env"]} if s.get("env") else None
    try:
        if os.name == "nt":
            proc = subprocess.Popen(
                s["cmd"], cwd=s["cwd"], stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.STDOUT, close_fds=True, env=child_env,
                # CREATE_NO_WINDOW and DETACHED_PROCESS are mutually exclusive;
                # using both on Windows lets a console host (Windows Terminal)
                # still open a visible window for each service.
                creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP
                               | subprocess.CREATE_NO_WINDOW),
            )
        else:
            proc = subprocess.Popen(
                s["cmd"], cwd=s["cwd"], stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.STDOUT, close_fds=True, env=child_env,
            )
    except Exception as exc:
        print(f"[FAIL] {name}: launch error: {exc}", file=sys.stderr)
        return False
    (PIDDIR / f"{name}.pid").write_text(str(proc.pid))
    deadline = time.time() + s["timeout"]
    while time.time() < deadline:
        if listening(port):
            status = http_status(port, s["probe"])
            print(f"[ OK ] {name}: pid={proc.pid} port={port} HTTP={status}")
            return True
        if proc.poll() is not None and not listening(port):
            print(f"[FAIL] {name}: process exited rc={proc.returncode}; see logs/{name}.log", file=sys.stderr)
            return False
        time.sleep(2)
    print(f"[FAIL] {name}: port {port} never opened; see logs/{name}.log", file=sys.stderr)
    return False


def status() -> int:
    print(f"{'service':10s} {'port':>6s} {'listen':>8s} {'http':>6s}  pid")
    for name in ORDER:
        s = SERVICES[name]
        pidf = PIDDIR / f"{name}.pid"
        pid = pidf.read_text().strip() if pidf.exists() else "-"
        print(f"{name:10s} {s['port']:6d} {listening(s['port'])!s:>8s} "
              f"{http_status(s['port'], s['probe']):>6s}  {pid}")
    return 0


def stop_one(name: str) -> bool:
    pidf = PIDDIR / f"{name}.pid"
    if not pidf.exists():
        print(f"[SKIP] {name}: no recorded pid")
        return True
    pid = pidf.read_text().strip()
    if not pid.isdigit():
        print(f"[FAIL] {name}: bad pid file", file=sys.stderr)
        return False
    r = subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True, text=True)
    pidf.unlink(missing_ok=True)
    print(f"[ {'OK' if r.returncode == 0 else 'WARN'} ] {name}: taskkill pid {pid} rc={r.returncode}")
    return r.returncode == 0 or not listening(SERVICES[name]["port"])


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["start", "status", "stop", "restart", "doctor"])
    p.add_argument("services", nargs="*", help="subset of: " + ", ".join(ORDER))
    p.add_argument("--quiet", action="store_true", help="suppress already-running messages")
    a = p.parse_args()
    names = a.services or (ORDER if a.action in ("start", "status", "restart") else ORDER[::-1])

    if a.action == "status":
        return status()
    if a.action == "doctor":
        for name in ORDER:
            bad = missing_prereqs(name)
            label = "OK" if not bad else ("SKIP (optional): " if SERVICES[name].get("optional") else "") + "; ".join(bad)
            print(f"{name}: {label}")
        return status()
    if a.action == "stop":
        return 0 if all(stop_one(n) for n in names) else 1
    if a.action == "restart":
        if not all(stop_one(n) for n in names):
            return 1
        time.sleep(2)
    ok = True
    for name in names:
        ok = start_one(name, a.quiet) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
