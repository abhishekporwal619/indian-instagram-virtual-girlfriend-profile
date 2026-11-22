"""Studio settings. All model endpoints must be loopback (see netguard.py)."""

from __future__ import annotations

import os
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

    # --- feature flags / switches ---
    feature_video: bool = False          # video module OFF by default (LOCAL_STACK.md §5)
    dry_run: bool = True                 # publishing dry-run is the default (H2/H4)
    global_kill_switch: bool = False     # global halt
    max_retries: int = 3                 # bounded consistency retries
    consistency_threshold: float = 0.62  # docs/CONSISTENCY_RUBRIC.md

    # --- safety filter (GUARDRAILS H5) ---
    # Local ViT classifier (onnxruntime, CPU). `required=true` fails CLOSED: if the filter
    # cannot run, the render is treated as unverified and eventually rejected rather than
    # allowed through unchecked.
    safety_model_path: Path = PROJECT_ROOT / "models" / "nsfw" / "model_int8.onnx"
    safety_threshold: float = 0.70       # p(nsfw) at/above which a render is unsafe
    safety_required: bool = True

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
    def _validate_loopback(self):
        """Fail closed: model endpoints must be loopback (GUARDRAILS H1)."""
        for url in (self.llm_base_url, self.comfy_base_url):
            host = url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
            if host not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError(
                    f"REFUSING non-loopback model endpoint {url!r} — local inference only (H1)."
                )
        return self


def get_settings() -> Settings:
    """Get settings, loading persisted kill switch from DB at startup."""
    s = Settings()
    
    # Validate loopback endpoints
    for url in (s.llm_base_url, s.comfy_base_url):
        host = url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError(
                f"REFUSING non-loopback model endpoint {url!r} — local inference only (H1)."
            )
    
    # Ensure directories exist
    s.db_path.parent.mkdir(parents=True, exist_ok=True)
    s.assets_dir.mkdir(parents=True, exist_ok=True)
    
    # Load persisted kill switch from DB (GUARDRAILS H5)
    try:
        from .models import SystemState
        from sqlmodel import Session, select
        from .api.database import _engine
        with Session(_engine()) as session:
            result = session.exec(
                select(SystemState.value).where(SystemState.key == "global_kill_switch")
            ).first()
            if result is not None:
                s.global_kill_switch = result.lower() == "true"
    except Exception:
        # If DB is not reachable, keep env/default value
        pass
    
    return s


def reload_settings() -> Settings:
    """Reload settings, preserving persisted kill switch value."""
    get_settings.cache_clear()
    return get_settings()
