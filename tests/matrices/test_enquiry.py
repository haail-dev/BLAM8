"""The model's proposed headcount is not customer evidence."""
import pytest

from app import db, pipeline
from tests.test_inbound_depth import _unit_cfg

CONTACT = "guest@example.invalid"


@pytest.mark.parametrize("body,expected", [
    ("Friday 8 January, can you hold a time?", 0),
    ("Could you do Friday for 7:30?", 0),
    ("Do you have availability for 2 hours?", 0),
    ("Please change to Saturday 9 January at 18:15 for two.", 2),
    ("Group of three at 5pm.", 3),
    ("We are four people", 4),
    ("2 of us on 1 June", 2),
    ("4 guests or 3 guests", 0),
    ("for two adults and a child", 0),
    ("for 2 or 3", 0),
    ("Could I book?\n\nOn Wed, 10 Jun 2026, Alex wrote:\n> for four", 0),
])
def test_explicit_size(body, expected):
    assert pipeline._email_party_size({"body": body}, [], "new", CONTACT) == expected


def test_thread_evidence():
    earlier = dict(id="m", from_address=CONTACT, kind="inbound", thread_id="a", body_in="For two")
    def lookup(row, body="Is 6pm available?"):
        return pipeline._email_party_size({"body": body}, [row], "a", CONTACT)
    assert lookup(earlier) == 2
    assert lookup(earlier, "Actually for four.") == 4
    for change in (dict(kind="owner_message"), dict(thread_id="b"),
                   dict(from_address="other@example.invalid"), dict(id=None)):
        assert lookup(dict(earlier, **change)) == 0


@pytest.mark.parametrize("action", ["check_availability", "hold_booking", "offer_slots"])
@pytest.mark.parametrize("body", ["When could we come on Friday 8 January?", "For three guests."])
def test_model_cannot_assume_two(monkeypatch, action, body):
    cfg = dict(_unit_cfg(), intake_configured_at="2026-10-02T00:00:00Z")
    monkeypatch.setattr(db, "active_modules", lambda *a, **kw: {"scheduling"})
    monkeypatch.setattr(db, "list_requirement_groups", lambda *a, **kw: [])
    monkeypatch.setattr(db, "get_scheduling_config", lambda *a, **kw: cfg)
    monkeypatch.setattr(db, "crm_list_field_definitions", lambda *a, **kw: [])
    _, execute, state, _, flags = pipeline._scheduling_setup(
        "t1", CONTACT, "new", None, existing_bookings=[], email={"body": body}, history=[])
    assert flags["scheduling"]
    reply = execute(action, dict(party_size=2, details={"Party size": "2"},
                                 date="2027-01-08", window="18:00"))
    assert reply.get("missing") == ["Party size"] and not state["bookings"]
