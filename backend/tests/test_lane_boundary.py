"""The H2 refusal boundary: no code path may drive the browser lane unattended.

Owner signature 2026-11-30 (`SIGN C1=C C4=accepted 5=5a`). GUARDRAILS H2 was amended from a
blanket ban to a *monitored* lane, and that amendment is only safe if the monitored-ness is
enforced in code rather than promised in prose. Each test below pins one clause:

    clause 1  one already-approved draft at a time
    clause 2  an operator is watching — heartbeat fresh, never inferred
    clause 3  an explicit per-send confirmation row, single-use, expiring
    clause 4  nothing beyond that draft

Plus the C1 serial rule (one post per cycle) and the default-off switch. These are refusal
tests: the passing outcome is an exception, not a publish.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta

import pytest
from app.audit import verify_chain
from app.config import Settings, get_settings
from app.db import get_engine
from app.models import ApprovalQueue, AuditLog, ContentItem
from app.services import lane
from sqlmodel import Session, select

T0 = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


def _settings(**kw) -> Settings:
    return Settings(
        **{
            "dry_run": True,
            "browser_enabled": True,
            "operator_idle_timeout_s": 90.0,
            "lane_confirmation_ttl_s": 120.0,
            "global_kill_switch": False,
            **kw,
        }
    )


@pytest.fixture(autouse=True)
def _clean_lane():
    lane.reset()
    yield
    lane.reset()


@pytest.fixture()
def session(db_init):
    with Session(get_engine()) as s:
        yield s


def _item(session: Session, persona_id: str, *, status: str = "approved",
          disclosure: bool = True, caption: str = "hello") -> ContentItem:
    item = ContentItem(persona_id=persona_id, kind="post", status=status,
                       disclosure=disclosure, caption=caption)
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def _send_recorder():
    calls: list[int] = []

    def _send():
        calls.append(1)
        return "sent"

    return _send, calls


# ----------------------------------------------------------------- clause 0: default off


def test_lane_is_off_by_default_and_says_so():
    """A fresh checkout cannot drive a browser; the dashboard is told the same truth."""
    default = Settings()
    assert default.browser_enabled is False

    st = lane.state(default)
    assert st["enabled"] is False
    assert st["unattended_publish"] is False
    assert st["max_posts_per_cycle"] == 1
    assert lane.MAX_POSTS_PER_CYCLE == 1

    with pytest.raises(lane.LaneRefused) as exc:
        lane.begin_session("Abhishek", settings=default, now=T0)
    assert exc.value.code == "lane_disabled"


def test_disabled_lane_refuses_even_with_live_operator_and_confirmation(session):
    """Flipping the switch off must kill a lane that is already half-way through."""
    live = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=live, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=live, now=T0)["token"]

    off = _settings(browser_enabled=False)
    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=send, settings=off, now=T0)
    assert exc.value.code == "lane_disabled"
    assert calls == []


def test_halted_studio_cannot_open_a_lane():
    with pytest.raises(lane.LaneRefused) as exc:
        lane.begin_session("Abhishek", settings=_settings(global_kill_switch=True), now=T0)
    assert exc.value.code == "halted"


# --------------------------------------------------------- clause 2: an operator is watching


def test_anonymous_operator_is_unattended_automation_in_disguise():
    for name in ("", "   ", None):
        with pytest.raises(lane.LaneRefused) as exc:
            lane.begin_session(name, settings=_settings(), now=T0)  # type: ignore[arg-type]
        assert exc.value.code == "operator_required"


def test_send_without_a_session_is_refused(session):
    item = _item(session, "p1")
    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=None, content_item_id=item.id, token="whatever",
                          send=send, settings=_settings(), now=T0)  # type: ignore[arg-type]
    assert exc.value.code == "operator_absent"
    assert calls == []


def test_stale_heartbeat_is_treated_as_unattended(session):
    """The operator walked away. 91 seconds later the lane is not monitored any more."""
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]

    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=send, settings=st, now=T0 + timedelta(seconds=91))
    assert exc.value.code == "operator_stale"
    assert calls == []


def test_heartbeat_keeps_the_lane_alive_but_state_reports_freshness(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    lane.heartbeat(sid, now=T0 + timedelta(seconds=80))
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0 + timedelta(seconds=85))["token"]

    send, calls = _send_recorder()
    assert lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                             send=send, settings=st,
                             now=T0 + timedelta(seconds=100)) == "sent"
    assert calls == [1]

    live = [s for s in lane.state(st, now=T0 + timedelta(seconds=100))["sessions"] if s["live"]]
    assert len(live) == 1 and live[0]["sends"] == 1


def test_operator_stopping_stops_the_lane(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]
    lane.end_session(sid, now=T0)

    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=send, settings=st, now=T0 + timedelta(seconds=1))
    assert exc.value.code == "operator_absent"
    assert calls == []


def test_ending_a_session_burns_its_pending_confirmations(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]
    lane.end_session(sid, now=T0)
    assert lane.state(st, now=T0)["pending_confirmations"] == 0

    with pytest.raises(lane.LaneRefused):
        lane.assert_confirmed(session, session_id=sid, content_item_id=item.id, token=token,
                              now=T0)


# ------------------------------------------------- clause 3: an explicit per-send confirmation


def test_no_confirmation_no_send(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)

    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token="not-a-token",
                          send=send, settings=st, now=T0)
    assert exc.value.code == "unconfirmed"
    assert calls == []
    assert session.exec(select(AuditLog).where(AuditLog.action == "lane_send_attempt")).all() == []


def test_confirmation_row_is_written_and_chain_stays_valid(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    lane.confirm_send(session, session_id=sid, content_item_id=item.id, settings=st, now=T0)

    assert lane.confirmation_row_count(session, item.id) == 1
    ok, rows, bad = verify_chain(session)
    assert ok is True and bad is None and rows >= 1


def test_confirmation_is_bound_to_one_draft(session):
    st = _settings()
    a = _item(session, "p1", caption="a")
    b = _item(session, "p1", caption="b")
    sid_a = lane.begin_session("Abhishek", settings=st, now=T0)
    sid_b = lane.begin_session("Abhishek", settings=st, now=T0)
    token_a = lane.confirm_send(session, session_id=sid_a, content_item_id=a.id,
                                settings=st, now=T0)["token"]
    lane.confirm_send(session, session_id=sid_b, content_item_id=b.id, settings=st, now=T0)

    with pytest.raises(lane.LaneRefused) as exc:
        lane.assert_confirmed(session, session_id=sid_b, content_item_id=b.id, token=token_a,
                              now=T0)
    assert exc.value.code == "wrong_item"

    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused):
        lane.guarded_send(session, session_id=sid_b, content_item_id=b.id, token=token_a,
                          send=send, settings=st, now=T0)
    assert calls == []


def test_confirmation_is_single_use(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]
    send, calls = _send_recorder()
    lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                      send=send, settings=st, now=T0)

    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=send, settings=st, now=T0)
    assert exc.value.code == "unconfirmed"
    assert calls == [1]


def test_confirmation_expires(session):
    st = _settings(lane_confirmation_ttl_s=5.0)
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]

    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=send, settings=st, now=T0 + timedelta(seconds=6))
    assert exc.value.code == "confirmation_expired"
    assert calls == []


def test_one_draft_at_a_time_per_session(session):
    st = _settings()
    a = _item(session, "p1", caption="a")
    b = _item(session, "p1", caption="b")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    lane.confirm_send(session, session_id=sid, content_item_id=a.id, settings=st, now=T0)

    with pytest.raises(lane.LaneRefused) as exc:
        lane.confirm_send(session, session_id=sid, content_item_id=b.id, settings=st, now=T0)
    assert exc.value.code == "one_draft_at_a_time"


# ----------------------------------------------------- clause 1: only approved, labelled drafts


def test_unapproved_draft_cannot_be_confirmed(session):
    st = _settings()
    item = _item(session, "p1", status="draft")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    with pytest.raises(lane.LaneRefused) as exc:
        lane.confirm_send(session, session_id=sid, content_item_id=item.id, settings=st, now=T0)
    assert exc.value.code == "not_approved"


def test_approved_draft_without_disclosure_label_is_refused(session):
    st = _settings()
    item = _item(session, "p1", status="approved", disclosure=False)
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    with pytest.raises(lane.LaneRefused) as exc:
        lane.confirm_send(session, session_id=sid, content_item_id=item.id, settings=st, now=T0)
    assert exc.value.code == "unlabelled"


def test_approved_draft_disapproved_after_confirmation_cannot_send(session):
    """Confirmation is not a bypass: the status is re-checked inside the funnel."""
    st = _settings()
    item = _item(session, "p1", status="approved")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]
    item.status = "rejected"
    session.add(item)
    session.commit()

    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=send, settings=st, now=T0)
    assert exc.value.code == "not_approved"
    assert calls == []


# ---------------------------------------------------------------- C1: one post per cycle


def test_second_post_refused_while_one_awaits_approval(session):
    st = _settings()
    a = _item(session, "p1", status="review")
    b = _item(session, "p1", status="approved", caption="b")
    session.add(ApprovalQueue(content_item_id=a.id, status="pending"))
    session.commit()

    with pytest.raises(lane.LaneRefused) as exc:
        lane.assert_single_post_cycle(session, "p1")
    assert exc.value.code == "cycle_busy"
    assert a.id in str(exc.value)

    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=b.id,
                             settings=st, now=T0)["token"]
    send, calls = _send_recorder()
    with pytest.raises(lane.LaneRefused) as exc:
        lane.guarded_send(session, session_id=sid, content_item_id=b.id, token=token,
                          send=send, settings=st, now=T0)
    assert exc.value.code == "cycle_busy"
    assert calls == []


def test_cycle_frees_once_the_post_is_sent(session):
    st = _settings()
    a = _item(session, "p1", status="approved")
    with pytest.raises(lane.LaneRefused):
        lane.assert_single_post_cycle(session, "p1")  # approved-and-unsent holds the cycle
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=a.id,
                             settings=st, now=T0)["token"]
    send, _ = _send_recorder()
    lane.guarded_send(session, session_id=sid, content_item_id=a.id, token=token,
                      send=send, settings=st, now=T0)

    a.status = "published"
    session.add(a)
    session.commit()

    lane.assert_single_post_cycle(session, "p1")  # now free
    lane.assert_single_post_cycle(session, "p2")  # other personas unaffected


def test_approved_but_unsent_post_holds_the_cycle(session):
    _item(session, "p1", status="approved")
    with pytest.raises(lane.LaneRefused) as exc:
        lane.assert_single_post_cycle(session, "p1")
    assert exc.value.code == "cycle_busy"
    held = lane.post_in_flight(session, "p1")
    assert held is not None and held["state"] == "approved_not_sent"


# ---------------------------------------------------------------- the funnel is the only door


def test_guarded_send_is_the_only_public_function_that_runs_a_send():
    """Structural claim: one funnel. Any future 'send' helper surfaces here."""
    runners = []
    for name, obj in vars(lane).items():
        if name.startswith("_") or not inspect.isfunction(obj):
            continue
        params = inspect.signature(obj).parameters
        if "send" in params:
            runners.append(name)
    assert runners == ["guarded_send"]

    src = inspect.getsource(lane.guarded_send)
    for bypass in ("force", "skip", "unsafe", "override", "dry_run"):
        assert bypass not in inspect.signature(lane.guarded_send).parameters
    assert "assert_operator_present" in src
    assert "assert_confirmed" in src
    assert "assert_single_post_cycle" in src


def test_send_failure_is_recorded_and_reraised(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id,
                             settings=st, now=T0)["token"]

    def _boom():
        raise RuntimeError("browser detached")

    with pytest.raises(RuntimeError, match="browser detached"):
        lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                          send=_boom, settings=st, now=T0)

    actions = [r.action for r in session.exec(select(AuditLog)).all()]
    assert "lane_send_failed" in actions
    assert "lane_send_ok" not in actions
    ok, _, bad = verify_chain(session)
    assert ok is True and bad is None


def test_successful_send_leaves_a_full_audit_trail(session):
    st = _settings()
    item = _item(session, "p1")
    sid = lane.begin_session("Abhishek", settings=st, now=T0)
    token = lane.confirm_send(session, session_id=sid, content_item_id=item.id, actor="abhishek",
                             settings=st, now=T0)["token"]
    send, _ = _send_recorder()
    assert lane.guarded_send(session, session_id=sid, content_item_id=item.id, token=token,
                             send=send, actor="abhishek", settings=st, now=T0) == "sent"

    rows = session.exec(
        select(AuditLog).where(AuditLog.subject_id == item.id).order_by(AuditLog.id)
    ).all()
    assert [r.action for r in rows] == [
        "lane_send_confirmed", "lane_send_consumed", "lane_send_attempt", "lane_send_ok",
    ]
    assert all(r.actor == "abhishek" for r in rows)
    assert all(r.detail.get("operator") == "Abhishek" or r.action == "lane_send_consumed"
               for r in rows)


def test_guardrails_state_reports_the_lane_without_lying():
    """The dashboard's H2 view is derived from the lane, not hard-coded."""
    from app.services import guardrails

    st = guardrails.state(get_settings())["browser_lane"]
    assert st["enabled"] is False
    assert st["unattended_publish"] is False
    assert st["max_posts_per_cycle"] == 1
    assert st["live_sessions"] == 0