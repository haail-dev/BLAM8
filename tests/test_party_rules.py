"""Owner policy across real booking, inbox and portal entry points, with isolated storage."""
import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from app import agent, booking_confirm, dashboard, db, diary_config, pipeline
from tests.test_diary_tour_render import client
from tests.test_inbound_depth import _exec, _row, _unit_cfg
from tests.test_portal_self_service import guest, reservation
from tests.test_push import EMAIL, Env


def strict():
    cfg = _unit_cfg()
    cfg["party_size"]["allow_larger"] = False
    return cfg


def test_bands_are_per_business_and_preserve_equivalent_options():
    cfg = strict()
    assert diary_config.party_bands(cfg) == [("1–2", "East"), ("3–4", "West")]
    assert [s["resource"] for s in diary_config.party_services(cfg, 2)] == ["East"]
    assert [s["resource"] for s in diary_config.party_services(_unit_cfg(), 2)] == ["East", "West"]
    cfg["party_size"]["unit_limits"]["West"] = 2
    assert len(diary_config.party_services(cfg, 2)) == 2
    assert not diary_config.party_services(cfg, 3)


def test_strict_check_offer_and_write(monkeypatch):
    monkeypatch.setattr(db, "crm_list_field_definitions", lambda *a, **k: [])
    day = "2026-06-17"
    cfg, rows = strict(), []
    call, _ = _exec(monkeypatch, cfg, [_row(day, 40, 6, resource_type="East")], rows,
                    service_types=cfg["service_types"])
    slots = call("check_availability", dict(date_from=day, date_to=day, party_size=2))["available"]
    assert {s["resource"] for s in slots} == {"East"}
    assert "10:00" not in {s["window"] for s in slots}
    call("hold_booking", dict(date=day, window="10:00", service="A", party_size=2))
    assert not rows
    call("offer_slots", dict(slots=[dict(date=day, window=w) for w in ("10:00", "12:00", "14:00")],
                             party_size=2))
    assert rows and all(r["resource_type"] == "East" and r["window"] != "10:00" for r in rows)


def test_previously_offered_larger_unit_requires_review(monkeypatch):
    monkeypatch.setattr(db, "crm_list_field_definitions", lambda *a, **k: [])
    day = "2026-06-17"
    cfg, rows = strict(), []
    prior = dict(id="p", booking_date=day, window="10:00", resource_type="West", status="offered",
                 details={"Service": "A", "Party size": "2"})
    call, _ = _exec(monkeypatch, cfg, [prior], rows, service_types=cfg["service_types"])
    monkeypatch.setattr(db, "offered_bookings_for_contact", lambda *a, **k: [prior])
    monkeypatch.setattr(db, "get_booking", lambda *a, **k: prior)
    assert call("hold_booking", dict(date=day, window="10:00", party_size=2))["error"] == "party_changed"
    assert not rows
    assert not asyncio.run(booking_confirm.confirm("t1", "p"))["ok"]


def test_manual_feedback_and_retry(client, monkeypatch):
    from tests.test_settings_fold import _env
    _env(monkeypatch, cfg={}, modules={"scheduling"})
    cfg, rows = strict(), []
    cfg["intake_configured_at"] = "2026-06-01T12:00:00+00:00"
    day = "2026-09-16"  # two days after the diary fixture clock
    busy = [_row(day, 40, 6, resource_type="East", id="taken", window="10:00", summary="Taken")]
    _exec(monkeypatch, cfg, busy, rows, service_types=cfg["service_types"])
    monkeypatch.setattr(db, "list_bookings", lambda *a, **k: busy)
    monkeypatch.setattr(dashboard.calendar_sync, "push_bookings", AsyncMock())
    monkeypatch.setattr(dashboard.crm, "note_booking_activity", Mock())
    html = client.get("/app/diary").text
    assert 'id="party-count" required' in html.split("data-party-form", 1)[1].split("</form>")[0]
    def add(size, start="10:00"):
        return client.post("/app/diary/add", data=dict(
            inline_party="1", booking_date=day, window=start, summary="Group",
            req_label=["Party size"], req_value=[size]), follow_redirects=False)
    for count in ("", "0", "1.5", "5"):
        assert add(count).status_code == 422
    conflict = add("2")
    assert conflict.status_code == 409 and not rows
    times = conflict.json()["times"]
    assert times and len(times) <= 3 and "10:00" not in times
    assert add("2", times[0]).json()["saved"]
    assert len(rows) == 1 and rows[0]["resource_type"] == "East"


def test_portal_preserves_cancellation_but_checks_new_time(reservation):
    g = reservation
    g.row["details"]["Party size"] = "2"
    g.schedule["party_size"]["allow_larger"] = False
    g.rows.append(dict(id="other", status="confirmed", booking_date=g.day, window="12:00",
                       resource_type="East", length_blocks=6, start_block=48))
    args = g.identity()
    assert "12:00" not in g.post("alternatives", **args, day=g.day).json()["times"]
    assert not g.post("change", **args, action="move", confirm=True,
                      day=g.day, window="12:00").json().get("moved")
    assert g.post("change", **args, action="cancel", confirm=True).json()["cancelled"]


@pytest.mark.parametrize("text", ["allergies", "allergic", "put two tables together",
                                 "joining tables", "combine the tables"])
def test_escalate_before_drafting(text):
    cfg = dict(escalation="allergy, join tables")
    assert agent.escalation_match({"body": text}, cfg)
    assert not agent.escalation_match({"body": "A table for two"}, cfg)
    assert not agent.escalation_match({"body": text}, {})


@pytest.mark.parametrize("body,draft,held", [
    ("Please put two rooms together", "Of course.", True),
    ("Is it possible?", "We can join two rooms.", True),
    ("Is it possible?", "Which day?", False),
])
def test_approval_instruction_independent_of_model_flag(monkeypatch, body, draft, held):
    env = Env(monkeypatch, auto_send=True)
    cfg = dict(do_list="Ask the manager before joining rooms.", auto_send=True)
    monkeypatch.setattr(db, "effective_config", lambda *a, **k: cfg)
    async def fake(*args, **kwargs):
        return agent.DraftResult(text=draft, usage={}, model="stub")
    monkeypatch.setattr(agent, "draft_reply", fake)
    asyncio.run(pipeline.draft_for_email("t1", dict(EMAIL, subject="Request", body=body),
                                         source_message_id="m1", auto_send_ok=True))
    assert len(env.sent) == (0 if held else 1)
