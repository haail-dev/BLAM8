"""Scheduled check boundaries through the approval route and one-off worker."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app import concierge, concierge_actions as actions, concierge_checks as checks, db
from tests.test_concierge_tap_only_delete import T1, _post, world, qrig, rig  # noqa: F401


@pytest.fixture
def active(monkeypatch):
    monkeypatch.setattr(checks.settings, "concierge_checks", True)
    monkeypatch.setattr(checks, "background_jobs_on", lambda: True)
    monkeypatch.setattr(db, "get_member", lambda *a: {"role": "owner", "active": True, "user_id": "u1"})
    monkeypatch.setattr(db, "get_tenant", lambda *a: {"id": T1})
    monkeypatch.setattr(db, "module_active", lambda *a, **kw: True)
    monkeypatch.setattr(checks.trial, "is_active", lambda t: True)
    monkeypatch.setattr(checks, "now", lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))


def test_scope_and_time_authority(active, monkeypatch):
    def kinds(enabled):
        return concierge.answer_tool(checks=enabled)["input_schema"]["properties"]["action"]["properties"]
    assert "schedule_check" not in kinds(False)["kind"]["enum"]
    assert "schedule_check" in kinds(True)["kind"]["enum"]
    assert "schedule_check" not in kinds(True)["items"]["items"]["properties"]["kind"]["enum"]
    assert "check_time" not in kinds(True)
    assert not actions.may_do({"role": "staff"}, "schedule_check")
    assert checks.due_time("2027-07-10T15:25").hour == 14
    assert checks.due_time("2027-01-10T15:25").hour == 15
    for value in (None, "later", "2026-11-30T22:00", "2027-02-30T12:00",
                  "2027-10-31T01:30", "2027-03-28T01:30", "2027-06-01T15:30Z"):
        with pytest.raises(checks.InvalidCheck):
            checks.due_time(value)
    monkeypatch.setattr(checks, "background_jobs_on", lambda: False)
    assert "schedule_check" not in actions.allowed_kinds(True, True)
    with pytest.raises(actions.ActionError):
        checks.stage(T1, None, {"scope": "pending_inbox"})


def test_card_to_receipt_and_replay(world, active, monkeypatch):
    action = {"kind": "schedule_check", "scope": "reminder", "title": "Review tomorrow's diary",
              "check_time": "2099-02-01T11:11"}
    card = actions.stage(T1, world.store, action, full_qa=True, scheduling_on=True, user_id="u1")
    assert card["tap_only"] and "check_time" not in world.proposals[-1]["payload"]
    world.store.s["concierge_proposals"].append(dict(world.proposals[-1], id=card["proposal_id"],
        user_id="u1", status="pending", result={}, executed_at=None, created_at=datetime.now(timezone.utc).isoformat()))
    world.store.s[checks.TABLE] = []
    from tests.test_concierge_draft_edit_delete import _Query
    insert = _Query.insert
    def defaults(self, payload):
        if self.name == checks.TABLE:
            payload = dict(payload, status="scheduled", revision=1)
        return insert(self, payload)
    monkeypatch.setattr(_Query, "insert", defaults)
    assert _post(world, card, confirm_via="words").json()["state"] == "pending"
    invalid = _post(world, card, confirm_via="tap", check_time="2027-03-28T01:30").json()
    assert invalid["state"] == "pending" and "clocks" in invalid["summary"]
    assert not world.store.s[checks.TABLE]
    response = _post(world, card, confirm_via="tap", check_time="2027-07-10T15:25").json()
    assert response["ok"] and "15:25 BST" in response["summary"]
    assert _post(world, card, confirm_via="tap", check_time="2027-08-10T16:00").json() == response
    row, = world.store.s[checks.TABLE]
    assert row["due_at"] == "2027-07-10T14:25:00+00:00"
    assert row["user_id"] == "u1" and row["tenant_id"] == T1
    for tenant, user, revision in (("other","u1",1), (T1,"u2",1), (T1,"u1",3)):
        with pytest.raises(checks.InvalidCheck):
            checks.change(tenant, user, row["id"], revision, "cancel", None)
    checks.change(T1, "u1", row["id"], 1, "move", "2027-07-11T15:25")
    assert row["due_at"].startswith("2027-07-11")
    checks.change(T1, "u1", row["id"], 1, "cancel", None)
    assert row["status"] == "cancelled"


def test_worker_rechecks_and_only_announces_winning_receipt(active, monkeypatch):
    key = str(uuid4())
    row = dict(tenant_id=T1, user_id="u1", id=str(uuid4()), revision=4, kind="booking_status",
               booking_id=key, due_at="2026-11-28T10:00:00+00:00")
    stored = dict(status="proposed", id=key, booking_date="2026-12-11", booking_ref="BK-1")
    def booking(ident, tid, **kw):
        assert ident == key and tid == T1
        return stored
    monkeypatch.setattr(db, "get_booking", booking)
    assert checks.stage(T1, None, {"scope":"booking_status", "booking_id":key})[1]["booking_id"] == key
    stored["status"] = "cancelled"
    write, publish = MagicMock(return_value=[row]), MagicMock()
    monkeypatch.setattr(checks, "update", write)
    monkeypatch.setattr(checks.events, "publish", publish)
    checks.finish(row)
    assert write.call_args.args[:4] == (T1, "u1", row["id"], 4)
    result = write.call_args.args[4]
    assert result["evidence"]["status"] == "cancelled" and "cancelled" in result["outcome"]
    assert result["status"] == "completed" and publish.call_count == 1
    write.return_value = []
    stored.clear()
    checks.finish(row)
    assert write.call_args.args[4]["status"] == "failed"
    assert publish.call_count == 1
    monkeypatch.setattr(db, "get_member", lambda *a: None)
    checks.finish(row)
    assert write.call_args.args[4] == {"status": "cancelled"}


def test_no_count_is_not_zero(active, monkeypatch):
    query = MagicMock()
    monkeypatch.setattr(db, "db", lambda: query)
    result = query.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute
    row = dict(tenant_id=T1, kind="pending_inbox")
    result.return_value = SimpleNamespace(count=None)
    with pytest.raises(checks.InvalidCheck):
        checks.inspect(row)
    result.return_value = SimpleNamespace(count=0)
    assert checks.inspect(row)[1]["pending"] == 0
    query.table.return_value.select.return_value.eq.assert_called_with("tenant_id", T1)


def test_only_suggest_unambiguous_owner_time(active):
    assert checks.suggested_time("Check the diary tomorrow at 3pm") == "2026-12-02T15:00"
    assert checks.suggested_time("Remind me 2027-05-10 at 15:40") == "2027-05-10T15:40"
    for text in ("Later", "Tomorrow at 4", "2027-03-28 at 01:30", "Today or tomorrow at 3pm",
                 "Tomorrow at 3pm or 4pm", "2027-10-31 at 01:15"):
        assert checks.suggested_time(text) == ""


def test_typed_request_is_only_a_proposal(world, active, monkeypatch):
    import json
    from app import concierge_routes
    monkeypatch.setattr(concierge_routes.fairuse, "consume", lambda *a: (True, 50))
    monkeypatch.setattr(db, "get_tenant", lambda *a, **k: {"name": "Example"})
    monkeypatch.setattr(db, "visible_modules", lambda *a, **k: {"crm", "scheduling", "concierge"})
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **k: {})
    monkeypatch.setattr(concierge_routes.usage, "record_anthropic", lambda *a, **k: None)

    async def answer(question, history, **kw):
        assert kw["checks"] and "schedule_check" in kw["question_note"]
        reply, links, action = concierge._parse_business(json.dumps({
            "reply": "I've scheduled your check.", "action": {"kind": "schedule_check", "scope": "pending_inbox",
                                                              "check_time": "2031-05-02T12:00"}}))
        return concierge.BusinessReply(reply=reply, links=links, action=action, usage={}, model="test")
    monkeypatch.setattr(concierge, "answer_business", answer)
    response = world.http.post("/concierge/business", json={"question": "Check my pending inbox tomorrow at 3pm",
                                                            "surface": "page"})
    data = json.loads(response.text.strip().splitlines()[-1])
    assert data["proposal"]["check_time"] == "2026-12-02T15:00"
    assert "Nothing is scheduled yet" in data["reply"]
    assert all("I've scheduled" not in message for message in world.saved)
    assert checks.TABLE not in world.store.s


def test_sweep_recovers_after_interruption_and_keeps_tenant_scope(active, monkeypatch):
    root = MagicMock()
    monkeypatch.setattr(db, "db", lambda: root)
    pending = root.table.return_value.select.return_value.eq.return_value.lte.return_value
    rows = [{"id": "check1"}, {"id": "check2"}]
    pending.order.return_value.order.return_value.limit.return_value.execute.return_value.data = rows
    finish = MagicMock(side_effect=[RuntimeError("test storage outage"), None, None])
    monkeypatch.setattr(checks, "finish", finish)
    assert checks.run() == {"examined": 2}
    assert finish.call_args.args[0]["id"] == "check2"
    rows.pop()
    assert checks.run() == {"examined": 1}
    assert finish.call_args.args[0]["id"] == "check1"
    root.table.return_value.select.return_value.eq.assert_called_with("status", "scheduled")
    root.table.return_value.select.return_value.eq.return_value.lte.assert_called_with(
        "due_at", checks.now().isoformat())


def test_claims_do_not_create_alarms():
    assert checks.unsaved_promise("I'll check at 3pm.")
    assert checks.unsaved_promise("I’ve scheduled your reminder.")
    assert not checks.unsaved_promise("I checked the diary.")
