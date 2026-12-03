"""Work lookup availability and unknown-tool transport, not model-choice proof."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace as NS

import pytest

from app import concierge, concierge_data as data, db
from concierge_evidence_fixture import EvidenceWorld, TENANT, CLIENT


CASES = [
    ("Please write back to Mara about where the Harbour catalogue has got to.",
     "Harbour catalogue production", "Awaiting revised vector logo", "Harbour flyers", "Saffron brochures"),
    ("Could you prepare an email updating Quinn on the Orchid translation?",
     "Orchid translation", "Awaiting source tables", "Orchid leaflet translation", "Juniper translation"),
]


def work_world(monkeypatch, case):
    world = EvidenceWorld(monkeypatch)
    _, title, blocker, completed, competing = case
    world.work = [world.deal("work-blocked", title, blocker, "open", 1),
                  world.deal("work-complete", completed, "Delivered", "won", 3),
                  world.deal("work-competing", competing, "Ready", "open", 0)]
    return world


@pytest.mark.parametrize("case", CASES)
def test_supported_work_lookup_exposes_blocker_with_job_identity(monkeypatch, case):
    prompt, title, blocker, completed, competing = case
    world = work_world(monkeypatch, case)
    assert blocker.lower() not in prompt.lower()  # evaluator fact is not in owner request
    advertised = {t["name"] for t in data.tools_for(True)}
    assert "list_deals" in advertised and "search_deals" not in advertised
    async def check():
        rows = (await world.execute("list_deals", {}))["deals"]
        target = next(row for row in rows if row["deal_id"] == "work-blocked")
        assert (target["title"], target["stage"], target["status"]) == (title, blocker, "open")
        assert target["contact_id"] == world.contacts[1]["id"]
        assert target["contact_email"] == world.contacts[1]["email"]
        assert next(row for row in rows if row["deal_id"] == "work-competing")["title"] == competing
        assert all(row["title"] != completed for row in rows)
        finished = (await world.execute("list_deals", {"status": "won"}))["deals"]
        assert len(finished) == 1 and finished[0]["title"] == completed
        assert (await world.execute("list_deals", {"limit": 1}))["count"] == 1
    asyncio.run(check())


def test_guessed_name_is_rejected_without_alias_or_database_read(monkeypatch):
    world = work_world(monkeypatch, CASES[0])
    def forbidden(*args, **kwargs): raise AssertionError("Unknown tool must not read work records")
    monkeypatch.setattr(db, "crm_list_deals", forbidden)
    monkeypatch.setattr(db, "crm_search_deals", forbidden)
    result = asyncio.run(world.execute("search_deals", {}))
    assert result == {"error": "unknown tool: search_deals"}


def test_unknown_lookup_error_is_returned_to_the_next_model_round(monkeypatch):
    """Replay transport only: scripted prose is NOT a successful factual answer."""
    world = work_world(monkeypatch, CASES[1])
    requests = []
    usage = NS(input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    async def model(**kwargs):
        requests.append(deepcopy({k: v for k, v in kwargs.items() if k != "client"}))
        block = (NS(type="tool_use", id="unknown-fixture", name="search_deals", input={}) if len(requests) == 1 else
                 NS(type="tool_use", id="answer-fixture", name="answer", input={"reply": "The lookup failed.", "links": [], "action": {"kind": "", "fields": "{}"}}))
        return NS(content=[block], usage=usage, model="offline-replay", stop_reason="tool_use")
    monkeypatch.setattr(concierge, "client", lambda: object())
    monkeypatch.setattr(concierge.llm, "create", model)
    async def check():
        result = await concierge.answer_business(CASES[1][0], [], tools=data.tools_for(True), tool_executor=world.execute, full_qa=True)
        assert result.action is None
    asyncio.run(check())
    assert len(requests) == 2 and [c["name"] for c in world.calls] == ["search_deals"]
    returned = requests[1]["messages"][-1]["content"]
    assert returned[0]["tool_use_id"] == "unknown-fixture" and "unknown tool: search_deals" in returned[0]["content"]
    assert any(t["name"] == "list_deals" for t in requests[1]["tools"])


def test_work_lookup_uses_server_tenant_and_existing_permission_gate(monkeypatch):
    world = work_world(monkeypatch, CASES[0])
    async def check():
        result = await world.execute("list_deals", {"tenant_id": "foreign-fixture"})
        assert result["count"] == 2  # fixture guard saw the server tenant/client
        locked = await data.execute(TENANT, CLIENT, "list_deals", {}, full_qa=False)
        assert locked["locked"] is True
        denied = await data.execute(TENANT, CLIENT, "list_deals", {}, full_qa=True,
                                    member={"role": "staff", "permissions": {}})
        assert "error" in denied
    asyncio.run(check())
