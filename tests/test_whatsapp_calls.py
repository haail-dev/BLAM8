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


def test_private_demo_requires_isolation_and_shared_claims(sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_PRIVATE_DEMO_SINCE", "1")
    with pytest.raises(RuntimeError, match="live audio"):
        wa.create_app()
    monkeypatch.setenv("WHATSAPP_LIVE_API_KEY", "synthetic-live-key")
    with pytest.raises(RuntimeError, match="isolated"):
        wa.create_app(receipt_factory=lambda *_: pytest.fail("CRM must stay disconnected"))
    with pytest.raises(RuntimeError, match="duplicate protection"):
        wa.create_app()
    monkeypatch.setenv("WHATSAPP_PRIVATE_DEMO_SINCE", "0")
    with TestClient(wa.create_app()) as client:
        assert post(client, payload()).status_code == 200
    assert not sent


def test_private_demo_multiple_days_replay_and_pause(sent, monkeypatch):
    import sys
    from types import SimpleNamespace
    from app import whatsapp_concierge as chat, whatsapp_live
    from test_whatsapp_pilot import event

    claims, state, connected, asked = set(), {}, [], []

    class Store:
        @staticmethod
        def from_url(url, **kwargs):
            return Store()

        def eval(self, script, count, key, digest, mode):
            assert mode == "demo"
            if (key, digest) in claims:
                return 0
            claims.add((key, digest))
            return 1

        def mget(self, *keys):
            return [state.get(key) for key in keys]

        def set(self, key, value, nx=False):
            if not nx or key not in state:
                state[key] = value.encode()

    async def connect(self, cid, sdp):
        assert self.receipts is None and self.reserve("live") and self.reserve("ask")
        assert not self.reserve("probe:1")
        connected.append(cid)

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(Redis=Store))
    monkeypatch.setitem(sys.modules, "redis.exceptions", SimpleNamespace(RedisError=ConnectionError))
    monkeypatch.setenv("WHATSAPP_CLAIMS_URL", "redis://store.invalid")
    monkeypatch.setenv("WHATSAPP_LIVE_API_KEY", "synthetic-live-key")
    monkeypatch.setenv("WHATSAPP_LIVE_PROBE", "true")
    monkeypatch.setenv("WHATSAPP_PRIVATE_DEMO_SINCE", str(int(time.time()) - 172800))
    monkeypatch.setattr(whatsapp_live, "startup_probe", lambda *_: pytest.fail("Paid probe"))
    monkeypatch.setattr(calls.IncomingCalls, "_run", connect)
    monkeypatch.setattr(chat, "_begin_reply", lambda *_: True)
    monkeypatch.setattr(chat.PilotChat, "_ask", lambda _, q: asked.append(q) or "Test answer")

    def message(index, body):
        return event(id=f"wamid.{index}", text={"body": body})

    with TestClient(wa.hosted_app()) as client:
        assert post(client, payload(), "wrong").status_code == 403
        post(client, payload(**{"from": "447700900124"}))
        post(client, payload(timestamp=str(int(time.time()) - 45)))
        post(client, payload(phone="404"))
        post(client, event(**{"from": "447700900124"}, text={"body": "Other sender"}))
        assert not claims
        for i in range(22):
            assert post(client, message(i, "Question")).status_code == 200
        post(client, payload())
        post(client, message(22, "stop"))
    with TestClient(wa.hosted_app()) as client:
        post(client, payload())
        post(client, payload(id="wacid.second"))
        post(client, message(23, "reset"))
        post(client, message(24, "Paused"))
        post(client, message(25, "start"))
        post(client, message(0, "Replay"))
        post(client, message(26, "New question"))
    assert connected == ["wacid.in", "wacid.second"]
    assert asked == ["Question"] * 22 + ["New question"]
    assert len(sent) == 25
