"""Bridge canonical reference sheets from disk into IdentityKit rows (CTO risk R4).

`render_reference.py` renders four views per persona and writes both the images and the
`canonical_refs` into `assets/personas/<slug>/identity_kit.json`. The live DB was seeded
before that step with `canonical_refs = {}` and `seed_personas()` never updates existing
kits, so every downstream scorer concluded "no canonical reference" even though four
verified sheets and a 12-shot matrix were sitting on disk.

This module is the one-way disk -> DB importer. Rules:

* Windows separators in stored paths are normalised to project-relative POSIX paths;
* every referenced file must exist under the project root (traversal is rejected);
* re-importing the same set is a no-op;
* a *different* non-empty DB set is never overwritten without ``force=True``;
* each real change is appended to the audit chain with the exact paths written.

Once imported, `content_service` can resolve anchors and score generated images against
real references instead of declaring them unmeasured.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlmodel import Session, select

from ..audit import append_audit
from ..config import PROJECT_ROOT
from ..models import IdentityKit, Persona


class RefError(ValueError):
    """A stored reference path is unsafe or missing."""


def normalize_project_ref(raw: str | Path, *, root: Path = PROJECT_ROOT) -> str:
    """Return a safe, project-relative POSIX path for a stored reference.

    Accepts the Windows-style separators written by earlier versions of the renderer.
    Rejects absolute paths, traversal and missing files rather than silently dropping
    them: a reference that cannot be opened must not count as a reference.
    """
    text = str(raw).replace("\\", "/").strip()
    if not text:
        raise RefError("empty reference path")
    rel = Path(text)
    if rel.is_absolute() or ".." in rel.parts:
        raise RefError(f"unsafe reference path: {raw!r}")
    try:
        resolved = (root / rel).resolve()
        root_resolved = Path(root).resolve()
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise RefError(f"reference escapes project root: {raw!r}") from exc
    if not resolved.is_file():
        raise RefError(f"reference file missing: {raw!r}")
    return rel.as_posix()


def read_matrix_summary(
    slug: str,
    *,
    root: Path = PROJECT_ROOT,
    kit_model_hash: str | None = None,
) -> dict | None:
    """Read and *verify* a persona's 12-shot matrix summary from disk.

    A stored ``matrix_pass: true`` is not enough — the shots and references must
    still exist and the numbers must have come from an identity-capable embedder.
    A perceptual-hash fallback cannot certify a face (docs/CONSISTENCY_RUBRIC section 5).

    Certification is also pinned to the kit's ``model_hash``: when a caller supplies
    ``kit_model_hash`` (the API always does), an empty or mismatched hash makes the
    verdict uncertified even if the on-disk matrix claims a pass. Passing ``None``
    keeps older direct callers/tests that only ask about the disk file working.
    """
    path = Path(root) / "assets" / "personas" / slug / "matrix" / "scores.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"status": "invalid", "matrix_pass": False,
                "model_hash_verified": False,
                "reason": "unreadable scores.json"}
    scores = data.get("scores") or []
    missing = [s.get("shot", "?") for s in scores
               if s.get("shot") and not (path.parent / s["shot"]).is_file()]
    embedder = data.get("embedder") or "unknown"
    certified = bool(data.get("matrix_pass")) and not missing and \
        embedder == "insightface-buffalo_l"
    matrix_model_hash = data.get("model_hash") or ""
    reason = ""
    if missing:
        reason = f"{len(missing)} shot(s) missing"
    elif embedder != "insightface-buffalo_l":
        reason = f"embedder {embedder} cannot certify identity"
    model_hash_verified = True
    if kit_model_hash is not None:
        if not kit_model_hash:
            model_hash_verified = False
            reason = "kit model hash missing — matrix not pinned to a checkpoint"
        elif not matrix_model_hash:
            model_hash_verified = False
            reason = "matrix has no model hash — re-run it against this kit"
        elif matrix_model_hash != kit_model_hash:
            model_hash_verified = False
            reason = "matrix model hash differs from kit — re-certify this checkpoint"
        if not model_hash_verified:
            certified = False
    return {
        "status": "ok",
        "shots": len(scores),
        "passed": data.get("passed", sum(1 for s in scores if s.get("verdict") == "pass")),
        "threshold": data.get("threshold"),
        "matrix_pass": certified,
        "embedder": embedder,
        "scored_at": data.get("scored_at"),
        "missing_files": missing,
        "model_hash": matrix_model_hash,
        "model_hash_verified": model_hash_verified,
        "reason": reason,
    }


def _kit_for(session: Session, slug: str) -> IdentityKit | None:
    persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
    if persona is None:
        return None
    return session.exec(
        select(IdentityKit).where(
            IdentityKit.persona_id == persona.id,
            IdentityKit.status == "active",
        )
    ).first()


def import_kit_refs(
    session: Session,
    slug: str,
    *,
    root: Path = PROJECT_ROOT,
    force: bool = False,
    actor: str = "canonical_refs_import",
) -> dict:
    """Import one persona's canonical refs from disk into its active IdentityKit.

    Returns a result dict with ``status`` in {imported, unchanged, conflict, skipped,
    invalid}. Caller owns the commit.
    """
    result = {"persona": slug, "status": "skipped", "reason": "", "views": []}
    kit = _kit_for(session, slug)
    if kit is None:
        result["reason"] = "no active identity kit"
        return result

    kit_file = Path(root) / "assets" / "personas" / slug / "identity_kit.json"
    if not kit_file.is_file():
        result["reason"] = "identity_kit.json not found"
        return result
    try:
        payload = json.loads(kit_file.read_text(encoding="utf-8"))
    except Exception as exc:
        result["status"] = "invalid"
        result["reason"] = f"unreadable identity_kit.json: {type(exc).__name__}"
        return result

    raw_views = (payload.get("canonical_refs") or {}).get("views") or []
    if not raw_views:
        result["reason"] = "no canonical refs on disk"
        return result
    try:
        views = [normalize_project_ref(v, root=root) for v in raw_views]
    except RefError as exc:
        result["status"] = "invalid"
        result["reason"] = str(exc)
        return result

    # Existing DB paths are *evidence*, not input to be trusted: a stale/missing
    # file still counts as a non-empty set and must not be silently replaced.
    existing = []
    for value in (kit.canonical_refs or {}).get("views", []):
        try:
            existing.append(normalize_project_ref(value, root=root))
        except RefError:
            existing.append(str(value).replace("\\", "/"))
    result["views"] = views
    if existing == views:
        result["status"] = "unchanged"
        return result
    if existing and not force:
        result["status"] = "conflict"
        result["reason"] = "DB has different refs; pass force=True to replace"
        return result

    face_raw = payload.get("face_embedding_ref") or ""
    face_ref = ""
    if face_raw:
        try:
            face_ref = normalize_project_ref(face_raw, root=root)
        except RefError:
            face_ref = ""  # the sheet is still useful without a single chosen anchor

    kit.canonical_refs = {"views": views}
    kit.face_embedding_ref = face_ref
    append_audit(
        session,
        actor=actor,
        action="canonical_refs_import",
        subject_type="identity_kit",
        subject_id=kit.id,
        payload={"persona": slug, "views": views, "face_embedding_ref": face_ref},
        detail={"previous_views": existing, "source": str(kit_file.relative_to(root))},
    )
    result["status"] = "imported"
    return result
