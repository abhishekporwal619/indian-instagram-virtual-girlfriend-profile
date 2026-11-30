#!/usr/bin/env python
"""Dashboard audit monitor — evidence collection + adjudication by the local LLM.

Why this exists
---------------
The dashboard audit (docs/AUDIT_DASHBOARD_20261130.md) produced findings that are
cheap to regress: a probe path, a proxy rule, a confirmation branch, a colour.
This script re-collects mechanical evidence from the *running* app, then asks the
same local model the studio uses (``studio-llm`` on 127.0.0.1) to adjudicate each
criterion as PASS / FAIL / UNKNOWN with the evidence ids it relied on.

Rules baked in
--------------
* Loopback only. No cloud call, no credential printed (keys are read into memory
  and never written to the evidence bundle, the log or stdout).
* The LLM may not pass a criterion without citing evidence; a malformed or
  evidence-free verdict is downgraded to UNKNOWN, never PASS.
* Nothing here approves, publishes, or schedules anything. Read-only.
* Exit codes: 0 all PASS · 2 any FAIL · 3 any UNKNOWN / LLM unreachable.

Usage
-----
    PYTHONPATH=. .venv/Scripts/python.exe scripts/dashboard_audit_monitor.py
    ... --no-llm        # collect + write evidence only
    ... --json          # print the full report
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "studio.db"
APP_JSX = ROOT / "frontend" / "src" / "App.jsx"
API_JS = ROOT / "frontend" / "src" / "api.js"
CSS = ROOT / "frontend" / "src" / "styles.css"
ENV = ROOT / "backend" / ".env"
LOG = ROOT / "docs" / "AUDIT_MONITOR_LOG.md"
RUNS = ROOT / "data" / "audit_monitor"

CRITERIA = [
    ("C1", "Every pending image approval renders a preview the reviewer can see",
     "Approval queue: 0 stored paths use Windows separators, every pending image "
     "payload exists on disk, and the dashboard origin serves /assets as an image."),
    ("C2", "No batch decision can be executed without the confirmation sheet",
     "Source: handleBatchDecide never calls the API directly; a batch of any size "
     "opens the confirm dialog and only confirmBatchDecide performs it."),
    ("C3", "Health panel distinguishes ok / degraded / down",
     "The LLM probe targets /v1/models, each service carries a semantic status, "
     "the aggregate exposes all_ok + degraded, and llm is not reported as 415."),
    ("C4", "KPI cards show human labels, never raw metric keys",
     "Every metric key the API returns has an entry in METRIC_META, so labels "
     "render as words with a unit instead of snake_case with truncation."),
    ("C5", "Badge text meets WCAG AA (>= 4.5:1)",
     "Token colours give >= 4.5:1 for body-size badge text on their soft background."),
    ("C6", "Sections are deep-linkable and survive reload",
     "App.jsx reads the tab from location.hash on mount and keeps it in sync."),
]

# ---------------------------------------------------------------- evidence ----


def _get(url: str, timeout: float = 4.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - loopback only
            return {"ok": True, "code": r.status, "body": r.read(200_000), "headers": dict(r.headers)}
    except urllib.error.HTTPError as e:
        return {"ok": False, "code": e.code, "body": b"", "headers": dict(e.headers or {})}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": None, "body": b"", "error": type(e).__name__}


def collect() -> tuple[list[dict], dict]:
    ev: list[dict] = []

    def add(eid: str, what: str, value):
        ev.append({"id": eid, "what": what, "value": value})

    # E1 health
    h = _get("http://127.0.0.1:8000/api/system/health")
    if h["ok"]:
        try:
            body = json.loads(h["body"])
            add("E1", "GET /api/system/health", {
                "healthy": body.get("healthy"),
                "all_ok": body.get("all_ok"),
                "degraded": body.get("degraded"),
                "services": {k: {"status": v.get("status"), "code": v.get("code"), "path": v.get("path")}
                             for k, v in (body.get("services") or {}).items()},
            })
        except Exception as e:  # noqa: BLE001
            add("E1", "health payload unparseable", {"error": type(e).__name__})
    else:
        add("E1", "GET /api/system/health failed", {"code": h["code"], "error": h.get("error")})

    # E2 metrics + label map
    m = _get("http://127.0.0.1:8000/api/metrics")
    keys: list[str] = []
    if m["ok"]:
        try:
            rows = json.loads(m["body"])
            keys = [str(r.get("metric")) for r in rows if isinstance(r, dict) and r.get("metric")]
        except Exception as e:  # noqa: BLE001
            add("E2", "metrics payload unparseable", {"error": type(e).__name__})
    src = APP_JSX.read_text(encoding="utf-8", errors="replace") if APP_JSX.exists() else ""
    meta_block = ""
    if "const METRIC_META" in src:
        meta_block = src.split("const METRIC_META", 1)[1].split("};", 1)[0]
    # Keys may be written bare (content_total:) or quoted ("safety_blocks.nsfw":).
    unmapped = [k for k in keys if k and f"{k}:" not in meta_block and f'"{k}"' not in meta_block]
    add("E2", "metric keys vs METRIC_META", {"keys": keys, "unmapped": unmapped,
                                            "has_map": bool(meta_block)})

    # E3 queue paths + files
    q = {}
    if DB.exists():
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        cur = con.cursor()
        cur.execute("SELECT COUNT(*) FROM approvalqueue WHERE status='pending'")
        pending = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM contentitem WHERE payload_path LIKE ?", ("%\\%",))
        backslash = cur.fetchone()[0]
        cur.execute("""SELECT ci.kind, ci.payload_path FROM approvalqueue a
                       JOIN contentitem ci ON ci.id = a.content_item_id
                       WHERE a.status='pending'""")
        rows = cur.fetchall()
        con.close()
        images = [(k, p) for k, p in rows if k == "image" and p]
        missing = [p for _, p in images if not (ROOT / p).exists()]
        q = {"pending": pending, "backslash_paths": backslash,
             "pending_images": len(images), "missing_on_disk": len(missing),
             "missing_examples": missing[:3]}
    add("E3", "pending queue rows vs files on disk", q)

    # E4 asset serving through the dashboard origin
    sample = None
    if q.get("pending_images"):
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        cur = con.cursor()
        cur.execute("""SELECT ci.payload_path FROM approvalqueue a
                       JOIN contentitem ci ON ci.id = a.content_item_id
                       WHERE a.status='pending' AND ci.kind='image' AND ci.payload_path <> ''
                       LIMIT 1""")
        row = cur.fetchone()
        con.close()
        sample = row[0] if row else None
    asset = {}
    if sample:
        rel = re.sub(r"^/?assets/", "", sample.replace("\\", "/"))
        for origin in ("http://127.0.0.1:8000", "http://127.0.0.1:5173"):
            r = _get(f"{origin}/assets/{rel}")
            asset[origin] = {"code": r["code"],
                             "content_type": (r["headers"].get("content-type") or r["headers"].get("Content-Type"))}
        asset["sample"] = sample
    add("E4", "GET /assets/<payload> from API and dashboard origin", asset)

    # E5 source invariants
    batch_fn = ""
    if "const handleBatchDecide" in src:
        batch_fn = src.split("const handleBatchDecide", 1)[1].split("const confirmBatchDecide", 1)[0]
    add("E5", "batch decision source", {
        "has_ten_item_threshold": "> 10" in batch_fn,
        "opens_confirm_dialog": "setShowConfirmDialog(true)" in batch_fn,
        "direct_api_call": bool(re.search(r"await batch\(", batch_fn)),
        "confirm_handler_performs_call": "await batch(" in src.split("const confirmBatchDecide", 1)[-1][:600]
        if "const confirmBatchDecide" in src else False,
        "hash_sync": "location.hash" in src and "replaceState" in src,
        "asset_normalises_backslashes": "replace(/\\\\/g" in (API_JS.read_text(encoding="utf-8", errors="replace") if API_JS.exists() else ""),
    })

    # E6 colours with measured ratio
    css = CSS.read_text(encoding="utf-8", errors="replace") if CSS.exists() else ""

    def token(name: str) -> str | None:
        mm = re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})", css)
        return mm.group(1) if mm else None

    def lum(hexv: str) -> float:
        r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5))
        f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4  # noqa: E731
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

    def ratio(a: str, b: str) -> float:
        la, lb = lum(a), lum(b)
        hi, lo = max(la, lb), min(la, lb)
        return round((hi + 0.05) / (lo + 0.05), 2)

    ok, ok_soft = token("ok"), token("ok-soft")
    blue = re.search(r"\.tag\.blue\s*\{[^}]*color:\s*(#[0-9a-fA-F]{6})", css)
    accent_soft = token("accent-soft")
    colours = {
        "ok": ok, "ok_soft": ok_soft,
        "ok_ratio": ratio(ok, ok_soft) if ok and ok_soft else None,
        "tag_blue": blue.group(1) if blue else None,
        "tag_blue_ratio": ratio(blue.group(1), accent_soft) if blue and accent_soft else None,
        "amber_present": ".tag.amber" in css,
    }
    add("E6", "badge colours and measured contrast", colours)

    return ev, {"keys": keys, "queue": q, "colours": colours, "services": next(
        (e["value"] for e in ev if e["id"] == "E1"), None)}


# ------------------------------------------------------------------- llm -----


def _env_value(name: str) -> str | None:
    if not ENV.exists():
        return None
    for line in ENV.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == name:
            return v.strip().strip('"').strip("'")
    return None


def ask_llm(evidence: list[dict], timeout: float = 240.0) -> dict | None:
    base = _env_value("STUDIO_LLM_BASE_URL") or "http://127.0.0.1:18435/v1"
    model = _env_value("STUDIO_LLM_MODEL") or "studio-llm"
    key = _env_value("STUDIO_LLM_API_KEY")

    checklist = "\n".join(f"- {cid}: {title} — {hint}" for cid, title, hint in CRITERIA)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": (
                "You are a skeptical release auditor. You judge only from the evidence JSON given. "
                "For each criterion answer PASS only if the evidence directly shows the criterion holds; "
                "FAIL if it shows it does not; UNKNOWN if the evidence is absent or ambiguous. "
                "Never infer a PASS from intent, comments, or naming. Cite the evidence ids you used. "
                "Reply with JSON only, no prose, no markdown fence: "
                '{"verdicts":[{"id":"C1","verdict":"PASS|FAIL|UNKNOWN","evidence":["E3"],"reason":"<=200 chars"}],'
                '"overall":"<=200 chars"}'
            )},
            {"role": "user", "content": "CRITERIA:\n" + checklist + "\n\nEVIDENCE:\n"
             + json.dumps(evidence, ensure_ascii=False)},
        ],
        "max_tokens": 1400,
        "temperature": 0,
        # This checkpoint is a reasoning model: with thinking on, a prompt this
        # size fills the whole completion budget with reasoning_content and
        # returns an empty answer (observed: 600/600 tokens, content "").
        # llama.cpp honours this per-request switch, so the monitor gets a
        # direct JSON answer in ~2s instead of a truncated monologue.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {key}"} if key else {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - loopback only
            data = json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}

    choice = (data.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content") or ""
    if not content.strip() and choice.get("finish_reason") == "length":
        # Thinking slipped through (older server, different template): retry once
        # with a budget big enough for reasoning + answer.
        payload["max_tokens"] = 4000
        payload.pop("chat_template_kwargs", None)
        req2 = urllib.request.Request(
            base.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {key}"} if key else {})},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req2, timeout=timeout) as r:  # noqa: S310
                data = json.loads(r.read())
            choice = (data.get("choices") or [{}])[0]
            content = (choice.get("message") or {}).get("content") or ""
        except Exception as e:  # noqa: BLE001
            return {"error": f"retry failed: {type(e).__name__}: {e}"}
    raw = content.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < 0:
        return {"error": "no JSON in reply", "raw": content[:400]}
    try:
        parsed = json.loads(raw[start:end + 1])
    except Exception as e:  # noqa: BLE001
        return {"error": f"unparseable JSON ({type(e).__name__})", "raw": content[:400]}

    known = {c[0] for c in CRITERIA}
    ev_ids = {e["id"] for e in evidence}
    verdicts = []
    for v in parsed.get("verdicts") or []:
        cid = str(v.get("id", "")).upper()
        verdict = str(v.get("verdict", "")).upper()
        cited = [c for c in (v.get("evidence") or []) if c in ev_ids]
        reason = str(v.get("reason", ""))[:300]
        if cid not in known:
            continue
        if verdict not in {"PASS", "FAIL", "UNKNOWN"}:
            verdict, reason = "UNKNOWN", f"invalid verdict from model ({verdict or 'blank'}); {reason}"
        if verdict == "PASS" and not cited:
            verdict, reason = "UNKNOWN", "PASS without citing evidence; downgraded"
        verdicts.append({"id": cid, "verdict": verdict, "evidence": cited, "reason": reason})
    missing = known - {v["id"] for v in verdicts}
    for cid in sorted(missing):
        verdicts.append({"id": cid, "verdict": "UNKNOWN", "evidence": [],
                         "reason": "model returned no verdict for this criterion"})
    verdicts.sort(key=lambda v: v["id"])
    return {"verdicts": verdicts, "overall": str(parsed.get("overall", ""))[:300],
            "usage": data.get("usage")}


# ------------------------------------------------------------------ report ---


def write_log(run: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"\n## {run['started_at']} — {'PASS' if run['exit_code'] == 0 else 'ATTENTION'}\n"]
    lines.append(f"- model: `{run.get('model', 'n/a')}` · evidence ids: "
                 f"{', '.join(e['id'] for e in run['evidence'])}\n")
    for v in run.get("verdicts") or []:
        mark = {"PASS": "✅", "FAIL": "❌", "UNKNOWN": "❔"}.get(v["verdict"], "•")
        ev = ", ".join(v.get("evidence") or []) or "—"
        lines.append(f"- {mark} **{v['id']} {v['verdict']}** (evidence: {ev}) — {v['reason']}\n")
    if run.get("overall"):
        lines.append(f"\n> {run['overall']}\n")
    header = "" if LOG.exists() else ("# Dashboard audit monitor log\n\n"
                                      "Append-only verdicts from `scripts/dashboard_audit_monitor.py`.\n"
                                      "Each run re-collects evidence from the running app and asks the\n"
                                      "local `studio-llm` to adjudicate; UNKNOWN is not a pass.\n")
    with LOG.open("a", encoding="utf-8") as fh:
        if header:
            fh.write(header)
        fh.writelines(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="collect evidence only")
    ap.add_argument("--json", action="store_true", help="print the report JSON")
    args = ap.parse_args()

    started = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    evidence, summary = collect()
    run = {"started_at": started, "evidence": evidence, "summary": summary,
           "criteria": [{"id": c, "title": t, "hint": h} for c, t, h in CRITERIA]}

    if args.no_llm:
        run.update(verdicts=[], exit_code=0, model="(skipped)")
    else:
        verdict = ask_llm(evidence)
        if verdict is None or "error" in (verdict or {}):
            run.update(verdicts=[{"id": c, "verdict": "UNKNOWN", "evidence": [],
                                  "reason": f"local LLM unavailable: {(verdict or {}).get('error')}"}
                                 for c, _, _ in CRITERIA],
                       overall="", exit_code=3, model="unreachable")
        else:
            run.update(verdicts=verdict["verdicts"], overall=verdict.get("overall", ""),
                       model=_env_value("STUDIO_LLM_MODEL") or "studio-llm",
                       usage=verdict.get("usage"))
            states = {v["verdict"] for v in run["verdicts"]}
            run["exit_code"] = 2 if "FAIL" in states else (3 if "UNKNOWN" in states else 0)

    RUNS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    (RUNS / f"{stamp}.json").write_text(json.dumps(run, indent=2), encoding="utf-8")
    write_log(run)

    if args.json:
        print(json.dumps(run, indent=2))
    else:
        print(f"evidence collected: {len(evidence)} bundle(s) · model: {run['model']}")
        for v in run.get("verdicts") or []:
            print(f"  {v['verdict']:7} {v['id']}  {v['reason'][:110]}")
        print(f"log: {LOG.relative_to(ROOT)}")
    return run["exit_code"]


if __name__ == "__main__":
    sys.exit(main())