"""Studio settings. All model endpoints must be loopback (see netguard.py)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STUDIO_", env_file=".env", extra="ignore")

    # --- local model services (loopback only) ---
    llm_base_url: str = "http://127.0.0.1:18434/v1"
    llm_api_key: str = ""
    llm_model: str = "Qwen3.5-9B-Q4_K_M"
    llm_timeout_s: float = 180.0

    comfy_base_url: str = "http://127.0.0.1:8188"
    comfy_timeout_s: float = 600.0

    # --- storage ---
    db_path: Path = PROJECT_ROOT / "data" / "studio.db"
    assets_dir: Path = PROJECT_ROOT / "assets"
    content_dir: Path = PROJECT_ROOT / "content"
    models_dir: Path = PROJECT_ROOT / "models"

    # --- Blender render support (local headless CLI; no external service) ---
    blender_bin: str = ""                          # empty = detect PATH / known installs
    blender_scenes_dir: Path = PROJECT_ROOT / "assets" / "blender"
    blender_output_dir: Path = PROJECT_ROOT / "assets" / "blender" / "rendered"
    blender_render_timeout_s: float = 300.0

    # --- feature flags / switches ---
    feature_video: bool = False          # video module OFF by default (LOCAL_STACK.md section 5)
    dry_run: bool = True                 # publishing dry-run is the default (H2/H4)
    # Optional local access PIN (R7). Empty = off for single-user loopback use. When set,
    # every /api call except /api/auth/status requires the X-Studio-PIN header. This is a
    # convenience lock for a shared localhost, NOT an internet-facing auth system.
    pin: str = ""
    global_kill_switch: bool = False     # global halt
    # Scheduler arming. Drafts are the only thing the scheduler produces and it never
    # publishes, but an armed job still spends GPU time unattended — so the switch is
    # explicit and OFF by default (docs/CTO_ASSESSMENT_AND_PLAN.md section 9, decision C7).
    arm_scheduler: bool = False
    # Monitored browser lane (GUARDRAILS H2, amended 2026-11-30 in docs/DECISION_C1_C4.md).
    # OFF by default: while false, services/lane.py refuses to open a session, so no code path
    # can drive a browser at all. Turning it on does not enable unattended operation — an
    # operator session with a live heartbeat and a per-send confirmation are still required.
    browser_enabled: bool = False
    operator_idle_timeout_s: float = 90.0   # heartbeat older than this = unattended, refused
    lane_confirmation_ttl_s: float = 120.0  # a confirmation expires this fast by design
    guardrails_enabled: bool = True      # owner override; see docs/GUARDRAILS.md section 4a
    max_retries: int = 3                 # bounded consistency retries
    consistency_threshold: float = 0.62  # docs/CONSISTENCY_RUBRIC.md
    # Labelled pHash fallback is opt-in only (docs/CONSISTENCY_RUBRIC.md section 5). Production
    # must fail closed when InsightFace is unavailable; tests opt in explicitly.
    allow_hash_embedder: bool = False

    # --- safety filter (GUARDRAILS H5) ---
    # Local ViT classifier (onnxruntime, CPU). `required=true` fails CLOSED: if the filter
    # cannot run, the render is treated as unverified and eventually rejected rather than
    # allowed through unchecked.
    safety_model_path: Path = PROJECT_ROOT / "models" / "nsfw" / "model_int8.onnx"
    safety_threshold: float = 0.70       # p(nsfw) at/above which a render is unsafe
    safety_required: bool = True

    # --- local text-to-speech (Phase 3 voice, Piper) ---
    # CPU-only, MIT-licensed, no network at runtime: piper.exe + a .onnx voice are both
    # local files. `tts_enabled` is a kill switch for the feature; the service still fails
    # CLOSED with an actionable message when the binary or the voice is missing.
    tts_enabled: bool = True
    tts_bin: Path = PROJECT_ROOT / "models" / "piper" / "piper.exe"
    tts_voices_dir: Path = PROJECT_ROOT / "models" / "piper" / "voices"
    # en_US-lessac-medium is the voice this Piper build can actually phonemise —
    # en_US-amy-medium aborts with "…is not a single codepoint" on the 2023.11 runtime.
    tts_voice: str = "en_US-lessac-medium"
    tts_timeout_s: float = 120.0
    tts_max_chars: int = 1200
    # Expressive local engine (Chatterbox multilingual, GPU). Optional: the backend
    # probes this loopback service and falls back to Piper when it is not running.
    # Three local engines, all loopback services probed at render time:
    #   kokoro     — 82M model, warm young-adult female, EN + Hindi (the CPU default)
    #   indicf5    — ai4bharat IndicF5, Hindi ONLY, cloned from the studio Hindi ref
    #   chatterbox — adapter-cloning, GPU, carries EN and Hinglish
    # Piper remains the CPU fallback for English.
    tts_engine: str = "auto"                 # auto | kokoro | indicf5 | chatterbox | piper
    tts_kokoro_url: str = "http://127.0.0.1:8002"
    tts_kokoro_timeout_s: float = 180.0
    tts_chatterbox_url: str = "http://127.0.0.1:8001"
    tts_chatterbox_timeout_s: float = 240.0
    # IndicF5 renders 48 NFE steps per chunk on CPU/GPU, so it is slower than the
    # other engines; a 1200-char script split into ~6 chunks can take minutes.
    tts_indicf5_url: str = "http://127.0.0.1:8003"
    tts_indicf5_timeout_s: float = 600.0
    # Hinglish is Devanagari-free by definition, and IndicF5 only reads Devanagari. With this
    # on, `auto` transliterates a romanised Hinglish line and sends it to IndicF5 (word-exact)
    # instead of Chatterbox (whose romanised Hindi comes out mangled). Set false to keep the
    # old Chatterbox routing.
    tts_hinglish_via_indicf5: bool = True

    # --- graph api ---
    graph_base_url: str = "https://graph.instagram.com"
    graph_api_version: str = "v21.0"
    public_media_base_url: str | None = None

    # --- crypto ---
    token_key_path: Path = PROJECT_ROOT / "data" / ".token_key"

    @property
    def loopback_only(self) -> bool:
        return True

    @model_validator(mode="after")
    def _derive_tts_paths(self):
        """Keep the Piper runtime under ``models_dir`` unless it was set explicitly.

        ``models_dir`` is relocatable (tests point it at a tmpdir), so the TTS paths must
        follow it; otherwise a suite that relocates models would still pick up the
        developer's real 159 MB Piper install and stop being hermetic.
        """
        if "tts_bin" not in self.model_fields_set:
            self.tts_bin = Path(self.models_dir) / "piper" / "piper.exe"
        if "tts_voices_dir" not in self.model_fields_set:
            self.tts_voices_dir = Path(self.models_dir) / "piper" / "voices"
        return self

    @model_validator(mode="after")
    def _validate_loopback(self):
        """Fail closed: model endpoints must be loopback (GUARDRAILS H1)."""
        for url in (self.llm_base_url, self.comfy_base_url,
                    self.tts_kokoro_url, self.tts_chatterbox_url, self.tts_indicf5_url):
            host = url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
            if host not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError(
                    f"REFUSING non-loopback model endpoint {url!r} — local inference only (H1)."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    for url in (s.llm_base_url, s.comfy_base_url):
        host = url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError(
                f"REFUSING non-loopback model endpoint {url!r} — local inference only (H1)."
            )
    s.db_path.parent.mkdir(parents=True, exist_ok=True)
    s.assets_dir.mkdir(parents=True, exist_ok=True)

    # Load persisted switches from DB (fail open to defaults if the DB is unavailable).
    try:
        from sqlmodel import Session, create_engine, select

        from .models import SystemState
        engine = create_engine(f"sqlite:///{s.db_path}")
        with Session(engine) as session:
            keys = {"global_kill_switch", "guardrails_enabled"}
            for row in session.exec(select(SystemState).where(SystemState.key.in_(keys))).all():
                truthy = str(row.value).lower() == "true"
                if row.key == "global_kill_switch":
                    s.global_kill_switch = truthy
                elif row.key == "guardrails_enabled":
                    s.guardrails_enabled = truthy
    except Exception:
        pass

    return s


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
