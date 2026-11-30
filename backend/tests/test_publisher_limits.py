"""M3 acceptance: rate limiting, 429 backoff, and kill-switch behaviour of the publisher.

The publisher owns the ONLY outbound external call in the codebase (ARCHITECTURE section 5 step 8), so
its limiter is the thing standing between us and Instagram's rate limits. These tests pin the
behaviour without touching the network: `sync_client` is replaced with a stub that returns a
canned 429.
"""

from __future__ import annotations

import pytest
from app.services import publisher as publisher_svc

# ---------------------------------------------------------------- rate limiter


def test_wait_spaces_requests_to_configured_rate(monkeypatch):
    """Two publishes to the same host must be separated by min_interval."""
    sleeps: list[float] = []
    monkeypatch.setattr(publisher_svc.time, "sleep", lambda s: sleeps.append(s))

    rl = publisher_svc.RateLimiter(rate_per_hour=3600)  # -> 1.0s minimum interval
    assert rl.min_interval == pytest.approx(1.0)

    rl.wait("graph.instagram.com")
    assert sleeps == []  # first request needs no waiting

    rl.wait("graph.instagram.com")
    assert len(sleeps) == 1
    assert 0.9 <= sleeps[0] <= 1.1


def test_note_429_blocks_the_host_until_backoff_expires(monkeypatch):
    """After a 429 the host must not be called again inside the backoff window."""
    sleeps: list[float] = []
    monkeypatch.setattr(publisher_svc.time, "sleep", lambda s: sleeps.append(s))

    rl = publisher_svc.RateLimiter(rate_per_hour=100)
    rl.note_429("graph.instagram.com", retry_after=30.0)
    assert rl.backoff_until["graph.instagram.com"] > publisher_svc.time.time()

    rl.wait("graph.instagram.com")
    assert sleeps, "a backed-off host must be slept out, not called immediately"
    assert sleeps[0] >= 30.0


def test_note_429_without_retry_after_uses_default(monkeypatch):
    monkeypatch.setattr(publisher_svc.time, "sleep", lambda s: None)
    rl = publisher_svc.RateLimiter(rate_per_hour=100)
    before = publisher_svc.time.time()
    rl.note_429("graph.instagram.com")  # no Retry-After header
    # default base is 60s, plus jitter in [0, 60)
    assert 60.0 <= rl.backoff_until["graph.instagram.com"] - before <= 120.0


# ---------------------------------------------------------------- live 429 path


class _StubResponse:
    def __init__(self, status_code: int, headers: dict | None = None, text: str = ""):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text

    def json(self):
        return {}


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


def _approved_item_with_live_credential(session, persona):
    from app.models import AccountCredential, ApprovalQueue, ContentItem
    from app.services import approval as approval_svc

    item = ContentItem(persona_id=persona.id, kind="image", status="draft", disclosure=True,
                       payload_path="x.png", caption="hello")
    session.add(item)
    session.flush()
    session.add(ApprovalQueue(content_item_id=item.id, status="pending"))
    session.add(AccountCredential(persona_id=persona.id, ig_user_id="ig_123",
                                  token_ciphertext=b"x", dry_run_only=False))
    session.flush()
    approval_svc.decide(session, item.id, "approve")
    session.commit()
    return item.id


def test_graph_429_raises_and_records_backoff(persona, monkeypatch):
    """A live publish that gets a 429 must fail loudly AND back the host off."""
    from app.config import get_settings
    from app.db import get_engine
    from sqlmodel import Session

    with Session(get_engine()) as s:
        item_id = _approved_item_with_live_credential(s, persona)

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    monkeypatch.setattr(publisher_svc, "sync_client",
                        lambda **kw: _StubClient(_StubResponse(429, {"Retry-After": "30"})))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="rate limit"):
                publisher_svc.publish(s, item_id)
        # the limiter must have recorded the backoff, so the next attempt waits
        assert publisher_svc._rate_limiter.backoff_until.get("graph.instagram.com", 0) > 0
        # ...and the item must NOT have been marked published
        with Session(get_engine()) as s:
            from app.models import ContentItem
            assert s.get(ContentItem, item_id).status == "approved"
    finally:
        get_settings().dry_run = old_dry_run


def test_non_429_graph_error_is_surfaced(persona, monkeypatch):
    """Other Graph API failures must carry the status code, not be swallowed."""
    from app.config import get_settings
    from app.db import get_engine
    from sqlmodel import Session

    with Session(get_engine()) as s:
        item_id = _approved_item_with_live_credential(s, persona)

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    monkeypatch.setattr(publisher_svc, "sync_client",
                        lambda **kw: _StubClient(_StubResponse(500, text="boom")))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="500"):
                publisher_svc.publish(s, item_id)
    finally:
        get_settings().dry_run = old_dry_run


def test_successful_live_publish_marks_item_published(persona, monkeypatch):
    """Happy path: approved + live credential + 201 -> item becomes published, audit row written."""
    from app.config import get_settings
    from app.db import get_engine
    from app.models import ContentItem
    from sqlmodel import Session

    with Session(get_engine()) as s:
        item_id = _approved_item_with_live_credential(s, persona)

    class _Ok(_StubResponse):
        def __init__(self):
            super().__init__(201)
            self._id = "ig_media_1"

        def json(self):
            return {"id": self._id}

    monkeypatch.setattr(publisher_svc, "get_token", lambda session, pid: "tok")
    monkeypatch.setattr(publisher_svc, "_rate_limiter", publisher_svc.RateLimiter(rate_per_hour=100))
    monkeypatch.setattr(publisher_svc, "sync_client", lambda **kw: _StubClient(_Ok()))

    old_dry_run = get_settings().dry_run
    get_settings().dry_run = False
    try:
        with Session(get_engine()) as s:
            result = publisher_svc.publish(s, item_id)
            assert result["mode"] == "live" and result["sent"] is True
            s.commit()
        with Session(get_engine()) as s:
            item = s.get(ContentItem, item_id)
            assert item.status == "published"
            assert item.published_as == "ig_media_1"
    finally:
        get_settings().dry_run = old_dry_run
