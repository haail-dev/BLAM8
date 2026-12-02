"""Evidence availability and boundaries, not a claim about live model choices."""
import asyncio

import pytest

from concierge_evidence_fixture import EvidenceWorld, TENANT, CLIENT
from app import concierge_data
from app import concierge


@pytest.mark.parametrize("studio", [False, True])
def test_shared_subject_is_not_an_ambiguous_person(monkeypatch, studio):
    world = EvidenceWorld(monkeypatch, studio=studio)
    async def check():
        contacts = await world.execute("search_contacts", {"query": world.subject})
        assert len(contacts["contacts"]) == 2
        work = await world.execute("list_deals", {})
        assert {d["deal_id"] for d in work["deals"]} == {"work-1", "work-2", "work-4", "work-5"}
        assert next(d for d in work["deals"] if d["deal_id"] == "work-1")["stage"] == "Awaiting customer agreement"
        emails = await world.execute("search_conversations", {"query": world.subject})
        assert {r["contact_email"] for r in emails["conversations"]} >= {"alex@example.test", "robin@example.test", "drew@example.test"}
        source = await world.execute("get_conversation", {"contact": "drew@example.test"})
        assert "provided Robin agrees access" in source["messages"][0]["customer_wrote"]
    asyncio.run(check())


@pytest.mark.parametrize("voice,structured", [(False, False), (False, True), (True, False)])
def test_unchecked_absence_gets_one_bounded_review(monkeypatch, voice, structured):
    """Tests retry mechanics only; real model decisions are evaluated externally."""
    from types import SimpleNamespace as NS
    calls = []
    usage = NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    async def model(**kwargs):
        calls.append(kwargs)
        reply = "I can't check that person's availability from here."
        block = (NS(type="tool_use", id="answer-1", name="answer", input={"reply": reply})
                 if structured else NS(type="text", text=reply))
        return NS(content=[block], stop_reason="tool_use" if structured else "end_turn", usage=usage, model="test")
    monkeypatch.setattr(concierge.llm, "create", model)
    monkeypatch.setattr(concierge, "client", lambda: None)
    async def no_action(*args):
        raise AssertionError("No action execution path is allowed")
    result = asyncio.run(concierge.answer_business("Is the supplier free?", tools=[], tool_executor=no_action,
                                                   voice_mode=voice))
    assert len(calls) == 2  # no unbounded retry or forced tool on an unsupported source
    assert result.action is None
    assert concierge._EVIDENCE_NUDGE in str(calls[1]["messages"])


def test_evidence_review_does_not_retry_checked_failures_or_proposals():
    for reply in ("I can't verify that.", "There is no information here."):
        assert concierge._unchecked_absence(reply, None, False)
        assert not concierge._unchecked_absence(reply, None, True)
        assert not concierge._unchecked_absence(reply, {"kind": "draft_reply"}, False)
    for reply in ("Which of these two people do you mean?", "The office closes at 4pm.",
                  "I cannot send without your approval.", "Hello."):
        assert not concierge._unchecked_absence(reply, None, False)


def test_absence_review_reads_once_and_accepts_scoped_empty_result(monkeypatch):
    from types import SimpleNamespace as NS
    usage = NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    blocks = [NS(type="text", text="I can't check the supplier's availability."),
              NS(type="tool_use", id="read-1", name="search_conversations", input={"contact": "supplier"}),
              NS(type="tool_use", id="answer-1", name="answer", input={
                  "reply": "No matching correspondence was found; availability remains unknown."})]
    model_calls, reads = [], []
    async def model(**kwargs):
        model_calls.append(kwargs)
        block = blocks.pop(0)
        return NS(content=[block], stop_reason="tool_use" if block.type == "tool_use" else "end_turn",
                  usage=usage, model="test")
    async def read(name, args):
        reads.append((name, args))
        return {"conversations": [], "count": 0}
    monkeypatch.setattr(concierge.llm, "create", model)
    monkeypatch.setattr(concierge, "client", lambda: None)
    reply = asyncio.run(concierge.answer_business("Is the supplier available?", tools=[], tool_executor=read))
    assert len(model_calls) == 3 and len(reads) == 1
    assert reply.action is None and "remains unknown" in reply.reply


def test_empty_calendar_does_not_erase_correspondence(monkeypatch):
    world = EvidenceWorld(monkeypatch)
    async def check():
        assert (await world.execute("list_bookings", {}))["bookings"] == []
        emails = await world.execute("search_conversations", {"query": world.other})
        source = await world.execute("get_conversation", {"contact": emails["conversations"][0]["contact_email"]})
        assert "both agreed Friday 4 December 2026 at 2pm" in source["messages"][0]["customer_wrote"]
        assert source["messages"][0]["booking_details"] is None
    asyncio.run(check())


def test_empty_accepted_subject_can_fall_back_to_unsent_correspondence(monkeypatch):
    world = EvidenceWorld(monkeypatch)
    async def check():
        assert (await world.execute("search_contacts", {"query": world.new}))["contacts"] == []
        found = await world.execute("search_conversations", {"query": world.new})
        source = await world.execute("get_conversation", {"contact": found["conversations"][0]["contact_email"]})
        message = source["messages"][0]
        assert message["reply_status"] == "pending" and message["agent_reply"]
        assert "Please ask before arranging" in message["customer_wrote"]
        assert message["booking_details"] is None
    asyncio.run(check())


def test_work_inventory_is_bounded_and_permission_checked(monkeypatch):
    world = EvidenceWorld(monkeypatch)
    async def check():
        assert (await world.execute("list_deals", {"limit": 1}))["count"] == 1
        assert (await world.execute("list_deals", {"status": "won"}))["deals"][0]["deal_id"] == "work-3"
        locked = await concierge_data.execute(TENANT, CLIENT, "list_deals", {}, full_qa=False)
        assert locked["locked"] is True
        denied = await concierge_data.execute(TENANT, CLIENT, "list_deals", {}, full_qa=True,
                                              member={"role": "staff", "permissions": {}})
        assert "error" in denied
    asyncio.run(check())
