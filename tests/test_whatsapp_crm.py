"""The only input to capture is caller speech on an authorised incoming call."""
import asyncio
from dataclasses import replace
import json
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app import db, whatsapp as wa, whatsapp_live as live, whatsapp_receipts as receipts
from test_whatsapp_live import Socket, fragment
from test_whatsapp_pilot import TESTER, sent
from test_whatsapp_receipts import begin, desk


@pytest.fixture
def intake(desk, monkeypatch):
    desk.grant = replace(desk.grant, crm_opted_in_at=int(time.time()) - 2)
    rpc = SimpleNamespace(match={"state": "new"}, reads=[], writes=[], result="created")

    def run(method, data):
        if method == "whatsapp_caller":
            rpc.reads.append(data)
            result = rpc.match
        else:
            assert method == "whatsapp_enquiry"
            rpc.writes.append(data)
            result = rpc.result
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=result))

    monkeypatch.setattr(db.db(), "rpc", run, raising=False)
    return rpc


def heard(call, *parts):
    q = live.Questions(None, None, None)
    q.receipt = call
    for i, text in enumerate(parts):
        q.receive(fragment(text, 100 + i * 20))
    return q


def test_bridge_new_prospect_and_optional_name(desk, sent, intake, caplog):
    call = begin(desk)

    async def run():
        ws = Socket()

        async def mic(send):
            await asyncio.Event().wait()

        for event in ({"type": "session.started"},
                      {"type": "session.output_transcript.delta", "delta": "My name is Fake. How much is it?"},
                      fragment("Do you have any "), fragment("Do you have any "), fragment("availability?", 120),
                      {"type": "session.output_transcript.delta", "delta": "What first "},
                      {"type": "session.output_transcript.delta", "delta": "name should I put on the enquiry, if any?"},
                      fragment("Alex.", 3000), {"type": "session.closed"}):
            ws.emit(event)
        await live.bridge(ws, None, None, mic, None, receipt=call)
        config = json.dumps(ws.sent[0]["session"])
        assert "What first name" in config and TESTER not in config and "Alex" not in config

    asyncio.run(run())
    call.finish()
    call.finish()
    assert call.caller is None and not sent
    assert intake.reads == [{"p_tenant": desk.tid, "p_phone": "+" + TESTER}]
    row, = intake.writes
    assert row["p_name"] == "Alex" and row["p_topics"] == ["availability"]
    assert row["p_expected"] is None and row["p_task"] is None and len(row["p_call"]) == 64
    assert "Do you" not in str(row) and "wacid" not in str(row)
    assert all(value not in caplog.text for value in ("Alex", TESTER, "availability"))


def test_returning_call_no_name_or_private_context_disclosed(desk, sent, intake):
    cid = str(uuid4())
    intake.match = {"state":"returning", "id":cid, "named":True}
    call = begin(desk)
    asyncio.run(call.recognise())
    config = json.dumps(live.session_config(call))
    assert "What first name" not in config and cid not in config and TESTER not in config
    heard(call, "How much do you charge and when do you open?")
    call.finish()
    row, = intake.writes
    assert row["p_expected"] == cid and row["p_topics"] == ["opening hours", "pricing"]
    assert not sent and not db.db().writes


@pytest.mark.parametrize("parts", [
    [], ["Hi, this is John."], ["Thank you very much. That'll do."], ["My name is Alex."],
    ["Do you have availability? Wrong number."], ["Can you help with pricing? Just a test."],
    ["How much do you charge? Don't ", "save my details."], ["How much is it? Delete my number."],
    ["How much do you charge? I'm calling on behalf of a friend."],
    ["How much do you charge? I don't want my number saved."],
    ["How much is it? I'd prefer you not to save that."],
    ["I'm calling to offer you a discount. What are your prices?"],
    ["How much? ", "x" * 1000],
])
def test_no_capture(desk, sent, intake, parts):
    call = begin(desk)
    asyncio.run(call.recognise())
    heard(call, *parts)
    call.finish()
    assert not sent and not intake.writes


def test_scoped_consent_revocation_and_failure(desk, sent, intake, monkeypatch, caplog):
    with pytest.raises(PermissionError):
        desk.begin(desk.grant.route, "447700900124", "id", int(time.time()))
    active = desk.grant
    for consent in (0, int(time.time()) + 30):
        desk.grant = replace(active, crm_opted_in_at=consent)
        call = begin(desk)
        asyncio.run(call.recognise())
        assert call.caller is None
    assert not intake.reads
    desk.grant = active
    for match in ({"state":"ambiguous"}, RuntimeError(TESTER), {}, {"state":"known","id":"bad","named":True}):
        intake.match = match
        call = begin(desk)
        asyncio.run(call.recognise())
        assert call.caller is None
    intake.match = {"state":"new"}
    call = begin(desk)
    asyncio.run(call.recognise())
    heard(call, "What are your prices?")
    monkeypatch.setattr(db, "module_active", lambda tid, name: name != "crm")
    call.finish()
    monkeypatch.setattr(db, "module_active", lambda *args: True)
    call = begin(desk)
    asyncio.run(call.recognise())
    heard(call, "What are your prices?")
    desk.accept_reply(wa.InboundText(route=active.route, sender=TESTER, message_id="stop",
                                   body="STOP", timestamp=int(time.time())))
    call.finish()
    assert not intake.writes and not sent and TESTER not in caplog.text


