"""Owner-authorized internal guardrail override — one toggle, explicit scope.

docs/GUARDRAILS.md §4a is the authority for this module. When the override is OFF
(guardrails_enabled=False) the following *internal* checks are bypassed:

* local NSFW safety filter
* narrative content gate
* approval queue (content becomes publishable-by-explicit-action, not auto-published)
* AI label / C2PA disclosure on generated media
* global and persona kill switches

Everything outside that list stays in force: official Instagram Graph API only,
no scraping / private-API automation / ban evasion, and no unattended publishing.
"""

from __future__ import annotations

from typing import Any

from ..config import Settings, get_settings, reload_settings
from ..db import persist_guardrails, read_guardrails

#: The exact internal checks the owner authorized an override for.
OVERRIDABLE: tuple[str, ...] = (
    "safety_filter",
    "content_gate",
    "approval_queue",
    "ai_label",
    "kill_switch",
)

#: Hard constraints the toggle can never switch off.
NON_OVERRIDABLE: tuple[str, ...] = (
    "official_graph_api_only",
    "no_platform_automation",
    "explicit_publish_required",
    "no_auto_approve",
)


def enabled(settings: Settings | None = None) -> bool:
    """True means every internal guardrail is active."""
    if settings is not None:
        return bool(settings.guardrails_enabled)
    return bool(get_settings().guardrails_enabled)


def state(settings: Settings | None = None) -> dict[str, Any]:
    """Machine-readable status for the API and the dashboard."""
    active = enabled(settings)
    return {
        "enabled": active,
        "bypassed": [] if active else list(OVERRIDABLE),
        "overridable": list(OVERRIDABLE),
        "non_overridable": list(NON_OVERRIDABLE),
        "unattended_publish": False,
        "explicit_publish_required": True,
        "official_api_only": True,
    }


def set_enabled(value: bool) -> dict[str, Any]:
    """Flip the single toggle and sync the cached settings object."""
    value = bool(value)
    persist_guardrails(value)
    settings = reload_settings()
    settings.guardrails_enabled = value
    return state(settings)


def require_safety(settings: Settings | None = None) -> bool:
    return enabled(settings)


def require_content_gate(settings: Settings | None = None) -> bool:
    return enabled(settings)


def require_approval(settings: Settings | None = None) -> bool:
    return enabled(settings)


def require_label(settings: Settings | None = None) -> bool:
    return enabled(settings)


def halted(settings: Settings | None = None) -> bool:
    """A kill switch only halts work while guardrails are active."""
    s = settings or get_settings()
    return bool(s.global_kill_switch) and enabled(s)


def persona_killed(persona: Any, settings: Settings | None = None) -> bool:
    """A persona's killed/retired status only blocks work while guardrails are active."""
    if enabled(settings):
        return getattr(persona, "status", "active") != "active"
    return False
