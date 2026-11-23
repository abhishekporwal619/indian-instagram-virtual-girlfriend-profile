"""Publisher: live publishing safety gates and recoverable failure modes.

Test scenarios:
- Killed persona publish blocked
- Publish without credential blocked
- Non-2xx from /media_publish not recorded as published
- Failed publish leaves item in recoverable state
- Live publish path: /media then /media_publish calls
- 429 backoff for publish endpoint
"""

from __future__ import annotations

import pytest
from sqlmodel import Session, select

from app.db import get_engine
from app.models import AccountCredential, ApprovalQueue, ContentItem, Persona
from app.services import approval as approval_svc
from app.services import publisher as publisher_svc


def _draft(s: Session, persona_id: str, *, disclosure=True, kind="image"):
    item = ContentItem(persona_id=persona_id, kind=kind, status="draft", disclosure=disclosure,
                       payload_path="x.png", caption="hello")
    s.add(item)
    s.flush()
    s.add(ApprovalQueue(content_item_id=item.id, status="pending"))
    s.flush()
    return item


def _live_cred(s: Session, persona_id: str):
    """Credential with dry_run_only=false for live publishing tests."""
    s.add(AccountCredential(persona_id=persona_id, ig_user_id="ig_123",
                            token_ciphertext=b"live_token", dry_run_only=False))
    s.flush()


# ---------------------------------------------------------------- missing credential


def test_killed_persona_publish_is_blocked(persona, monkeypatch):
    """Kill switch for persona blocks publish even with approved item and live credential."""
    from app.config import get_settings
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _live_cred(s, persona.id)
        approval_svc.decide(s, item.id, "approve")
        s.commit()
        item_id = item.id
        # persona is read from the db_init session; load it here so the kill persists.
        p = s.exec(select(Persona).where(Persona.id == persona.id)).first()
        if p is not None:
            p.status = "killed"
            s.commit()
    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="persona kill switch"):
                publisher_svc.publish(s, item_id, actor="user")
    finally:
        get_settings().dry_run = old_dry_run


# ---------------------------------------------------------------- missing credential


def test_publish_without_credential_is_blocked(persona):
    """A persona without an AccountCredential cannot publish."""
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        approval_svc.decide(s, item_id, "approve")
        s.commit()
    with Session(get_engine()) as s:
        with pytest.raises(publisher_svc.PublishError, match="no AccountCredential"):
            publisher_svc.publish(s, item_id, actor="user")


# ---------------------------------------------------------------- recoverable failure


class _StubResponse:
    """Stub for Graph API responses."""
    def __init__(self, status_code: int, headers: dict | None = None, text: str = "", id: str | None = None):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text
        self._id = id

    def json(self):
        return {"id": self._id} if self._id else {}


class _StubClient:
    """Context manager standing in for netguard.sync_client."""
    def __init__(self, response: _StubResponse):
        self._response = response

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, data=None):
        return self._response


def _non_2xx_publish_response():
    """Return a 500 error from /media_publish."""
    return _StubResponse(
        500,
        text="Internal Server Error: failed to publish",
        id=None  # No media ID returned
    )


def _ok_media_create_response():
    """Return a 201 from /media with media id."""
    return _StubResponse(
        201,
        text="",
        id="ig_media_123"
    )


def test_non_2xx_publish_does_not_mark_item_published(persona, monkeypatch):
    """
    A non-2xx from /media_publish must NOT mark the item as published.
    The item must remain in its previous state (approved) and be recoverable.
    """
    from app.config import get_settings
    from app.db import get_engine

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _live_cred(s, persona.id)
        approval_svc.decide(s, item.id, "approve")
        s.commit()
        item_id = item.id

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    
    # /media succeeds but /media_publish fails with 500
    monkeypatch.setattr(publisher_svc, "sync_client", lambda **kw: _StubClient(_non_2xx_publish_response()))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="500"):
                publisher_svc.publish(s, item_id)
        s.commit()
        
        # Verify item is NOT marked as published
        with Session(get_engine()) as s:
            item = s.get(ContentItem, item_id)
            assert item.status == "approved", "Item should remain in approved state, not published"
            assert item.published_as is None, "published_as should not be set on failure"
    finally:
        get_settings().dry_run = old_dry_run


def test_failed_publish_stays_recoverable_with_audit_log(persona, monkeypatch):
    """
    A failed publish logs an audit entry with the error and leaves the item
    in a recoverable state (approved, not published).
    """
    from app.models import AuditLog
    from app.config import get_settings
    from app.db import get_engine

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _live_cred(s, persona.id)
        approval_svc.decide(s, item.id, "approve")
        s.commit()
        item_id = item.id

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    
    # Simulate /media succeeding then /media_publish failing.
    # NOTE: sync_client is invoked once by _graph_post AND once by _graph_publish, so we must
    # reuse a single client instance across both calls (else the second client starts at
    # call_count=0 and returns the 201 media response instead of the 500 publish response).
    class _TwoCallClient:
        def __init__(self):
            self.call_count = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, data=None):
            self.call_count += 1
            if self.call_count == 1:
                # First call: /media succeeds
                return _StubResponse(201, id="ig_media_123")
            else:
                # Second call: /media_publish fails
                return _StubResponse(500, text="failed to publish", id=None)

    _client = _TwoCallClient()
    monkeypatch.setattr(publisher_svc, "sync_client", lambda **kw: _client)

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="500"):
                publisher_svc.publish(s, item_id)
            # Commit inside the session: append_audit() leaves the commit to the caller,
            # and a commit issued after the `with` block closes the session is a no-op.
            s.commit()
        
        # Verify audit log has a publish attempt with error
        with Session(get_engine()) as s:
            audit = s.exec(
                select(AuditLog).where(
                    AuditLog.action == "publish",
                    AuditLog.subject_type == "content_item",
                    AuditLog.subject_id == str(item_id)
                )
            ).first()
            assert audit is not None, "Audit row should exist for failed publish"
            assert audit.detail.get("error") is not None, "Error should be recorded in audit"
    finally:
        get_settings().dry_run = old_dry_run


