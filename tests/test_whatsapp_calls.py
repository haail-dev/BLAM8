"""Signed inbound calls only. No Meta credentials, audio dependencies or paid API."""
import asyncio
import time

from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest

from app import whatsapp_calls as calls, whatsapp_pilot as wa
from test_whatsapp_pilot import TESTER, post, sent


def payload(account="101", phone="202", **overrides):
    call = {"from": TESTER, "id": "wacid.in", "event": "connect",
            "timestamp": str(int(time.time())), "session": {"sdp_type": "offer", "sdp": "test"}}
    call.update(overrides)
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": phone}, "calls": [call]}
    return {"object": "whatsapp_business_account", "entry": [
        {"id": account, "changes": [{"field": "calls", "value": value}]}]}


@pytest.fixture
def line(sent):
    cfg = wa.Pilot()
    conn = cfg.connection()
    return calls.IncomingCalls(conn.route, TESTER, int(time.time()) - 15, lambda _: [conn], lambda _: 3, SecretStr("synthetic-live-key"))


@pytest.mark.parametrize("fields", [
    {"from": "447700900124"}, {"from": None}, {"account": "303"}, {"phone": "404"},
    {"group_id": "test"}, {"session": {"sdp_type": "answer", "sdp": "test"}},
    {"timestamp": "invalid"}, {"timestamp": "1"}, {"timestamp": "99999999999"},
    {"direction": "BUSINESS_INITIATED"}, {"id": "wamid.invalid"},
])
def test_drop_unapproved(line, fields):
    assert not list(calls.offers(payload(**fields), line.route, TESTER, line.start))


def test_signature_and_replay(line, sent):
    attempts = []

    async def run(cid, sdp):
        attempts.append((cid, sdp))

    line._run = run
    with TestClient(wa._build_app(wa.Pilot(), line.lookup, calls=line)) as client:
        assert post(client, payload(), "wrong").status_code == 403
        assert not attempts
        for _ in range(2):
            assert post(client, payload()).status_code == 200
    assert attempts == [("wacid.in", "test")]
    assert not sent


def test_cancel_and_isolate(line):
    async def test():
        started = asyncio.Event()

        async def run(cid, sdp):
            started.set()
            await asyncio.Event().wait()

        line._run = run
        claimed = []

        async def receive(**kwargs):
            await line.receive(payload(**kwargs), lambda _, cid: not claimed.append(cid))

        await receive()
        await asyncio.wait_for(started.wait(), 1)
        task = line.task
        await receive(id="wacid.other")
        await receive(event="terminate", id="wacid.other")
        assert not task.cancelling()
        await receive(event="terminate")
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled() and line.active is None
        assert claimed == ["wacid.in"]

    asyncio.run(test())


def test_no_allowance_expired_or_revoked(line):
    def forbidden(*args):
        pytest.fail("Should never reserve a call")

    line.reserve = lambda _: 0
    asyncio.run(line.receive(payload(), forbidden))
    line.reserve = forbidden
    line.start -= 86400
    asyncio.run(line.receive(payload(), forbidden))
    line.start += 86400
    line.lookup = lambda _: []
    asyncio.run(line.receive(payload(), forbidden))
    assert line.task is None


def test_store_unavailable(line):
    def failed(command):
        raise RuntimeError("unavailable")

    line.reserve = failed
    with TestClient(wa._build_app(wa.Pilot(), line.lookup, calls=line)) as client:
        assert post(client, payload()).status_code == 503
    assert not line.task


def test_no_dialling(line):
    line.active = "wacid.in"
    with pytest.raises(ValueError):
        asyncio.run(line.signal(line.active, "connect"))


def test_public_audio_candidates_only():
    media = "m=audio 9 UDP/TLS/RTP/SAVPF 111\n"
    private = "a=candidate:1 1 udp 1 127.0.0.1 1234 typ host\n"
    public = "a=candidate:2 1 udp 1 8.8.8.8 3478 typ host\n"
    assert calls.audio_offer(media + private + public) == (media + public).replace("\n", "\r\n")
    for sdp in [media + private, media + public + media, media + public.replace("udp", "tcp")]:
        with pytest.raises(ValueError):
            calls.audio_offer(sdp)
