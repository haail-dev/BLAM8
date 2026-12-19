"""Guard against returning a process report after a successful lookup."""
import asyncio

import pytest

from app import portal_chat
from tests.test_portal_intention_nudge import _msg, _text, _tool

REPORT = "The customer asked for information. I correctly answered using the knowledge base."
ANSWER = "It costs £14. Please give at least 48 hours' notice."


@pytest.mark.parametrize("last,expect", [
    (ANSWER, ANSWER), (REPORT, None), ("", None), ("I've booked you in.", None), ("tool", None)
])
def test_repair_without_actions(monkeypatch, last, expect):
    scripted = [
        _msg([_tool("search_knowledge_base", {"query": q}, q)
              for q in ("price", "notice")], "tool_use"),
        _msg([_text(REPORT)], "end_turn"),
        (_msg([_tool("create_booking", {})], "tool_use") if last == "tool"
         else _msg([_text(last)], "end_turn")),
    ]
    lookups = []
    calls = []

    async def create(**kwargs):
        calls.append(kwargs.get("tool_choice"))
        return scripted.pop(0)

    async def execute(name, args):
        lookups.append(name)
        return {"entries": [{"source": "Information", "content": ANSWER}]}

    monkeypatch.setattr(portal_chat.llm, "create", create)
    monkeypatch.setattr(portal_chat, "client", lambda: None)
    result, _, _ = asyncio.run(portal_chat.answer_portal(
        "What does it cost and how much notice do you need?", system="Answer the guest.",
        tools=[{"name": "search_knowledge_base"}], tool_executor=execute))
    assert calls == [None, None, {"type": "none"}]
    assert lookups == ["search_knowledge_base"] * 2
    assert result == expect if expect else "contact the business" in result