# ---------------------------------------------------------------- live publish path


class _TwoCallStubClient:
    """
    Stand-in that simulates the two-step Graph API publish flow:
    1. POST /{ig_user_id}/media (create media container)
    2. POST /{ig_user_id}/media_publish (publish to make it live)
    """
    def __init__(self, media_response: _StubResponse, publish_response: _StubResponse):
        self._media_response = media_response
        self._publish_response = publish_response
        self.call_count = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, data=None):
        self.call_count += 1
        if self.call_count == 1:
            return self._media_response
        else:
            return self._publish_response


def test_live_publish_path_calls_media_then_media_publish(persona, monkeypatch):
    """
    Live publish flow:
    1. POST /{ig_user_id}/media (create container)
    2. POST /{ig_user_id}/media_publish (publish container)
    
    The publisher must make BOTH calls in sequence for a live publish to succeed.
    """
    from app.models import ContentItem
    from app.config import get_settings
    from app.db import get_engine

    # Happy path: both calls succeed
    media_resp = _StubResponse(201, id="ig_media_123")
    publish_resp = _StubResponse(201, id=None, text="Published successfully")

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _live_cred(s, persona.id)
        approval_svc.decide(s, item.id, "approve")
        s.commit()
        item_id = item.id

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    monkeypatch.setattr(publisher_svc, "sync_client", lambda **kw: _TwoCallStubClient(media_resp, publish_resp))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            result = publisher_svc.publish(s, item_id)
            assert result["mode"] == "live"
            assert result["sent"] is True
            s.commit()
        
        # Verify item is now published
        with Session(get_engine()) as s:
            item = s.get(ContentItem, item_id)
            assert item.status == "published"
            assert item.published_as == "ig_media_123"
    finally:
        get_settings().dry_run = old_dry_run


def test_live_publish_path_requires_both_media_and_publish_calls(persona, monkeypatch):
    """
    If /media succeeds but /media_publish fails, the item must NOT be marked published.
    The live path requires both calls to succeed.
    """
    from app.models import ContentItem
    from app.config import get_settings
    from app.db import get_engine

    # /media succeeds, /media_publish fails
    media_resp = _StubResponse(201, id="ig_media_123")
    publish_resp = _StubResponse(500, text="Failed to publish", id=None)

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _live_cred(s, persona.id)
        approval_svc.decide(s, item.id, "approve")
        s.commit()
        item_id = item.id

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    _client = _TwoCallStubClient(media_resp, publish_resp)
    monkeypatch.setattr(publisher_svc, "sync_client", lambda **kw: _client)

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="500"):
                publisher_svc.publish(s, item_id)
            s.commit()
        
        # Item should NOT be published
        with Session(get_engine()) as s:
            item = s.get(ContentItem, item_id)
            assert item.status == "approved"
            assert item.published_as is None
    finally:
        get_settings().dry_run = old_dry_run


# ---------------------------------------------------------------- rate limit


def test_publish_429_raises_and_records_backoff(persona, monkeypatch):
    """A live publish that gets a 429 must fail loudly AND back the host off."""
    from app.models import ContentItem
    from app.config import get_settings
    from app.db import get_engine

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _live_cred(s, persona.id)
        approval_svc.decide(s, item.id, "approve")
        s.commit()
        item_id = item.id

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    monkeypatch.setattr(publisher_svc, "sync_client", lambda **kw: _StubClient(_StubResponse(429, {"Retry-After": "30"})))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="rate limit"):
                publisher_svc.publish(s, item_id)
        s.commit()
        
        # Verify backoff was recorded
        assert publisher_svc._rate_limiter.backoff_until.get("graph.instagram.com", 0) > 0
        
        # Item should NOT be published
        with Session(get_engine()) as s:
            item = s.get(ContentItem, item_id)
            assert item.status == "approved"
    finally:
        get_settings().dry_run = old_dry_run


# ---------------------------------------------------------------- dry-run credential


def test_live_publish_with_dry_run_credential_stays_dry_run(persona, monkeypatch):
    """
    Even if /media and /media_publish would succeed, a credential with dry_run_only=true
    must keep the publish in dry-run mode.
    """
    from app.models import ContentItem
    from app.config import get_settings
    from app.db import get_engine

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.add(AccountCredential(persona_id=persona.id, ig_user_id="ig_123",
                                token_ciphertext=b"tok", dry_run_only=True))
        s.commit()
        item_id = item.id

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            approval_svc.decide(s, item_id, "approve")
            s.commit()
            result = publisher_svc.publish(s, item_id)
            s.commit()
        
        # Should remain dry-run despite /media and /media_publish being callable
        assert result["mode"] == "dry_run"
        assert result["sent"] is False
        
        with Session(get_engine()) as s:
            item = s.get(ContentItem, item_id)
            assert item.status == "approved"  # Not flipped to published
    finally:
        get_settings().dry_run = old_dry_run
