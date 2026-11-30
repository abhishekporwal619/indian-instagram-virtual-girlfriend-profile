"""Owner-authorized internal guardrail override — one toggle, explicit scope.

docs/GUARDRAILS.md section 4a is the authority for this module. The override exists for
*content policy* only. When it is OFF (guardrails_enabled=False) these internal
checks are bypassed:

* narrative content gate
* approval queue (content becomes publishable-by-explicit-action, never auto-published)

The following are **always on** and the toggle can never switch them off:

* local NSFW safety filter
* AI label / C2PA disclosure on generated media
* global and persona kill switches
* official Instagram Graph API only
* no platform automation / ban evasion
* explicit publish required, no auto-approve

Rationale: the override is a content-policy lever, not a licence to ship
photoreal humans with no disclosure, no safety filter and no emergency brake.
A single toggle that removed disclosure *and* the kill switch at once turned an
operator convenience into a systemic risk (see docs/CTO_ASSESSMENT_AND_PLAN.md
section 2). Everything outside the overridable list stays in force.
"""

from __future__ import annotations

from typing import Any

from ..config import Settings, get_settings, reload_settings
from ..db import persist_guardrails

#: The exact internal checks the owner may override. Deliberately small.
OVERRIDABLE: tuple[str, ...] = (
    "content_gate",
    "approval_queue",
)

#: Always-on internal controls; the toggle must never disable these.
ALWAYS_ON: tuple[str, ...] = (
    "safety_filter",
    "ai_label",
    "kill_switch",
)

#: Hard constraints the toggle can never switch off.
NON_OVERRIDABLE: tuple[str, ...] = (
    "official_graph_api_only",
    "no_platform_automation",
    "explicit_publish_required",
    "no_auto_approve",
    "safety_filter",
    "ai_label",
    "kill_switch",
)


def enabled(settings: Settings | None = None) -> bool:
    """True means every overridable guardrail is active."""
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
        "always_on": list(ALWAYS_ON),
        "non_overridable": list(NON_OVERRIDABLE),
        "unattended_publish": False,
        "explicit_publish_required": True,
        "official_api_only": True,
        "browser_lane": _browser_lane_state(settings),
    }


def _browser_lane_state(settings: Settings | None) -> dict[str, Any]:
    """H2 view for the dashboard. Imported lazily: lane.py imports this module."""
    from . import lane  # local import keeps the guardrails module dependency-free at import

    st = lane.state(settings)
    return {
        "enabled": st["enabled"],
        "unattended_publish": st["unattended_publish"],
        "max_posts_per_cycle": st["max_posts_per_cycle"],
        "operator_idle_timeout_s": st["operator_idle_timeout_s"],
        "confirmation_ttl_s": st["confirmation_ttl_s"],
        "live_sessions": sum(1 for s in st["sessions"] if s["live"]),
    }


def set_enabled(value: bool) -> dict[str, Any]:
    """Flip the single toggle and sync the cached settings object."""
    value = bool(value)
    persist_guardrails(value)
    settings = reload_settings()
    settings.guardrails_enabled = value
    return state(settings)


def require_safety(settings: Settings | None = None) -> bool:
    """The NSFW safety filter is not overridable — always required."""
    return True


def require_content_gate(settings: Settings | None = None) -> bool:
    return enabled(settings)


def require_approval(settings: Settings | None = None) -> bool:
    return enabled(settings)


def require_label(settings: Settings | None = None) -> bool:
    """AI disclosure / C2PA labelling is not overridable — always required."""
    return True


def halted(settings: Settings | None = None) -> bool:
    """The global kill switch always halts work, regardless of the override."""
    s = settings or get_settings()
    return bool(s.global_kill_switch)


def persona_killed(persona: Any, settings: Settings | None = None) -> bool:
    """A persona's killed/retired status always blocks work."""
    return getattr(persona, "status", "active") != "active"
