"""Offline call-to-card-to-recap checks. Real stagers, receipt reader and webhook."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Lock
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest

from app import db, whatsapp as wa, whatsapp_live as live, whatsapp_pilot as pilot
from app import whatsapp_receipts as receipts
from tests.test_concierge_draft_edit_delete import _Query, _Store
from test_whatsapp_live import fragment
from test_whatsapp_pilot import TESTER, event, post, sent

OPERATOR = str(uuid4())
BOOKING = str(uuid4())


class Cache(dict):
    def __init__(self):
        super().__init__()
        self.lock = Lock()

    def set(self, key, value, *, nx=False, ex=None):
        assert ex == 86400 or key.endswith(":stop")
        with self.lock:
            if nx and key in self:
                return False
            self[key] = value
            return True


@pytest.fixture
def desk(sent, monkeypatch):
    cfg = pilot.Pilot()
    conn = cfg.connection()
    tid = str(conn.route.tenant_id)
    store = _Store()
    store.s.update(concierge_proposals=[], crm_tasks=[], bookings=[
        dict(id=BOOKING, tenant_id=tid, contact="+" + TESTER, booking_date="2099-06-02",
             window="day", start_block=56, booking_ref="BK-1234", status="proposed",
             summary="Private details that must stay internal")])
    monkeypatch.setattr(db, "db", lambda: store)
    monkeypatch.setattr(db, "get_member", lambda *a: {"role": "owner", "active": True, "user_id": OPERATOR})
    monkeypatch.setattr(db, "get_tenant", lambda *a, **kw: {"id": tid})
    monkeypatch.setattr(receipts.concierge_checks.trial, "is_active", lambda t: True)
    monkeypatch.setattr(db, "module_active", lambda *a, **kw: True)
    monkeypatch.setattr(_Query, "gte", lambda self, col, value: self, raising=False)
    insert = _Query.insert

    def defaults(self, payload):
        payload = dict(payload, created_at=datetime.now(timezone.utc).isoformat())
        if self.name == "crm_tasks":
            payload.setdefault("status", "open")
        return insert(self, payload)

    def upsert(self, row, on_conflict, ignore_duplicates):
        assert self.name == "crm_tasks" and on_conflict == "id" and ignore_duplicates
        return self if any(r["id"] == row["id"] for r in self.store.s[self.name]) else self.insert(row)

    monkeypatch.setattr(_Query, "insert", defaults)
    monkeypatch.setattr(_Query, "upsert", upsert, raising=False)
    grant = receipts.Grant(conn.route, TESTER, OPERATOR, int(time.time()) - 60)
    return receipts.Receipts(grant, lambda phone: [conn], Cache())


def begin(desk, cid="wacid.one"):
    return desk.begin(desk.grant.route, TESTER, cid, int(time.time()))


def complete(status="confirmed"):
    """Simulate the durable result of an operator resurfacing and approving a card."""
    row, = db.db().s["concierge_proposals"]
    row["status"] = "resurfaced"
    ident = str(uuid4())
    child = dict(row, id=ident, status="executed", reprepared_from=row["id"],
                 result={"summary": "INTERNAL NOTE", "execution": {"id": "run", "state": "completed",
                         "version": 2, "input": {}, "operation_id": ident}})
    db.db().s["concierge_proposals"].append(child)
    db.db().s["bookings"][0]["status"] = status
    return child


def test_no_setting_or_information_only(monkeypatch, desk, sent):
    monkeypatch.delenv("WHATSAPP_CALL_RECEIPTS", raising=False)
    with pytest.raises(RuntimeError, match="disabled"):
        receipts.review_app()
    session = begin(desk)
    assert session.request("How does BLAM8 work?") is None
    for text in ("Don't cancel my appointment", "Just confirm BK-234", "Book a visit tomorrow at 8",
                 "Cancel my booking and move it", "Book a visit tomorrow at 3:17pm"):
        assert session.request(text) != receipts.REVIEW
    session.finish()
    assert not db.db().writes and not sent


def test_multiple_requests_consolidated_and_no_public_question(desk, sent, caplog):
    call = begin(desk)
    q = live.Questions(None, None, None)
    q.receipt = call
    q.receive(fragment("Please confirm my booking."))
    assert asyncio.run(q.answer("one", 120)) == receipts.REVIEW
    assert call.request("Book an appointment tomorrow at 3pm") == receipts.REVIEW
    assert db.db().s["concierge_proposals"][0]["status"] == "superseded"
    assert db.db().s["bookings"][0]["status"] == "proposed"
    assert not sent
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda _: call.finish(), range(3)))
    assert len(sent) == 1
    request = sent[0][1]["json"]
    assert "context" not in request and request["to"] == TESTER
    body = request["text"]["body"]
    assert "Awaiting business approval" in body and "Completed" not in body
    assert "14:00" in body and "15:00" in body and "no reply is needed" in body
    assert all(x not in body + caplog.text for x in ("Private details", TESTER, BOOKING, OPERATOR))
    assert "14:00" not in repr(desk.store) and TESTER not in repr(desk.store)
    assert call.request("Cancel my appointment") == receipts.REFUSED
    assert begin(desk).request("Confirm my booking") == receipts.REFUSED


@pytest.mark.parametrize("verb,status,word", [("Confirm", "confirmed", "Confirmed"),
                                              ("Cancel", "cancelled", "Cancelled")])
def test_only_verified_completion(desk, sent, verb, status, word):
    call = begin(desk)
    assert call.request(verb + " my booking") == receipts.REVIEW
    complete(status)
    call.finish()
    body = sent[0][1]["json"]["text"]["body"]
    assert word in body and "Completed" in body and "INTERNAL" not in body
    assert "Awaiting" not in body


def test_move_before_and_after(desk, sent, monkeypatch):
    from app import scheduling
    booking = db.db().s["bookings"][0]
    booking.update(status="confirmed", start_block=None, window="am")
    monkeypatch.setattr(db, "get_scheduling_config", lambda *a, **kw: {"windows": "am_pm"})
    monkeypatch.setattr(scheduling, "hold_error", lambda *a, **kw: None)
    monkeypatch.setattr(scheduling, "check_availability",
                        lambda *a, **kw: [{"date": "2099-06-03", "window": "pm"}])
    call = begin(desk)
    assert call.request("Can you move my booking to 2099-06-03 in the afternoon?") == receipts.REVIEW
    complete()
    booking.update(booking_date="2099-06-03", window="pm")
    call.finish()
    body = sent[0][1]["json"]["text"]["body"]
    assert "Moved" in body and "02 Jun 2099 morning" in body and "03 Jun 2099 afternoon" in body


@pytest.mark.parametrize("problem", ["wrong_owner", "other_tenant", "other_caller", "old", "failed",
                                    "deleted", "revoked", "changed", "unknown", "ambiguous", "optout"])
def test_fail_closed(desk, sent, problem):
    call = begin(desk)
    assert call.request("Confirm my booking") == receipts.REVIEW
    row = complete()
    booking = db.db().s["bookings"][0]
    if problem == "wrong_owner":
        row["user_id"] = str(uuid4())
    elif problem == "other_tenant":
        row["tenant_id"] = str(uuid4())
    elif problem == "other_caller":
        booking["contact"] = "+447700900124"
    elif problem == "old":
        call.stamp -= 86401
    elif problem == "failed":
        row["status"] = "failed"
    elif problem == "deleted":
        db.db().s["bookings"].clear()
    elif problem == "revoked":
        desk.lookup = lambda _: []
    elif problem == "changed":
        booking["start_block"] = 70
    elif problem == "unknown":
        row["result"] = {"summary": "Confirmed"}
    elif problem == "ambiguous":
        db.db().s["concierge_proposals"].append(dict(row, id=str(uuid4())))
    else:
        desk.accept_reply(wa.InboundText(desk.grant.route, "wamid.no", TESTER, int(time.time()), "stop"))
    call.finish()
    assert not sent


def test_reject_unrelated_or_ambiguous_booking(desk, sent):
    wrong = dict(db.db().s["bookings"][0], id=str(uuid4()))
    db.db().s["bookings"].append(wrong)
    assert begin(desk).request("Cancel my booking") == receipts.REFUSED
    with pytest.raises(PermissionError):
        desk.begin(desk.grant.route, "447700900124", "wacid.wrong", 1)
    assert not db.db().writes and not sent


def test_timeout_cannot_repeat(desk, monkeypatch):
    attempts = []

    def timeout(*a, **kw):
        attempts.append(1)
        raise httpx.ReadTimeout("ambiguous response")

    monkeypatch.setattr(wa.httpx, "post", timeout)
    call = begin(desk)
    assert call.request("Confirm my appointment") == receipts.REVIEW
    call.finish()
    call.finish()
    assert attempts == [1]


@pytest.mark.parametrize("quoted", [True, False])
def test_correction_is_a_review_task_and_never_changes_the_diary(desk, sent, quoted):
    call = begin(desk)
    assert call.request("Please confirm my booking") == receipts.REVIEW
    complete()
    call.finish()
    payload = event(id="wamid.correction", text={"body": "Actually, I meant 3pm rather than 2pm"})
    if quoted:
        payload["entry"][0]["changes"][0]["value"]["messages"][0]["context"] = {"id": "wamid.out"}
    with TestClient(pilot._build_app(pilot.Pilot(), desk.lookup, receipts=desk)) as client:
        for _ in range(2):
            assert post(client, payload).status_code == 200
        assert post(client, event(text={"body": "Thanks!"})).status_code == 200
        assert post(client, event(context={"id": "wamid.other"})).status_code == 200
        assert post(client, event(text={"body": "Actually different"}, **{"from": "447700900124"})).status_code == 200
    task, = db.db().s["crm_tasks"]
    assert "3pm" in task["description"] and BOOKING in task["description"]
    assert task["tenant_id"] == desk.tid and len(sent) == 1
    assert db.db().s["bookings"][0]["start_block"] == 56


def test_unavailable_or_uncertain_work_is_not_claimed(desk, sent):
    call = begin(desk)
    assert call.request("Confirm my booking") == receipts.REVIEW
    assert call.request("Book an appointment tomorrow at 15:00") == receipts.REVIEW
    db.db().s["concierge_proposals"][0]["status"] = "cancelled"
    call.finish()
    body = sent[0][1]["json"]["text"]["body"]
    assert "14:00" not in body and "15:00" in body and "remaining request" in body


def test_consent_and_access_are_mandatory(desk, sent, monkeypatch):
    no_opt_in = receipts.Receipts(receipts.Grant(desk.grant.route, TESTER, OPERATOR, 0),
                                 desk.lookup, desk.store)
    assert begin(no_opt_in).request("Confirm my booking") == receipts.REFUSED
    monkeypatch.setattr(db, "module_active", lambda tid, name: name != "scheduling")
    assert begin(desk).request("Cancel my booking") == receipts.REFUSED
    assert not db.db().writes and not sent


def test_normal_pilot_never_installs_review_adapter(desk, sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_CALL_RECEIPTS", "true")
    with TestClient(pilot.create_app()) as client:
        assert post(client, event(text={"body": "Cancel my booking"})).status_code == 200
    assert not db.db().writes and not sent


def test_receipt_reply_preserves_grant_and_topic_boundaries(desk, sent):
    call = begin(desk)
    assert call.request("Confirm my booking") == receipts.REVIEW
    call.finish()
    msg = wa.InboundText(desk.grant.route, "wamid.other", TESTER, int(time.time()), "How much is BLAM8?")
    assert not desk.accept_reply(msg)
    assert not db.db().s["crm_tasks"]
    other = desk.grant.route.model_copy(update={"connection_id": uuid4()})
    assert not desk.accept_reply(wa.InboundText(other, "wamid.no", TESTER, int(time.time()),
                                              "Actually, I meant tomorrow", "wamid.out"))
    assert not db.db().s["crm_tasks"]


@pytest.mark.parametrize("disconnected", [True, False])
def test_call_cleanup_hands_off_recorded_work(desk, sent, monkeypatch, disconnected):
    import sys
    from types import SimpleNamespace
    from pydantic import SecretStr
    from app import whatsapp_calls as calls
    from test_whatsapp_calls import payload

    events = []
    line = calls.IncomingCalls(desk.grant.route, TESTER, int(time.time()) - 3, desk.lookup,
        lambda _: 1, SecretStr("synthetic-live-key"), receipts=desk)

    class Peer:
        connectionState = "connected"
        localDescription = SimpleNamespace(sdp="answer")

        def on(self, name):
            return lambda fn: setattr(self, "ready", fn)

        async def setRemoteDescription(self, offer):
            self.ready()

        def addTrack(self, speaker):
            pass

        async def createAnswer(self):
            return "answer"

        async def setLocalDescription(self, value):
            pass

        def getReceivers(self):
            return [SimpleNamespace(track=None)]

        async def close(self):
            events.append("closed")

    async def signal(cid, action, answer=None):
        events.append(action)

    async def converse(*args, receipt, **kwargs):
        assert receipt.request("Confirm my booking") == receipts.REVIEW
        if disconnected:
            await line.receive(payload(event="terminate"), None)
            await asyncio.sleep(0)

    async def run():
        await line.receive(payload(), lambda *a: True)
        await asyncio.gather(line.task, return_exceptions=True)

    monkeypatch.setitem(sys.modules, "aiortc", SimpleNamespace(RTCPeerConnection=lambda cfg: Peer(),
        RTCConfiguration=lambda **kw: None, RTCSessionDescription=lambda *a: None))
    monkeypatch.setitem(sys.modules, "app.whatsapp_call_audio", SimpleNamespace(
        Speaker=lambda: SimpleNamespace(playback=None, enqueue=None), microphone=None))
    monkeypatch.setattr(calls, "audio_offer", lambda value: value)
    monkeypatch.setattr(line, "signal", signal)
    monkeypatch.setattr(live, "converse", converse)
    asyncio.run(run())
    assert events == ["pre_accept", "accept", "closed"] + ([] if disconnected else ["terminate"])
    assert len(sent) == 1
