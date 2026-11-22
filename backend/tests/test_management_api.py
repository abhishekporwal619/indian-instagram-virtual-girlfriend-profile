"""Tests for the management API (routes.py) — mount, personas, activity, guidance, revoke."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.models import (
    AccountCredential, AuditLog, ContentItem, Persona,
)


def test_api_router_mounted():
    """The /api/* routes are registered on the app."""
    from app.api import routes
    assert routes.router.prefix == "/api"
    assert len(routes.router.routes) == 10
    paths = [r.path for r in routes.router.routes]
    expected = [
        "/api/personas/{slug}/detail",
        "/api/personas/{slug}",
        "/api/accounts",
        "/api/credentials",
        "/api/credentials/{slug}/live",
        "/api/credentials/{slug}/verify",
        "/api/credentials/{slug}/revoke",
        "/api/activity",
        "/api/guidance",
        "/api/playbook",
    ]
    assert sorted(paths) == sorted(expected)


def test_activity_resolves_real_persona():
    """Activity rows resolve the correct persona via subject_id."""
    meera = Persona(
        id="meera-uid", slug="meera", display_name="Meera",
        account_handle="meera", status="active", age_band="23-30",
        bio="", disclosure_line="", locale="en-IN", languages={},
        occupation="", personality={}, aesthetic="", cadence={},
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    content = ContentItem(
        id="content-1", persona_id=meera.id, kind="image", status="draft",
        caption="Test", consistency_score=None, disclosure=True,
        payload_path="", seed=None, model_hash=None,
        created_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    audit = AuditLog(
        id=1, ts=datetime(2026, 1, 3, tzinfo=timezone.utc), actor="test",
        action="generate", subject_type="content_item", subject_id=content.id,
        payload_hash="abc123", row_hash="abc123", detail={},
    )

    # Mock the session to return the content item and persona
    mock_session = MagicMock()
    # First call: select(AuditLog) -> returns audit
    mock_exec_audit = MagicMock()
    mock_exec_audit.all.return_value = [audit]
    # Second call: select(ContentItem) -> returns content
    mock_exec_content = MagicMock()
    mock_exec_content.first.return_value = content
    # Third call: select(Persona) -> returns meera
    mock_exec_persona = MagicMock()
    mock_exec_persona.first.return_value = meera

    # Chain: exec(select(AuditLog)).all() -> [audit]
    # Then for each audit, we need to return content and meera
    mock_session.exec.side_effect = [
        mock_exec_audit,  # select(AuditLog)
        mock_exec_content,  # select(ContentItem)
        mock_exec_persona,  # select(Persona)
    ]

    from app.services.activity import activity as get_activity
    out = get_activity(mock_session, 50, None)
    assert len(out) == 1
    assert out[0]["persona"] == "meera"
    assert out[0]["persona_name"] == "Meera"

    # A persona filter must exclude non-matching rows, not relabel them as None.
    audit_q = MagicMock()
    audit_q.all.return_value = [audit]
    mock_session.exec.side_effect = [audit_q, mock_exec_content, mock_exec_persona]
    assert get_activity(mock_session, 50, "someone-else") == []
    assert out[0]["persona_handle"] == "meera"


def test_activity_filters_by_persona_slug():
    """Activity endpoint honours the persona_slug filter."""
    meera = Persona(
        id="meera-uid", slug="meera", display_name="Meera",
        account_handle="meera", status="active", age_band="23-30",
        bio="", disclosure_line="", locale="en-IN", languages={},
        occupation="", personality={}, aesthetic="", cadence={},
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    content = ContentItem(
        id="content-1", persona_id=meera.id, kind="image", status="draft",
        caption="Test", consistency_score=None, disclosure=True,
        payload_path="", seed=None, model_hash=None,
        created_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    audit = AuditLog(
        id=1, ts=datetime(2026, 1, 3, tzinfo=timezone.utc), actor="test",
        action="generate", subject_type="content_item", subject_id=content.id,
        payload_hash="abc123", row_hash="abc123", detail={},
    )

    mock_session = MagicMock()
    mock_session.exec.side_effect = [
        MagicMock(all=lambda: [audit]),
        MagicMock(first=lambda: content),
        MagicMock(first=lambda: meera),
    ]

    from app.services.activity import activity as get_activity
    out = get_activity(mock_session, 50, "meera")
    assert len(out) == 1
    assert out[0]["persona"] == "meera"


def test_guidance_returns_without_raising():
    """Guidance endpoint returns a list without raising."""
    from app.models import Persona
    from datetime import datetime, timezone
    mock_engine = MagicMock()
    mock_session = MagicMock()
    # Seed a persona for the guidance function to query
    persona = Persona(
        id="test-uid", slug="test", display_name="Test",
        account_handle="test", status="active", age_band="23-30",
        bio="", disclosure_line="", locale="en-IN", languages={},
        occupation="", personality={}, aesthetic="", cadence={},
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    mock_session.exec.return_value.all.return_value = [persona]
    mock_engine.connect.return_value.__enter__.return_value = mock_session
    with patch("app.api.routes._engine", mock_engine):
        with TestClient(app) as client:
            r = client.get("/api/guidance")
            assert r.status_code == 200
            data = r.json()
            assert isinstance(data, list)



