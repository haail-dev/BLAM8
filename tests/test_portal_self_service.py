"""Direct portal paths exercise the real booking executor without a mailbox or model."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
import re

import pytest
from fastapi.testclient import TestClient

from app import (calendar_sync, crm, crm_intel, db, mailbox, portal, portal_data,
                 portal_self_service as direct, scheduling)
from app.main import app
from tests.test_inbound_depth import _unit_cfg


@pytest.fixture
def guest(monkeypatch):
    patch = monkeypatch.setattr
    schedule = _unit_cfg()
    schedule["intake_fields"] = [{"label": k, "required": True} for k in ["Customer name", "Party size"]]
    cfg = {"portal_enabled": True, "portal_booking_confirmation": False}
    rows, emails, contacts = [], [], []
    patch(portal.settings, "portal_guest_booking_tenant_id", "a")
    for key in ("_VERIFY_EMAIL_BUCKETS", "_VERIFY_IP_BUCKETS", "_BOOK_BUCKETS", "_SESSIONS"):
        patch(portal, key, {})
    patch(direct, "_pending", {})
    patch(db, "get_tenant_by_portal_slug", lambda slug: {"id": slug, "portal_slug": slug, "name": "Studio"})
    patch(db, "get_tenant_config", lambda tid: cfg)
    patch(db, "visible_modules", lambda tid: {"scheduling"})
    patch(db, "get_scheduling_config", lambda *a, **k: schedule)
    patch(db, "list_active_bookings", lambda *a, **k: list(rows))
    patch(db, "bookings_for_contact", lambda tid, email: [b for b in rows if b.get("contact") == email])
    for fn in ("list_requirement_groups", "offered_bookings_for_contact", "release_offered_for_contact",
               "crm_list_field_definitions", "job_party_memberships"):
        patch(db, fn, lambda *a, **k: [])
    patch(calendar_sync, "push_bookings", AsyncMock())
    patch(crm, "note_contact_activity", lambda *a, **k: None)
    patch(crm_intel, "resolve_from_action", AsyncMock(side_effect=AssertionError("model path")))
    patch(portal_data.events, "publish", lambda *a, **k: None)

    async def send(tid, email, subject, body):
        emails.append((tid, email, body))

    def contact(tid, email, name):
        contacts.append({"id": "c", "email": email, "name": name})
        return contacts[-1]

    def add(tid, day, start, length, summary, **kwargs):
        rows.append(dict(id="b", booking_ref="BK-1", booking_date=day, start_block=start,
                         length_blocks=length, summary=summary, **kwargs))
        return rows[-1]

    def confirm(bid, status, tid):
        assert bid == "b" and tid == "a"
        rows[-1]["status"] = status

    patch(db, "set_booking_status", confirm)
    patch(db, "get_booking", lambda bid, tid: rows[-1])
    patch(db, "insert_stay_booking", add)
    patch(db, "crm_get_or_create_contact", contact)
    patch(mailbox, "send_mail", send)
    day = (datetime.now(scheduling.DIARY_TZ).date() + timedelta(days=2)).isoformat()
    client = TestClient(app)
    choice = dict(party_size=3, day=day, window="10:00", name="Guest", email="guest@example.invalid")

    def post(route, **kwargs):
        return client.post("/api/portal/a/" + route, json=kwargs)

    def request():
        response = post("code", **choice)
        assert response.status_code == 200 and set(response.json()) == {"challenge"}
        return dict(response.json(), code=re.search(r"\b[0-9]{6}\b", emails[-1][2])[0])

    return SimpleNamespace(schedule=schedule, cfg=cfg, rows=rows, emails=emails, contacts=contacts,
                           day=day, client=client, choice=choice, post=post, request=request)


def test_direct_search_code_and_confirmation(guest):
    g = guest
    page = g.client.get("/c/a")
    assert 'id="ps-check"' in page.text and 'id="ps-check"' not in g.client.get("/c/b").text
    assert page.headers["Cache-Control"] == "no-store"
    result = g.post("times", day=g.day, party_size=3).json()
    assert set(result) == {"times"} and "10:00" in result["times"]
    assert not g.rows and not g.emails and not g.contacts
    proof = g.request()
    assert not g.rows and not g.contacts
    assert g.post("confirm", **proof, party_size=1).status_code == 422
    assert g.client.post("/api/portal/b/confirm", json=proof).status_code == 404
    wrong = dict(proof, code="000000" if proof["code"] != "000000" else "111111")
    assert g.post("confirm", **wrong).json() == {"error": "code"}
    assert not g.contacts and not g.rows
    result = g.post("confirm", **proof)
    assert result.json() == {"booked": True, "window": "10:00", "date": g.day, "ref": "BK-1"}
    assert g.rows[0]["resource_type"] == "West" and g.rows[0]["status"] == "confirmed"
    assert g.rows[0]["details"]["Party size"] == "3"
    assert g.post("confirm", **proof).json() == result.json()
    assert g.post("confirm", **wrong).json() == {"error": "code"}
    assert g.post("confirm", **proof, email="other@example.invalid").status_code == 422
    assert g.client.post("/api/portal/b/confirm", json=proof).status_code == 404
    direct._pending[proof["challenge"]].expires = 0
    assert g.post("confirm", **proof).json() == {"error": "code"}
    calendar_sync.push_bookings.assert_awaited_once()
    assert len(g.contacts) == len(g.emails) == len(g.rows) == 1
    crm_intel.resolve_from_action.assert_not_awaited()


def test_recheck_capacity_and_policy(guest):
    g = guest
    proof = g.request()
    g.rows.append(dict(id="busy", status="confirmed", booking_date=g.day, window="10:00",
                       resource_type="West", length_blocks=6, start_block=40))
    assert g.post("confirm", **proof).json() == {"error": "changed"}
    g.rows.clear()
    proof = g.request()
    g.schedule["booking_revision"] = 8
    assert g.post("confirm", **proof).json() == {"error": "changed"}
    assert not g.rows and not g.contacts


def test_limits_expiry_and_no_discovery_when_disabled(guest):
    g = guest
    assert g.post("times", day=g.day, party_size=5).status_code == 422
    assert g.post("times", day=g.day, party_size=True).status_code == 422
    assert g.post("code", **dict(g.choice, email="x\n@example.invalid")).status_code == 422
    proof = g.request()
    direct._pending[proof["challenge"]].expires = 0
    assert g.post("confirm", **proof).json() == {"error": "code"}
    proof = g.request()
    wrong = dict(proof, code="111111" if proof["code"] != "111111" else "222222")
    for _ in range(5):
        assert g.post("confirm", **wrong).json() == {"error": "code"}
    assert g.post("confirm", **proof).json() == {"error": "code"}
    g.cfg["portal_enabled"] = False
    assert g.post("times", day=g.day, party_size=2).status_code == 404
    assert not g.rows and not g.contacts


def test_private_reads_and_money_policy(guest, monkeypatch):
    g = guest
    contact = {"id": "c", "email": "guest@example.invalid", "name": "Sam", "custom_data": {"private": "secret"}}
    monkeypatch.setattr(db, "crm_contact_by_reference", lambda tid, code: contact if code == "REF-1234" else None)
    monkeypatch.setattr(db, "crm_get_contact", lambda cid, tid: contact)
    assert g.post("account", action="bookings").json() == {"error": "verify"}
    proof = g.post("account", action="identify", ref="REF-1234").json()
    assert set(proof) == {"name", "session"}
    token = proof["session"]
    assert g.client.post("/api/portal/b/account", json={"session": token, "action": "bookings"}).json() == {"error": "verify"}
    g.rows.append(dict(booking_date=g.day, status="confirmed", window="10:00", booking_ref="BK-1",
                       contact=contact["email"], summary="private", id="internal"))
    assert g.post("account", action="bookings", session=token).json() == {"items": [
        {"date": g.day, "window": "10:00", "booking_ref": "BK-1", "status": "confirmed"}]}
    monkeypatch.setattr(portal_data, "_list_my_invoices", lambda *a: {
        "invoices": [{"ref": "I1", "pay_online": False, "pay_url": "secret", "lines": ["secret"]}]})
    assert "secret" not in g.post("account", action="invoices", session=token).text
    g.cfg["portal_show_prices"] = False
    assert g.post("account", action="quotes", session=token).json() == {"error": "unavailable"}
    assert g.post("account", action="cancel_booking", session=token).status_code == 422


def test_no_confirmation_when_status_write_cannot_be_verified(guest, monkeypatch):
    proof = guest.request()
    monkeypatch.setattr(db, "get_booking", lambda *a: {"status": "proposed"})
    assert guest.post("confirm", **proof).json() == {"error": "uncertain"}
    assert guest.post("confirm", **proof).json() == {"error": "code"}
    assert len(guest.emails) == 1


def test_booking_limit_and_mail_failure(guest, monkeypatch):
    g = guest
    g.cfg["portal_max_active_bookings"] = 1
    g.rows.append(dict(booking_date=g.day, status="confirmed", window="17:00",
                       contact=g.choice["email"], id="existing", resource_type="West",
                       length_blocks=1, start_block=68))
    assert g.post("confirm", **g.request()).json() == {"error": "booking_limit"}
    assert len(g.rows) == 1
    monkeypatch.setattr(mailbox, "send_mail", AsyncMock(side_effect=RuntimeError()))
    assert g.post("code", **g.choice).json() == {"error": "delivery"}
    assert not direct._pending


@pytest.fixture
def reservation(guest, monkeypatch):
    from app import courses, wallet
    from unittest.mock import Mock
    g = guest
    patch = monkeypatch.setattr
    patch(portal, "_MOVE_BUCKETS", {})
    patch(db, "invoiced_booking_ids", lambda *a: set())
    patch(db, "deposits_for_bookings", lambda *a: {})
    patch(db, "bookings_by_ids", lambda tid, ids: [dict(b) for b in g.rows if b["id"] in ids])
    patch(db, "bookings_for_contact", lambda tid, email: [
        dict(b) for b in g.rows if b.get("contact") == email and b.get("status") == "confirmed"])
    patch(db, "list_active_bookings", lambda *a, **kw: [b for b in g.rows if b["status"] == "confirmed"])
    patch(db, "log_agent_event", Mock())
    patch(db, "insert_email_log", Mock(return_value=("log", True)))
    patch(calendar_sync, "remove_pushed_event", AsyncMock())
    patch(courses, "on_place_freed", AsyncMock())
    patch(wallet, "apply_attendance", Mock(return_value={}))
    patch(portal_data.push, "notify", Mock())
    patch(portal_data.events, "publish", Mock())
    patch(crm, "note_contact_activity", Mock())
    assert g.post("confirm", **g.request()).json()["booked"]
    g.row = g.rows[0]
    g.row.update(tenant_id="a", updated_at="2026-01-01T12:00:00+00:00")
    patch(db, "crm_get_contact", lambda cid, tid: g.contacts[0])
    g.token = portal._mint_session("a", "c")
    g.items = lambda: g.post("account", action="bookings", session=g.token).json()["items"]

    def choice():
        return dict(session=g.token, booking_ref="BK-1", version=g.items()[0]["manage"]["version"])

    g.identity = choice

    class Writer:
        def table(self, name):
            assert name == "bookings"
            return self

        def update(self, data):
            self.changes, self.filters = data, {}
            return self

        def eq(self, key, value):
            import json
            self.filters[key] = json.loads(value) if key == "details" else value
            return self

        def is_(self, key, value):
            assert value == "null"
            return self.eq(key, None)

        def execute(self):
            assert self.filters["tenant_id"] == "a" and self.filters["contact"] == g.choice["email"]
            assert self.filters["status"] == "confirmed" and self.filters["id"] == g.row["id"]
            if any(g.row.get(k) != v for k, v in self.filters.items()):
                return SimpleNamespace(data=[])
            g.row.update(self.changes)
            return SimpleNamespace(data=[dict(g.row)])

    writer = Writer()
    original = db.change_portal_reservation
    patch(db, "change_portal_reservation", lambda *a, **kw: original(*a, **kw, client=writer))
    return g


def test_move_and_cancel_same_reservation(reservation):
    from app import courses, wallet
    g = reservation
    args = g.identity()
    result = g.post("alternatives", **args, day=g.day).json()
    assert set(result) == {"times"} and "10:15" in result["times"] and "10:00" not in result["times"]
    assert g.post("change", **args, action="move", confirm=True, day=g.day, window="10:15").json() == {
        "moved": True, "date": g.day, "window": "10:15"}
    assert g.row["start_block"] == 41 and g.row["length_blocks"] == 6 and g.row["resource_type"] == "West"
    assert g.row["details"]["Party size"] == "3" and g.row["booking_ref"] == "BK-1"
    assert g.post("change", **args, action="cancel", confirm=True).json() == {"error": "stale"}
    fresh = g.identity()
    assert g.post("change", **fresh, action="cancel", confirm=True).json() == {"cancelled": True}
    assert not g.items() and g.row["status"] == "cancelled"
    assert g.post("change", **fresh, action="cancel", confirm=True).json() == {"error": "stale"}
    assert "10:15" in g.post("times", day=g.day, party_size=3).json()["times"]
    wallet.apply_attendance.assert_called_once()
    courses.on_place_freed.assert_awaited_once()
    assert calendar_sync.remove_pushed_event.await_count == 2
    assert len(g.emails) == 1
    crm_intel.resolve_from_action.assert_not_awaited()


def test_change_rejects_wrong_owner_stale_or_unconfirmed(reservation, monkeypatch):
    g = reservation
    identity = g.identity()
    payload = dict(identity, action="cancel", confirm=True)
    assert g.post("change", **dict(payload, confirm=False)).status_code == 422
    assert g.post("change", **payload, party_size=2).status_code == 422
    assert g.post("change", **dict(payload, session="expired")).json() == {"error": "stale"}
    assert g.client.post("/api/portal/b/change", json=payload).status_code == 404
    g.row["contact"] = "other@example.invalid"
    monkeypatch.setattr(db, "job_party_memberships", lambda *a: [{"on_site": True, "booking_id": "b"}])
    assert "manage" not in g.items()[0]
    assert g.post("change", **payload).json() == {"error": "stale"}
    g.row["contact"] = g.choice["email"]
    g.row["details"]["note"] = "updated"
    assert g.post("change", **payload).json() == {"error": "stale"}
    assert g.row["status"] == "confirmed"


def test_change_respects_policy_and_capacity(reservation, monkeypatch):
    from app.booking_errors import CapacityConflict
    g = reservation
    g.cfg["portal_reschedule_mode"] = "approve"
    assert g.items()[0]["manage"]["approval"]
    target = dict(day=g.day, window="12:00", action="move", confirm=True)
    assert g.post("change", **g.identity(), **target).json() == {"requested": True}
    db.insert_email_log.assert_called_once()
    assert g.row["window"] == "10:00"
    g.cfg["portal_reschedule_mode"] = "auto"
    args = g.identity()
    g.rows.append(dict(id="taken", status="confirmed", booking_date=g.day, window="12:00",
                       resource_type="West", length_blocks=6, start_block=48))
    assert g.post("change", **args, **target).json() == {"error": "unavailable_time"}
    g.rows.pop()

    def conflict(*a, **kw):
        raise CapacityConflict()

    monkeypatch.setattr(db, "change_portal_reservation", conflict)
    assert g.post("change", **args, **target).json() == {"error": "unavailable_time"}
    assert g.row["window"] == "10:00" and g.row["status"] == "confirmed"
    g.row["deposit_amount"] = 15
    assert "manage" not in g.items()[0]
    g.row["deposit_amount"] = None
    g.schedule["credits"] = {"late_hours": 100}
    assert "manage" not in g.items()[0]
    assert g.post("change", **args, action="cancel", confirm=True).json() == {"error": "stale"}


def test_launch_reservations_do_not_require_the_hire_ledger(reservation, monkeypatch):
    from unittest.mock import Mock

    g = reservation
    lookup = Mock(side_effect=RuntimeError("hire ledger unavailable"))
    monkeypatch.setattr(db, "deposits_for_bookings", lookup)
    monkeypatch.setattr(direct.settings, "launch_schema", True)
    assert g.items()[0]["manage"]["can_cancel"]
    lookup.assert_not_called()
    for field in ("deposit_amount", "quoted_amount", "unit_id", "hire_state"):
        with monkeypatch.context() as scoped:
            scoped.setitem(g.row, field, 1)
            assert "manage" not in g.items()[0]
    with monkeypatch.context() as scoped:
        scoped.setattr(db, "invoiced_booking_ids", lambda tid, ids: set(ids))
        assert "manage" not in g.items()[0]
    monkeypatch.setattr(direct.settings, "launch_schema", False)
    assert "manage" not in g.items()[0]
    lookup.assert_called_once()
    lookup.side_effect = None
    lookup.return_value = {g.row["id"]: {"status": "pending"}}
    assert "manage" not in g.items()[0]


def test_reschedule_reallocates_one_fitting_unit(reservation):
    g = reservation
    g.row.update(resource_type="East")
    g.row["details"].update({"Service": "B", "Resource type": "East", "Party size": "2"})
    g.rows.append(dict(id="other", status="confirmed", booking_date=g.day, window="12:00",
                       resource_type="East", length_blocks=6, start_block=48))
    assert g.post("change", **g.identity(), action="move", confirm=True,
                  day=g.day, window="12:00").json()["moved"]
    assert g.row["resource_type"] == "West" and g.row["details"]["Service"] == "A"
    assert g.row["details"]["Party size"] == "2" and g.row["quantity"] is None


def test_review_request_does_not_duplicate_notifications(reservation):
    g = reservation
    g.cfg["portal_reschedule_mode"] = "approve"
    change = dict(g.identity(), action="move", confirm=True, day=g.day, window="12:00")
    db.insert_email_log.side_effect = [("log", True), ("log", False)]
    portal_data.push.notify.reset_mock()
    for _ in range(2):
        assert g.post("change", **change).json() == {"requested": True}
    keys = [c.kwargs["source_message_id"] for c in db.insert_email_log.call_args_list]
    assert len(set(keys)) == 1
    portal_data.push.notify.assert_called_once()
    assert g.row["window"] == "10:00"


@pytest.mark.parametrize("change", [
    {"status": "cancelled"}, {"window": "12:00"}, {"contact": "other@example.invalid"},
    {"booking_ref": "BK-2"}, {"booking_date": "2020-01-01"}])
def test_retry_never_reconfirms_changed_booking(guest, change):
    proof = guest.request()
    assert guest.post("confirm", **proof).json()["booked"]
    guest.rows[0].update(change)
    assert guest.post("confirm", **proof).json() == {"error": "uncertain"}
    assert len(guest.contacts) == len(guest.rows) == 1
    calendar_sync.push_bookings.assert_awaited_once()


def test_retry_only_reads_original_result_after_completion(guest, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    entered, release = Event(), Event()
    original = db.crm_get_or_create_contact

    def pause(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(db, "crm_get_or_create_contact", pause)
    guest.cfg["portal_booking_confirmation"] = True
    proof = guest.request()
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(guest.post, "confirm", **proof)
        try:
            assert entered.wait(10)
            assert guest.post("confirm", **proof).json() == {"error": "processing"}
        finally:
            release.set()
        receipt = first.result().json()
    assert receipt["booked"]
    assert guest.post("confirm", **proof).json() == receipt
    assert len(guest.contacts) == len(guest.rows) == 1
    assert len(guest.emails) == 2  # one code and one confirmation
    calendar_sync.push_bookings.assert_awaited_once()
