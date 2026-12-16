"""Exercise the public call boundary without media packages or a provider connection."""
import asyncio
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import whatsapp_live as live, whatsapp_pilot as pilot
from test_whatsapp_calls import payload
from test_whatsapp_pilot import post, sent


def test_missing_pilot_key_disables_calls(sent, monkeypatch):
    monkeypatch.setenv("WHATSAPP_CALLS_SINCE", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-never-use")
    monkeypatch.delenv("WHATSAPP_LIVE_API_KEY", raising=False)
    with TestClient(pilot.create_app()) as client:
        assert post(client, payload()).status_code == 200
    assert sent == []


def fragment(text, stamp=100):
    return {"type": "session.input_transcript.delta", "delta": text,
            "start_ms": stamp, "end_ms": stamp + 10}


def delegate(ident="d1", offset=150):
    return {"type": "session.delegation.created", "delegation": {"target": "client", "id": ident},
            "offset_ms": offset}


class Socket:
    def __init__(self):
        self.inbox = asyncio.Queue()
        self.sent = []
        self.audio = asyncio.Event()

    async def send(self, data):
        event = json.loads(data)
        self.sent.append(event)
        if event["type"] == "session.input_audio.append":
            self.audio.set()
        if event["type"] == "session.close":
            self.emit({"type": "session.closed"})

    async def recv(self):
        return await self.inbox.get()

    def emit(self, event):
        self.inbox.put_nowait(json.dumps(event))


def test_stream_during_lookup_and_cancel_on_hangup(caplog):
    async def run():
        ws = Socket()
        entered, cancelled = asyncio.Event(), asyncio.Event()
        sent_audio, reservations = [], []

        async def ask(request):
            assert str(request.url) == live.ASK and "authorization" not in request.headers
            assert json.loads(request.content) == {"question": "Private example?", "history": []}
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        async def mic(send):
            await entered.wait()
            await send(b"\x02\x00")
            await asyncio.Event().wait()

        for event in ({"type": "session.started"}, delegate(), delegate(), fragment("Private "),
                      fragment("Private "), fragment("example?", 112)):
            ws.emit(event)
        async with httpx.AsyncClient(transport=httpx.MockTransport(ask)) as client:
            task = asyncio.create_task(live.bridge(ws, lambda cmd: reservations.append(cmd) or 3,
                                                  sent_audio.append, mic, client))
            await asyncio.wait_for(ws.audio.wait(), 2)
            ws.emit({"type": "session.output_audio.delta", "delta": base64.b64encode(b"xx").decode()})
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert cancelled.is_set() and task.cancelled()
        assert sent_audio == [b"xx"] and reservations == ["ask"]
        assert [m["type"] for m in ws.sent] == ["session.start", "session.input_audio.append", "session.close"]
        config = ws.sent[0]["session"]
        assert config["store"] is False and config["delegation"] == {"type": "client"}
        assert config["audio"]["format"]["rate"] == 24000 and live.LIVE_SECONDS < 120

    asyncio.run(run())
    assert "Private" not in caplog.text


def test_backend_has_only_this_call_and_hard_cap():
    async def run():
        calls, reservations = [], []

        async def ask(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={"reply": "Public answer."})

        async with httpx.AsyncClient(transport=httpx.MockTransport(ask)) as client:
            q = live.Questions(lambda cmd: reservations.append(cmd) or 3, client, None)
            for i in range(4):
                q.receive(fragment("Test?", 100 + 100*i))
                response = await q.answer(str(i), 120 + 100*i)
                assert ("finished" in response) == (i == 3)
            assert [len(c["history"]) for c in calls] == [0, 2, 4]
            assert reservations == ["ask"] * 3
            assert all(set(c) == {"question", "history"} for c in calls)

    asyncio.run(run())


def test_rejected_session_never_streams():
    async def run():
        ws = Socket()
        ws.emit({"type": "error"})
        with pytest.raises(ValueError, match="startup"):
            await live.bridge(ws, None, None, None, None)
        assert [e["type"] for e in ws.sent] == ["session.start", "session.close"]

    asyncio.run(run())


def test_untrusted_delegation_and_noise():
    async def run():
        q = live.Questions(None, None, None)
        job = delegate()
        job["delegation"]["target"] = "responses"
        with pytest.raises(ValueError):
            q.receive(job)
        q.receive(fragment("[cough]"))
        assert "shorter" in await q.answer("d1", 130)
        q.receive(fragment("old replay"))
        assert not q.pending
        q.receive(fragment("stop", 200))
        assert "Pause and listen" in await q.answer("d2", 230)

    asyncio.run(run())


def test_probe_silence_and_single_release(monkeypatch):
    steps = []

    async def check(key, reserve, output, mic):
        assert reserve is None

        async def sink(data):
            assert data == bytes(960)
            output(b"\x00\x01" * 960)

        await mic(sink)

    monkeypatch.setattr(live, "converse", check)
    asyncio.run(live.startup_probe(None, lambda c: steps.append(c) or 1))
    assert steps == ["probe:1", "verified:1"]


def test_probe_failure_keeps_call_locked(monkeypatch, caplog):
    steps = []

    async def check(*args):
        live.rejection({"type": "error", "error": {"code": "invalid_request", "param": "session.model",
                        "message": "private content here"}})
        raise ValueError("hidden exception body")

    monkeypatch.setattr(live, "converse", check)
    asyncio.run(live.startup_probe(None, lambda c: steps.append(c) or 1))
    assert steps == ["probe:1"]
    assert "private content" not in caplog.text and "hidden exception" not in caplog.text
    assert "invalid_request" in caplog.text


def test_permission_errors_only_expose_scope_names(caplog):
    live.rejection({"type": "error", "error": {"code": "missing_scope",
                    "message": "Missing scopes: api.live.write. Hidden text and sk-test-key"}})
    assert "api.live.write" in caplog.text
    assert "Hidden" not in caplog.text and "sk-test" not in caplog.text