def test_no_receipt_consent_no_scheduling_needed(desk, sent, intake, monkeypatch):
    desk.grant = replace(desk.grant, opted_in_at=0)
    monkeypatch.setattr(db, "module_active", lambda tid, name: name != "scheduling")
    call = begin(desk)
    asyncio.run(call.recognise())
    assert "Delegate each explicit booking" not in live.session_config(call)["instructions"]
    assert call.request("Book an appointment tomorrow at 3pm") == receipts.REFUSED
    heard(call, "How does BLAM8 work?")
    call.finish()
    assert intake.writes[0]["p_topics"] == ["product information"]
    assert not sent and not db.db().writes


def test_name_stays_out_of_public_question(desk, sent, intake):
    call = begin(desk)
    asyncio.run(call.recognise())
    asked = []

    async def run():
        async def ask(request):
            asked.append(json.loads(request.content))
            return httpx.Response(200, json={"reply":"Example"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(ask)) as client:
            q = heard(call, "Hi, my name is Rosie. ", "What are your prices?")
            q.reserve, q.client = lambda _: 1, client
            await q.answer("d1", 170)

    asyncio.run(run())
    call.finish()
    assert asked == [{"question":"What are your prices?", "history":[]}]
    assert intake.writes[0]["p_name"] == "Rosie"


def test_no_name_required_and_no_assistant_only_evidence(desk, sent, intake):
    call = begin(desk)
    asyncio.run(call.recognise())
    call.caller.output("My name is Sam. Can I have a quote?")
    heard(call, "Do you photograph weddings?")
    call.finish()
    row, = intake.writes
    assert row["p_name"] is None and row["p_topics"] == ["services"] and not sent


def test_booking_task_link_and_crm_error_cannot_block_recap(desk, intake, sent, caplog):
    intake.result = RuntimeError(TESTER)
    call = begin(desk)
    asyncio.run(call.recognise())
    assert call.request("Book an appointment tomorrow at 3pm") == receipts.REVIEW
    call.finish()
    task, = db.db().s["crm_tasks"]
    assert intake.writes[0]["p_task"] == task["id"] and intake.writes[0]["p_topics"] == ["booking"]
    assert len(sent) == 1 and TESTER not in caplog.text


def test_late_opt_out_across_turns_preserves_public_help(desk, sent, intake):
    call = begin(desk)
    asyncio.run(call.recognise())
    heard(call, "What are your prices? Please don't")
    call.caller.output("Alright.")
    call.caller.input(3000, 3050, "save my number.")
    call.caller.flush()
    assert call.caller.public_question("What are your opening hours?") == "What are your opening hours?"
    call.finish()
    assert not intake.writes and not sent


def test_default_worker_cannot_look_up_caller_or_ask_a_name(desk, sent):
    call = begin(desk)
    asyncio.run(call.recognise())
    assert call.caller is None
    assert "What first name" not in live.session_config(call)["instructions"]
    assert live.session_config()["input"][0]["content"][0]["text"] == live.GREETING


def test_optional_worker_requires_separate_crm_consent(monkeypatch, sent):
    from app import whatsapp_pilot
    monkeypatch.setenv("WHATSAPP_REVIEW_OPERATOR", str(uuid4()))
    monkeypatch.setenv("WHATSAPP_CALLER_CRM", "true")
    monkeypatch.delenv("WHATSAPP_CALLER_CRM_OPTED_IN_AT", raising=False)
    monkeypatch.setenv("WHATSAPP_CALL_RECEIPTS", "true")
    monkeypatch.setenv("WHATSAPP_RECEIPTS_OPTED_IN_AT", "1")
    monkeypatch.setenv("WHATSAPP_CALLS_SINCE", "1")
    monkeypatch.setenv("WHATSAPP_LIVE_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(whatsapp_pilot, "create_app",
                        lambda receipt_factory: receipt_factory(whatsapp_pilot.Pilot(), None))
    with pytest.raises(KeyError, match="WHATSAPP_CALLER_CRM_OPTED_IN_AT"):
        receipts.review_app()
