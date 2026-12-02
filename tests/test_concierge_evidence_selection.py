"""Evidence availability and boundaries, not a claim about live model choices."""
import asyncio

import pytest

from concierge_evidence_fixture import EvidenceWorld, TENANT, CLIENT
from app import concierge_data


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
