"""Desktop launcher for the local AI Instagram Studio.

This opens the existing React UI in a dedicated browser-app window and starts
the local backend if it is not already running. It does NOT automate
instagram.com — the browser window is only the studio control panel.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_URL = "http://127.0.0.1:5173"
BACKEND_HEALTH = "http://127.0.0.1:8000/api/health"
LOG = ROOT / "desktop" / "launcher.log"


def log(message: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n"
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line)
    print(line, end="")


def reachable(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def ensure_stack() -> None:
    if reachable(FRONTEND_URL) and reachable(BACKEND_HEALTH):
        log("studio already running")
        return
    ctl = ROOT / "scripts" / "studio_ctl.py"
    python = ROOT / ".venv" / "Scripts" / "python.exe"
    if not ctl.exists() or not python.exists():
        raise SystemExit(f"missing studio files: {ctl} / {python}")
    log("starting local studio stack")
    subprocess.run([str(python), str(ctl), "start", "--quiet"], cwd=ROOT, check=True)

    for _ in range(60):
        if reachable(FRONTEND_URL) and reachable(BACKEND_HEALTH):
            log("studio is ready")
            return
        time.sleep(1)
    raise SystemExit("studio did not become ready in 60s; see desktop/launcher.log")


def browser_executable() -> str | None:
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return shutil.which("msedge") or shutil.which("chrome")


def main() -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    log("launching AI Instagram Studio desktop window")
    ensure_stack()
    exe = browser_executable()
    if exe:
        # A dedicated profile keeps the studio window out of the owner's normal
        # browsing session and, crucially, keeps its saved geometry/theme from
        # being inherited from a personal Edge window. Separately, Edge ignores
        # --window-size once it has saved a window placement, so the first launch
        # on a fresh profile is what establishes the desktop-sized window.
        profile = Path.home() / "AppData" / "Local" / "AI Instagram Studio" / "browser-profile"
        profile.mkdir(parents=True, exist_ok=True)
        log(f"opening dedicated window with {exe}")
        subprocess.Popen(
            [
                exe,
                f"--app={FRONTEND_URL}",
                f"--user-data-dir={profile}",
                "--window-size=1440,960",
                "--window-position=40,40",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-sync",
                "--disable-features=Translate",
            ],
            cwd=ROOT,
        )
    else:
        import webbrowser

        log("no Edge/Chrome found; falling back to default browser")
        webbrowser.open(FRONTEND_URL)


if __name__ == "__main__":
    main()
