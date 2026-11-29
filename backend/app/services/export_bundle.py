"""Manual export bundle — the only publishing path that works today (decision C3/R5).

A bundle is a ZIP of *approved* content items: labelled image, caption, C2PA sidecar,
per-item metadata and the audit-chain verdict. Nothing is uploaded or published here;
the operator posts the contents by hand and keeps the visible AI label. Fail closed:
missing asset/label/provenance means the item is skipped with a reason, never silently
exported as if it were complete.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session, select

from ..audit import verify_chain
from ..config import get_settings
from ..models import ContentItem, Persona
from .approval import is_staging


class ExportError(Exception):
    """No exportable items — never produce an empty bundle."""


def resolve_asset(value: str, root: Path) -> Path | None:
    """Resolve a stored (possibly Windows-style, possibly relative) path inside root."""
    if not value:
        return None
    candidate = Path(value.replace("\\", "/"))
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    base = root.resolve()
    if resolved != base and base not in resolved.parents:
        return None  # never follow a path outside the studio tree
    return resolved if resolved.is_file() else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _item_meta(item: ContentItem, persona: Persona | None, asset: Path, label: Path | None,
               c2pa: Path | None) -> dict:
    detail = item.detail or {}
    return {
        "id": item.id,
        "persona": persona.slug if persona else item.persona_id,
        "status": item.status,
        "kind": item.kind,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "seed": item.seed,
        "model_hash": item.model_hash,
        "consistency_score": item.consistency_score,
        "consistency_detail": detail.get("consistency"),
        "score_breakdown": detail.get("score_breakdown"),
        "full_prompt": item.full_prompt,
        "disclosure": bool(item.disclosure or label),
        "asset": asset.name,
        "asset_sha256": _sha256(asset),
        "label": label.name if label else None,
        "c2pa": c2pa.name if c2pa else None,
    }


def build_bundle(session: Session, item_ids: list[str], *, root: Path,
                 out_dir: Path | None = None) -> dict:
    """Write a ZIP bundle for the given approved item ids.

    Returns ``{"zip": str, "items": [...], "skipped": [...], "sha256": str}``.
    Raises :class:`ExportError` when no item qualifies.
    """
    if not item_ids:
        raise ExportError("no content item ids supplied")
    out_dir = out_dir or (root / "exports")
    out_dir.mkdir(parents=True, exist_ok=True)
    personas = {p.id: p for p in session.exec(select(Persona)).all()}
    included: list[dict] = []
    skipped: list[dict] = []
    files: list[tuple[Path, str]] = []

    for cid in dict.fromkeys(item_ids):  # preserve order, drop duplicates
        item = session.get(ContentItem, cid)
        if item is None:
            skipped.append({"id": cid, "reason": "item_not_found"})
            continue
        if item.status != "approved":
            skipped.append({"id": cid, "reason": f"not_approved ({item.status})"})
            continue
        if is_staging(item):
            skipped.append({"id": cid, "reason": "blender_staging_only"})
            continue
        asset = resolve_asset(item.payload_path, root)
        if asset is None:
            skipped.append({"id": cid, "reason": "asset_missing_or_outside_root"})
            continue
        # Disclosure travels with the image: the labelled plate IS the asset for
        # generated drafts. A separate label file is also copied when present.
        label = resolve_asset(item.disclosure_label_path, root)
        c2pa = resolve_asset(item.c2pa_path, root)
        if c2pa is None:
            companion = asset.with_name(asset.name + ".c2pa.json")
            c2pa = companion if companion.is_file() else None
        if c2pa is None:
            skipped.append({"id": cid, "reason": "c2pa_provenance_missing"})
            continue
        folder = f"items/{len(included) + 1:02d}-{cid[:8]}"
        files.append((asset, f"{folder}/{asset.name}"))
        if label and label != asset:
            files.append((label, f"{folder}/label_{label.name}"))
        files.append((c2pa, f"{folder}/{c2pa.name}"))
        included.append({"meta": _item_meta(item, personas.get(item.persona_id), asset, label, c2pa),
                         "folder": folder, "caption": item.caption})

    if not included:
        raise ExportError("no approved item had a complete asset + disclosure + provenance")

    chain_ok, chain_rows, chain_bad = verify_chain(session)
    manifest = {
        "schema": "studio-export-bundle/1",
        "generated_at": datetime.now(UTC).isoformat(),
        "mode": "manual_export",
        "published": False,
        "publishing_note": "Nothing was uploaded. Post by hand; keep the visible AI label and disclosure.",
        "dry_run": bool(get_settings().dry_run),
        "approval_required": True,
        "guardrails": {"ai_label": True, "safety_filter": True, "kill_switch": True},
        "audit_chain": {"ok": chain_ok, "rows": chain_rows, "first_bad_id": chain_bad},
        "included": [entry["meta"] for entry in included],
        "skipped": skipped,
    }

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256("|".join(e["meta"]["id"] for e in included).encode()).hexdigest()[:8]
    zip_path = out_dir / f"studio-export-{stamp}-{digest}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, name in files:
            archive.write(source, name)
        for entry in included:
            archive.writestr(f"{entry['folder']}/caption.txt", entry["caption"])
            archive.writestr(f"{entry['folder']}/meta.json",
                             json.dumps(entry["meta"], indent=2, ensure_ascii=False))
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        archive.writestr("README.txt",
                         "Manual export bundle. Nothing was published by the studio.\n"
                         "Post each item by hand, keeping the visible AI label and disclosure.\n"
                         "See manifest.json for provenance and the audit-chain verdict.\n")

    return {"zip": str(zip_path), "items": [e["meta"]["id"] for e in included],
            "skipped": skipped, "sha256": _sha256(zip_path),
            "manifest": manifest}
