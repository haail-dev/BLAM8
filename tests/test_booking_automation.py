"""Automatic delivery owns the action. Drafts and general send rights cannot grant it."""
import asyncio
import json

import pytest

from app import agent, booking_automation, pipeline
from tests.booking_fixtures import carried_config
from tests.test_scheduling_pipeline import EMAIL, Env


def deliver(email=EMAIL, automatic=True):
    asyncio.run(pipeline.draft_for_email("t1", email, source_message_id="m1", auto_send_ok=automatic))


@pytest.mark.parametrize("routine", [False, True])
@pytest.mark.parametrize("booking", [False, True])
@pytest.mark.parametrize("hold", [False, True])
def test_independent_permissions(monkeypatch, routine, booking, hold):
    env = Env(monkeypatch, auto_send=routine, auto_book=booking, place_hold=hold)
    deliver()
    assert bool(env.named("send_reply")) == (booking if hold else routine)
    assert bool(env.named("link")) == hold
    assert bool(env.named("resolve")) == (booking and hold)


def test_discount_cannot_ride_a_booking_even_if_misclassified(monkeypatch):
    env = Env(monkeypatch, auto_send=True, auto_book=True)
    deliver({**EMAIL, "body": "Can we book this weekend? Also could we have a 20% discount?"})
    assert env.named("link") and not env.named("resolve") and not env.named("send_reply")


@pytest.mark.parametrize("intent", ["move", "cancel"])
@pytest.mark.parametrize("case", ["enabled", "other_permission", "owner", "manual", "duplicate",
                                  "mixed", "redraft", "failure", "revoked", "twice"])
def test_only_authorised_fresh_changes_execute(monkeypatch, intent, case):
    env = Env(monkeypatch, auto_send=case != "enabled", created=case != "duplicate")
    permission = booking_automation.PERMISSIONS[intent]
    cfg = carried_config({"intake_configured_at": "2026-01-01", "auto_book": True,
                          "auto_reschedule": True, "auto_cancel": True, permission: case != "other_permission"})
    monkeypatch.setattr(pipeline.db, "get_scheduling_config", lambda *a, **k: dict(cfg))
    monkeypatch.setattr(pipeline.db, "bookings_for_contact", lambda *a, **k: [
        {"booking_ref": "BK-1234", "status": "confirmed", "booking_date": "2027-02-01"}])
    events = []
    def make(*a, **kw):
        def act(name, args):
            events.append(name)
            if case == "failure":
                return {"error": "unavailable"}
            return {"booking_ref": "BK-1234", "moved": intent == "move", "cancelled": intent == "cancel",
                    "date": "2027-02-06", "window": "14:00", "status": "confirmed"}
        return act, {"bookings": []}
    monkeypatch.setattr(pipeline.scheduling, "make_executor", make)
    async def draft(*a, tool_executor, **kw):
        for _ in range(2 if case == "twice" else 1):
            result = tool_executor(intent + "_booking", {"booking_ref": "BK-1234"})
            assert result["pending_change"] and not events
        if case == "revoked":
            cfg[permission] = False
        return agent.DraftResult("Done!", {}, "m", booking_intent="mixed" if case == "mixed" else intent,
                                 owner_check="Check first" if case == "owner" else "")
    monkeypatch.setattr(pipeline.agent, "draft_reply", draft)
    if case == "redraft":
        review = {}
        asyncio.run(pipeline.redraft_email_log("t1", "log-1", review=review))
        assert review.get("booking")
    else:
        deliver(automatic=case != "manual")
    assert events == ([intent + "_booking"] if case in ("enabled", "failure") else [])
    assert bool(env.named("send_reply")) == (case == "enabled")
    if case == "enabled":
        body = env.named("send_reply")[0][1][3]
        assert "BK-1234" in body and "Done!" not in body
        assert ("cancelled" if intent == "cancel" else "14:00") in body


def test_only_scoped_questions_can_use_new_booking_permission():
    def decide(intent, reply, flags=None):
        return booking_automation.decision(agent.DraftResult(reply, {}, "m", booking_intent=intent),
            {}, EMAIL, flags or {"scheduling": True}, {"auto_book": True})
    assert decide("enquiry", "What time would you arrive?") == ("auto_book", "")
    assert decide("enquiry", "You are booked.")[1]
    assert decide("enquiry", "What time?", {"scheduling": False})[1]
    assert decide("new", "You are booked.")[1]
    for value in ("mixed", "unknown", "review", None):
        assert agent._parse_draft(json.dumps({"booking_intent": value}))["booking_intent"] in ("mixed", "review")


def test_missing_information_can_be_requested_without_confirming(monkeypatch):
    env = Env(monkeypatch, auto_book=True, place_hold=False)
    def make(*a, **kw):
        state = {"bookings": []}
        def execute(*args):
            state["bookings"].append({"id": "b1", "status": "offered"})
            return {"error": "missing_info", "reserved": True, "missing": ["Collection time"]}
        return execute, state
    async def draft(*a, tool_executor, **kw):
        tool_executor("hold_booking", {})
        return agent.DraftResult("What time will you collect?", {}, "m", booking_intent="enquiry")
    monkeypatch.setattr(pipeline.scheduling, "make_executor", make)
    monkeypatch.setattr(pipeline.agent, "draft_reply", draft)
    deliver()
    assert env.named("link") and env.named("send_reply") and not env.named("resolve")


def test_change_permission_does_not_authorise_new_booking(monkeypatch):
    env = Env(monkeypatch, auto_send=True)
    cfg = carried_config({"intake_configured_at": "2026-01-01", "auto_cancel": True, "auto_reschedule": True})
    monkeypatch.setattr(pipeline.db, "get_scheduling_config", lambda *a, **k: cfg)
    deliver()
    assert env.named("link") and not env.named("send_reply") and not env.named("resolve")
