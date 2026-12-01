"""Content pipeline — generate → score → dedupe → label → draft (docs/ARCHITECTURE.md section 5).

Everything here is synchronous on purpose: the worker runs it in a thread, and the same
code is exercised directly by the tests. All model calls are loopback (netguard).
"""

from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlmodel import Session, select

from ..audit import append_audit
from ..config import PROJECT_ROOT, get_settings
from ..models import (
    ApprovalQueue,
    ContentItem,
    IdentityKit,
    LibraryEntry,
    Persona,
)
from .approval import ApprovalError
from .consistency import (
    EmbeddingError,
    ReferenceNotFound,
    get_embedder,
    phash_hamming,
    phash_of,
    score_against_reference,
)
from .content_gate import ContentGate
from .image_client import ImageClient, ImageError
from .labeling import burn_label, sidecar_path_for
from .photo_realism import negatives as photorealism_negatives
from .photo_realism import positives as photorealism_positives
from .safety import SafetyVerdict
from .safety import check as safety_check
from .text_client import TextClient


class PipelineError(RuntimeError):
    pass


class KilledError(PipelineError):
    pass


class PromptRenderer:
    def __init__(self, content_dir: Path | None = None):
        s = get_settings()
        self.env = Environment(
            loader=FileSystemLoader(str(content_dir or (s.content_dir / "prompts"))),
            autoescape=False,
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def render(self, template_name: str, **vars) -> str:
        return self.env.get_template(template_name).render(**vars)


# --------------------------------------------------------------------------- library
# Phase 5 (M-I): content files are the creative source. The DB mirror makes them
# browsable/editable through the API without letting the SPA write files directly.
LIBRARY_KINDS = ("voices", "prompts", "calendars")
_SCENE_PERSONA = {"ananya": "ananya-iyer", "meera": "meera-sharma", "zoya": "zoya-khan"}
_H6_PHRASES = ("don't leave me", "you're the only one", "reply or i'll delete this",
               "limited time", "only one who", "hurry up", "before it's too late")
_H6_NEGATIONS = ("no ", "not ", "never", "don't", "do not", "without", "avoid",
                 "refuse", "reject", "ban", "prohibit", "dark patterns", "don't use")


class LibraryError(ValueError):
    """Invalid library key or guardrail-violating edit."""


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def safe_library_path(key: str) -> Path:
    """Resolve an API library key inside content/, rejecting traversal and unknown trees."""
    parts = Path(key).parts
    if len(parts) != 2 or parts[0] not in LIBRARY_KINDS:
        raise LibraryError(f"invalid library key {key!r}")
    if Path(key).suffix not in {".md", ".jinja"}:
        raise LibraryError("only .md and .jinja library files are editable")
    root = get_settings().content_dir.resolve()
    path = (root / key).resolve()
    if root not in path.parents or not path.is_file():
        raise LibraryError(f"library file not found: {key}")
    return path


def _library_meta(kind: str, filename: str, text: str) -> tuple[str, str, str]:
    title = filename
    for line in text.splitlines():
        if line.startswith("#"):
            title = line.lstrip("# ").replace("`", "").strip()
            break
    if kind in ("voices", "calendars"):
        return title, Path(filename).stem, "voice" if kind == "voices" else "calendar"
    stem = Path(filename).stem
    persona = ""
    scene = stem
    if stem.startswith("scene_"):
        scene = "scene card"
        for name, slug in _SCENE_PERSONA.items():
            if name in stem.lower():
                persona = slug
                break
    return title, persona, scene


def library_briefs(entry: LibraryEntry) -> list[str]:
    """Studio-pickable briefs derived from a library entry's current text."""
    if entry.kind == "calendars":
        slots = []
        for line in entry.content.splitlines():
            if not line.startswith("|") or set(line.strip()) <= set("| -") or "Week" in line:
                continue
            cells = [c.strip().replace("**", "") for c in line.strip().strip("|").split("|")]
            if len(cells) >= 3:
                slots.append(f"{cells[0]}: {cells[1]} — {cells[2]}")
        return slots or [entry.title]
    lines = [ln.strip() for ln in entry.content.splitlines()
             if ln.strip() and not ln.startswith("#") and not ln.startswith("|")
             and not ln.startswith("{#") and not ln.startswith("---")]
    return [" ".join(lines)[:900]] if lines else [entry.title]


def _guardrail_violations(kind: str, text: str) -> list[str]:
    """H3/H6 screen for library edits (prohibitions naming a phrase are allowed)."""
    violations: list[str] = []
    low = text.lower()
    has_disclosure = "ai-generated" in low or "disclosure_line" in low or "🤖" in text
    if not has_disclosure:
        violations.append("H3: text carries no AI disclosure marker")
    for line in text.splitlines():
        l = line.strip().lower()
        if not l or any(neg in l for neg in _H6_NEGATIONS):
            continue
        for phrase in _H6_PHRASES:
            if phrase in l:
                violations.append(f"H6: engagement-bait phrasing ({phrase})")
    return sorted(set(violations))


def seed_library(session: Session) -> int:
    """Mirror on-disk content files into the DB. Idempotent; never overwrites a DB edit."""
    s = get_settings()
    count = 0
    for kind in LIBRARY_KINDS:
        folder = s.content_dir / kind
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.suffix not in {".md", ".jinja"}:
                continue
            key = f"{kind}/{path.name}"
            if session.get(LibraryEntry, key):
                continue
            text = path.read_text(encoding="utf-8")
            title, persona, scene = _library_meta(kind, path.name, text)
            session.add(LibraryEntry(key=key, kind=kind, title=title, persona_slug=persona,
                                     scene=scene, content=text, sha256=_sha256(text),
                                     updated_by="seed"))
            count += 1
    session.commit()
    return count


def update_library(session: Session, key: str, content: str,
                   actor: str = "user") -> LibraryEntry:
    """Update one library file (DB + on-disk mirror) with an old→new hash audit row."""
    if not isinstance(content, str) or not content.strip():
        raise LibraryError("content must be non-empty text")
    path = safe_library_path(key)
    violations = _guardrail_violations(key.split("/", 1)[0], content)
    if violations:
        raise LibraryError("; ".join(violations))
    row = session.get(LibraryEntry, key)
    if row is None:
        seed_library(session)
        row = session.get(LibraryEntry, key)
    if row is None:
        raise LibraryError(f"library file not indexed: {key}")
    old_hash, new_hash = row.sha256, _sha256(content)
    if old_hash == new_hash:
        return row
    previous = path.read_text(encoding="utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)
        row.content = content
        row.sha256 = new_hash
        row.updated_at = datetime.now(UTC)
        row.updated_by = actor
        session.add(row)
        append_audit(session, actor=actor, action="library_update", subject_type="library_file",
                     subject_id=key,
                     payload={"old_sha256": old_hash, "new_sha256": new_hash,
                              "kind": row.kind, "title": row.title},
                     detail={"old_sha256": old_hash, "new_sha256": new_hash,
                             "kind": row.kind, "title": row.title})
        session.commit()
    except Exception:
        path.write_text(previous, encoding="utf-8")
        tmp.unlink(missing_ok=True)
        session.rollback()
        raise
    return row


def _persona_by_slug(session: Session, slug: str) -> Persona:
    p = session.exec(select(Persona).where(Persona.slug == slug)).first()
    if not p:
        raise PipelineError(f"unknown persona {slug!r}")
    return p


def _active_kit(session: Session, persona_id: str) -> IdentityKit:
    kit = session.exec(
        select(IdentityKit)
        .where(IdentityKit.persona_id == persona_id, IdentityKit.status == "active")
    ).first()
    if not kit:
        raise PipelineError(f"persona {persona_id} has no active IdentityKit")
    return kit


def _canonical_anchor(kit: IdentityKit) -> Path | None:
    """Path to the persona's canonical front reference view, if it has been rendered.

    The front view is the identity anchor: every other render is conditioned on it so the
    set stays one face rather than a loosely-related family of them.
    """
    for rel in (kit.canonical_refs or {}).get("views", []):
        path = PROJECT_ROOT / rel
        if path.exists() and path.stem == "front":
            return path
    return None


def _check_kills(session: Session, persona: Persona) -> None:
    s = get_settings()
    if s.global_kill_switch:
        raise KilledError("global kill switch is ON")
    if persona.status == "killed":
        raise KilledError(f"persona {persona.slug!r} is killed")


def image_prompt_from_kit(kit: IdentityKit, *, pose: str = "front-facing portrait",
                          lighting: str = "soft even studio light", outfit: str | None = None,
                          location: str | None = None, extra: str = "") -> str:
    d = kit.locked_descriptors or {}
    face = ", ".join(f"{k}: {v}" for k, v in d.items()) if d else "locked character face"
    wardrobe = ", ".join(kit.wardrobe_tokens or [])
    palette = ", ".join(kit.palette or [])
    cam = kit.camera_defaults or {}
    parts = [
        f"portrait of the same fictional character ({face})",
        f"pose: {pose}",
        f"lighting: {lighting}",
    ]
    if outfit:
        parts.append(f"outfit: {outfit}")
    if wardrobe:
        parts.append(f"wardrobe palette: {wardrobe}")
    if palette:
        parts.append(f"color palette: {palette}")
    if location:
        parts.append(f"location: {location}")
    if cam:
        parts.append(f"camera: {cam.get('lens', '85mm')} f/{cam.get('aperture', '1.8')}, "
                     f"{cam.get('framing', 'medium close-up')}")
    if extra:
        parts.append(extra)
    # Hard photorealism rule (owner decision): always photographic, never illustrated/rendered.
    # Inserted before the generic quality tail so the sampler treats "photorealistic photograph"
    # as the primary subject modifier.
    parts.append(photorealism_positives())
    parts.append("sharp focus, high detail")
    return ", ".join(parts)


def _seed_for(kit: IdentityKit, attempt: int, salt: str = "") -> int:
    """Deterministic seed with a bounded retry stride.

    ``salt`` (the prompt/scene) spreads otherwise-identical seeds apart: without it every item
    in a batch reuses the same noise pattern, which makes renders correlated and weakens the
    perceptual-hash dedupe. Retries of the *same* item share the salt, so a retry still shifts
    predictably by ``jitter``.
    """
    pol = kit.seed_policy or {}
    base = int(pol.get("base_seed", 1000))
    jitter = int(pol.get("jitter", 1))
    mode = pol.get("mode", "deterministic")
    if mode == "random":
        return random.randint(1, 2**31 - 1)
    offset = int(hashlib.sha256(salt.encode("utf-8")).hexdigest()[:8], 16) % 9973
    return base + offset + attempt * jitter


class ContentService:
    def __init__(self):
        s = get_settings()
        self.s = s
        self.text = TextClient()
        self.image = ImageClient()
        self.prompts = PromptRenderer()
        self.embedder = None  # lazy
        # Injectable so tests stay hermetic; production always uses the real local filter.
        self.safety = safety_check

    # ------------------------------------------------------------------ helpers
    def _embedder(self):
        if self.embedder is None:
            self.embedder = get_embedder()
        return self.embedder

    def _caption_for(self, persona: Persona, kit: IdentityKit, kind: str, prompt: str | None,
                     learnings: str = "") -> str:
        system = self.prompts.render("system.jinja", persona=persona, kit=kit)
        task = self.prompts.render(f"{kind}.jinja", persona=persona, kit=kit,
                                   prompt=prompt or "", learnings=learnings,
                                   disclosure_line=persona.disclosure_line)
        return self.text.generate(system, task, max_tokens=320, temperature=0.8).strip()

    # ------------------------------------------------------------------ generate
    def generate(self, persona_slug: str, kind: str, prompt: str | None = None,
                 batch_size: int = 1, actor: str = "system:scheduler") -> list[str]:
        if kind not in {"image", "caption", "story", "reply", "video"}:
            raise PipelineError(f"unsupported kind {kind!r}")
        if kind == "video" and not self.s.feature_video:
            raise PipelineError("video module is disabled (FEATURE_VIDEO off; docs/LOCAL_STACK.md section 5)")

        ids: list[str] = []
        with Session(_engine()) as session:
            persona = _persona_by_slug(session, persona_slug)
            _check_kills(session, persona)
            kit = _active_kit(session, persona.id)

            for i in range(batch_size):
                if kind == "image":
                    item = self._generate_image(session, persona, kit, prompt, actor)
                else:
                    item = self._generate_text(session, persona, kit, kind, prompt, actor)
                ids.append(item.id)
            session.commit()
        return ids

    def _generate_text(self, session, persona, kit, kind, prompt, actor) -> ContentItem:
        """Generate text with content gate enforcement.
        
        Flow:
        1. Generate caption with disclosure line
        2. Score against content gate rules (H3/H5/H6/H7)
        3. On failure: retry once with violations named in prompt
        4. On second failure: create as rejected with content_gate audit row
        5. On pass: create as draft and enqueue for approval
        """
        learnings = ""
        if kind in {"caption", "story"}:
            from . import feedback as feedback_svc

            learnings = feedback_svc.learning_block(session, persona.id)
        caption = self._caption_for(persona, kit, kind, prompt, learnings=learnings)
        
        # Initialize gate for this persona
        gate = ContentGate(session, persona)
        
        # Gate first: score the generated caption
        result, item = gate.score_with_retry(caption, kind)
        
        if result.passed:
            # Passed gate: create draft item
            item = ContentItem(
                persona_id=persona.id, kind=kind, status="draft", caption=caption,
                disclosure=True, full_prompt=caption, model_hash=self.s.llm_model,
            )
            session.add(item)
            session.flush()
            append_audit(session, actor=actor, action="generate", subject_type="content_item",
                         subject_id=item.id, payload={"kind": kind, "caption": caption})
            self._enqueue(session, item, actor)
        else:
            # Failed on retry: item already created as rejected by gate
            pass
        
        return item

    def _generate_image(self, session, persona, kit, prompt, actor) -> ContentItem:
        s = self.s
        # Resolve against the project root: canonical_refs are stored as project-relative paths,
        # but scoring opens them directly and would silently find nothing from another cwd.
        refs: list[str | Path] = [
            str(PROJECT_ROOT / r) for r in (kit.canonical_refs or {}).get("views", [])
            if (PROJECT_ROOT / r).exists()]
        attempt = 0
        last_score = 0.0
        seed = 0
        model_hash = ""
        raw = Path(".")
        pos = ""

        # Audit-chain finding #2: every score/safety audit row must carry a resolvable
        # subject_id. Create the item as a draft placeholder *before* the retry loop and fill
        # in its final status/payload/provenance afterwards. It lives in the caller's
        # transaction, so a pipeline failure rolls the placeholder back with everything else.
        item = ContentItem(
            persona_id=persona.id, kind="image", status="draft",
            caption="", disclosure=True, disclosure_label_path="",
            seed=0, full_prompt="", model_hash="",
            consistency_score=None, dedupe_phash="", c2pa_path="",
        )
        session.add(item)
        session.flush()
        subject_id = item.id
        # The ComfyUI render below can run for many minutes. Do not hold a write
        # transaction across it: SQLite has one writer, so an approval or publish
        # from the dashboard would fail with "database is locked" until the render
        # ends. Commit the placeholder now; the remaining state changes are flushed
        # and committed by the caller in short steps after the external call.
        session.commit()

        while attempt <= s.max_retries:
            seed = _seed_for(kit, attempt, salt=prompt or "")
            pos = image_prompt_from_kit(kit, extra=prompt or "")
            # Hard photorealism negatives are appended to the kit's own negative list on EVERY
            # image path — fixed_seed and ip_adapter both go through this line. No bypass.
            neg = ", ".join([*(kit.negative_prompt_list or []), photorealism_negatives()])
            # Prefer reference-face conditioning when the node is loaded; fall back to the
            # fixed-seed descriptor prompt otherwise (docs/LOCAL_STACK.md section 4.1).
            anchor = _canonical_anchor(kit)
            mode = "ip_adapter" if (anchor and self.image.ip_adapter_available()) else "fixed_seed"
            try:
                img_bytes = self.image.generate(
                    pos, neg, seed=seed, identity_mode=mode,
                    reference_path=anchor if mode == "ip_adapter" else None)
            except ImageError as exc:
                append_audit(session, actor=actor, action="generate", subject_type="persona",
                             subject_id=persona.id, payload={"error": str(exc), "seed": seed},
                             detail={"error": str(exc)})
                raise PipelineError(f"image generation failed: {exc}") from exc

            raw = s.assets_dir / "personas" / persona.slug / "generated" / f"{persona.slug}_{seed}.png"
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_bytes(img_bytes)

            # Safety gate (H5) — runs on the raw render, before scoring or labelling, so a
            # rejected image costs no further work. ``unverified`` is treated as ``unsafe``
            # while safety_required: an unchecked image must never reach the approval queue.
            verdict = self.safety(raw)
            if isinstance(verdict, dict):  # test doubles may return a plain mapping
                verdict = SafetyVerdict(safe=verdict.get("safe", True),
                                        nsfw_prob=float(verdict.get("nsfw_prob", 0.0)),
                                        threshold=float(verdict.get("threshold", 1.0)),
                                        error=verdict.get("error"))
            unavailable = verdict.error is not None and not s.safety_required
            reason = ("safety_skipped_unavailable" if unavailable
                      else ("nsfw" if verdict.error is None else "safety_unavailable"))
            # Every render gets a safety row, passing or not: H5 compliance must be provable
            # from the audit trail rather than inferred from the absence of a rejection.
            append_audit(session, actor=actor, action="safety", subject_type="content_item",
                         subject_id=subject_id,
                         payload={"seed": seed, "p_nsfw": round(verdict.nsfw_prob, 6),
                                  "threshold": verdict.threshold},
                         detail={"retry": attempt, "verdict": reason, "error": verdict.error})
            if not verdict.safe and not unavailable:
                attempt += 1
                continue

            # score against the canonical reference sheet
            if refs:
                try:
                    last_score = score_against_reference(raw, refs, self._embedder())
                except ReferenceNotFound as exc:
                    append_audit(session, actor=actor, action="score",
                                 subject_type="persona", subject_id=persona.id,
                                 payload={"error": str(exc), "refs": refs},
                                 detail={"error": str(exc)})
                    raise PipelineError(f"cannot score render: {exc}") from exc
                except EmbeddingError as exc:
                    # Rubric section 1: no face -> reject with reason no_face, retried like any
                    # other below-threshold render rather than crashing the pipeline.
                    last_score = 0.0
                    append_audit(session, actor=actor, action="score",
                                 subject_type="content_item", subject_id=subject_id,
                                 payload={"seed": seed, "score": 0.0,
                                          "threshold": s.consistency_threshold},
                                 detail={"retry": attempt, "verdict": "no_face",
                                         "error": str(exc)})
                    attempt += 1
                    continue
            else:
                # D5 fail-closed: without a canonical reference the score is UNMEASURED.
                # A fabricated 1.0 here used to clear the consistency gate silently.
                last_score = None
            model_hash = f"{self.image.checkpoint}:{seed}"

            if last_score is None:
                append_audit(session, actor=actor, action="score", subject_type="content_item",
                             subject_id=subject_id,
                             payload={"seed": seed, "score": None,
                                      "threshold": s.consistency_threshold},
                             detail={"retry": attempt, "verdict": "unscored_no_reference"})
                break
            if last_score >= s.consistency_threshold:
                break
            append_audit(session, actor=actor, action="score", subject_type="content_item",
                         subject_id=subject_id, payload={"seed": seed, "score": last_score,
                                                 "threshold": s.consistency_threshold},
                         detail={"retry": attempt, "verdict": "below-threshold"})
            attempt += 1

        # Unscored (no canonical reference) is neither pass nor fail: it stays a draft and
        # says so, instead of being silently blessed with a fabricated 1.0 (D5).
        unscored = last_score is None
        passed = last_score is not None and last_score >= s.consistency_threshold
        out = s.assets_dir / "personas" / persona.slug / "generated" / f"{persona.slug}_{seed}_labeled.png"
        burn_label(raw, out, persona=persona.slug, seed=seed, model_hash=model_hash)

        # Audit-chain finding #3: record the C2PA-style sidecar manifest on the item.
        sidecar = sidecar_path_for(out)
        item.status = "rejected" if (last_score is not None and not passed) else "draft"
        item.payload_path = out.relative_to(s.assets_dir.parent).as_posix()
        item.disclosure_label_path = out.relative_to(s.assets_dir.parent).as_posix()
        item.c2pa_path = sidecar.relative_to(s.assets_dir.parent).as_posix()
        item.seed = seed
        item.full_prompt = pos
        item.model_hash = model_hash
        item.consistency_score = last_score
        # "Unscored" and "scored but below threshold" are different outcomes and an operator
        # must be able to tell them apart from the row itself. Before this, a below-threshold
        # rejection carried detail={} and the dashboard could only say "rejected" — 60 of the
        # 83 rejected rows in the live DB were in that state. The reason is also a
        # verifiable reconstruction of the `score` audit row for the same subject_id.
        if unscored:
            item.detail = {**(item.detail or {}), "consistency": "unscored_no_reference"}
        elif not passed:
            item.detail = {**(item.detail or {}), "consistency": "below_threshold",
                           "score": last_score, "threshold": s.consistency_threshold}
        item.dedupe_phash = phash_of(out)
        session.add(item)
        append_audit(session, actor=actor, action="generate", subject_type="content_item",
                     subject_id=item.id, payload={"seed": seed, "score": last_score,
                                                 "prompt": pos, "model_hash": model_hash})
        append_audit(session, actor=actor, action="label", subject_type="content_item",
                     subject_id=item.id, payload={"label": "AI-GENERATED", "path": item.payload_path,
                                                "c2pa_path": item.c2pa_path})
        if last_score is not None and not passed:
            # The API reads a rejection reason off `detail`, not off the audit row — the
            # audit payload is stored hashed and cannot be read back. Without this the
            # item is refused for a reason the operator can never see: the Content view
            # said "no reason recorded" for a reason that had in fact been recorded.
            item.detail = {**(item.detail or {}),
                           "consistency": "below_threshold",
                           "score": float(last_score),
                           "threshold": s.consistency_threshold}
            append_audit(session, actor=actor, action="reject", subject_type="content_item",
                         subject_id=item.id, payload={"reason": "consistency_below_threshold",
                                                     "score": last_score})
            return item
        if self._is_duplicate(session, persona.id, item.dedupe_phash):
            item.status = "rejected"
            item.detail = {**(item.detail or {}), "dedupe": "near_duplicate",
                           "phash": item.dedupe_phash}
            append_audit(session, actor=actor, action="dedupe", subject_type="content_item",
                         subject_id=item.id, payload={"reason": "near_duplicate",
                                                     "phash": item.dedupe_phash})
            return item
        self._enqueue(session, item, actor)
        return item

    def _is_duplicate(self, session, persona_id: str, phash: str) -> bool:
        if not phash:
            return False
        for other in session.exec(
            select(ContentItem).where(ContentItem.persona_id == persona_id,
                                      ContentItem.status == "published")
        ).all():
            if other.dedupe_phash and phash_hamming(phash, other.dedupe_phash) <= 5:
                return True
        return False

    def _enqueue(self, session, item: ContentItem, actor: str) -> None:
        expires = datetime.now(UTC) + timedelta(days=7)
        q = ApprovalQueue(content_item_id=item.id, status="pending", expires_at=expires)
        session.add(q)
        session.flush()
        append_audit(session, actor=actor, action="queue", subject_type="approval_queue",
                     subject_id=q.id, payload={"content_item_id": item.id, "expires": expires.isoformat()})

    def edit_caption(self, content_item_id: str, caption: str, actor: str = "user",
                     session: Session | None = None) -> ContentItem:
        """Create a new caption version without mutating the original item.

        The new row carries lineage (edited_from_id, edit_count), starts as a
        ``draft`` and is enqueued for approval. It passes disclosure/approval
        gates before it can ever be published. When ``session`` is supplied the
        caller owns the transaction; otherwise this method commits its own.
        """
        if session is not None:
            return self._edit_caption_in(session, content_item_id, caption, actor)
        with Session(_engine()) as own_session:
            item = self._edit_caption_in(own_session, content_item_id, caption, actor)
            own_session.commit()
            return item

    def _edit_caption_in(self, session: Session, content_item_id: str, caption: str,
                         actor: str) -> ContentItem:
        original = session.get(ContentItem, content_item_id)
        if not original:
            raise ApprovalError(f"unknown content item {content_item_id!r}")
        persona = session.get(Persona, original.persona_id)
        if not persona:
            raise ApprovalError(f"unknown persona {original.persona_id!r}")

        new_item = ContentItem(
            persona_id=original.persona_id,
            kind=original.kind,
            status="draft",  # Edited captions must be approved again.
            payload_path=original.payload_path,
            caption=caption,
            disclosure=original.disclosure,
            disclosure_label_path=original.disclosure_label_path,
            seed=original.seed,
            full_prompt=original.full_prompt,
            model_hash=original.model_hash,
            consistency_score=original.consistency_score,
            dedupe_phash=original.dedupe_phash,
            c2pa_path=original.c2pa_path,
            published_as=original.published_as,
            detail={},
            edited_from_id=original.id,
            edit_count=original.edit_count + 1,
        )
        session.add(new_item)
        session.flush()  # Generate ID before referencing it in queue/audit rows.

        expires = datetime.now(UTC) + timedelta(days=7)
        q = ApprovalQueue(content_item_id=new_item.id, status="pending", expires_at=expires)
        session.add(q)
        session.flush()
        append_audit(session, actor=actor, action="content_edit", subject_type="content_item",
                     subject_id=new_item.id,
                     payload={"original_id": original.id, "new_id": new_item.id,
                              "edit_count": new_item.edit_count,
                              "edited_from_id": new_item.edited_from_id},
                     detail={"kind": original.kind, "status": "draft",
                             "queue_id": q.id, "disclosure_preserved": original.disclosure})
        return new_item


def _engine():
    from ..db import get_engine

    return get_engine()
