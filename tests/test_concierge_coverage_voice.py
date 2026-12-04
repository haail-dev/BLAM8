"""Scripted verification of the actual voice route, tool loop and writer boundary."""
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from app import concierge, concierge_data, concierge_draft, concierge_routes, trace
from tests.test_concierge_coverage import ID, ROW, QUESTION, result, response, call
from tests.test_voice_live import client as voice_client


@pytest.mark.parametrize("found", [True, False, "omitted", "hint"])
def test_voice_route_checks_work_before_entering_writer(voice_client, monkeypatch, found):
    db = concierge_routes.db
    for name, value in (("visible_modules", {"crm"}), ("get_tenant", {"name": "Synthetic"}),
                        ("get_tenant_config", {})):
        monkeypatch.setattr(db, name, lambda *a, _value=value, **k: _value)
    monkeypatch.setattr(db, "add_concierge_message", lambda *a, **k: None)
    monkeypatch.setattr(trace, "emit", lambda *a, **k: None)
    monkeypatch.setattr(concierge_routes.usage, "record_anthropic", lambda *a, **k: None)
    monkeypatch.setattr(concierge_routes.fairuse, "consume", lambda *a, **k: (True, None))
    monkeypatch.setattr(concierge, "client", lambda: None)
    reads = []
    def lookup(tenant, client, args, member=None):
        assert tenant == "t1" and client is None
        reads.append(args)
        if found in ("omitted", "hint") and not args.get("deal_id"):
            return result({k: v for k, v in ROW.items() if k != "recorded_fields"})
        return result(ROW) if found else result()
    monkeypatch.setitem(concierge_data._EXECUTORS, "list_deals", lookup)
    monkeypatch.setitem(concierge_data._EXECUTORS, "search_contacts", lambda *a, **k: {
        "contacts": [{"name": "Mara", "email": "mara@example.test"}], "count": 1})
    monkeypatch.setitem(concierge_data._EXECUTORS, "search_conversations", lambda *a, **k: {
        "conversations": [{"subject": "Harbour catalogue"}], "count": 1})
    draft = AsyncMock(return_value=({"status": "pending"}, {"status": "pending", "log_id": "synthetic"}))
    monkeypatch.setattr(concierge_draft, "draft", draft)
    drafting = response(call("draft_email", contact="mara@example.test", mode="reply", work="" if found == "hint" else "Harbour catalogue",
                             instruction=QUESTION))
    initial = [call("search_contacts", query="Mara")]
    if found == "hint":
        initial.append(call("search_conversations", query="Harbour catalogue"))
    elif found != "omitted":
        initial.append(call("list_deals", deal_id=ID))
    sequence = iter([response(*initial), drafting] +
        ([response(call("list_deals", deal_id=ID)), drafting] if found in ("omitted", "hint") else []) + [
        response(NS(type="text", text=json.dumps({"reply": "The draft is waiting for approval.",
                  "work": "Harbour catalogue", "links": [], "action": {"kind": "", "fields": "{}"}})), stop="end_turn")])
    async def stream(*, on_delta, **kw):
        if found in ("omitted", "hint") and len(reads) == 1:
            assert "evidence_correction" in json.dumps(kw["messages"][-1])
            assert ID in json.dumps(kw["messages"][-1])
        msg = next(sequence)
        if found is True and msg is drafting:
            outputs = [json.loads(block["content"]) for block in kw["messages"][-1]["content"]]
            work = next(out for out in outputs if "deals" in out)
            msg.content[0].input["evidence"] = work["draft_refs"]["deals[0]"]
        for block in msg.content:
            if block.type == "text":
                await on_delta(block.text)
        return msg
    monkeypatch.setattr(concierge.llm, "stream", stream)
    res = voice_client.post("/concierge/voice/chat", json={"question": QUESTION})
    assert res.status_code == 200
    frames = [json.loads(f[6:]) for f in res.text.split("\n\n") if f.startswith("data: ")]
    assert not [f for f in frames if f["t"] == "error"], frames
    done = next(f for f in frames if f["t"] == "done")
    if found:
        assert draft.await_count == 1 and len(reads) == (2 if found in ("omitted", "hint") else 1)
        facts = draft.await_args.kwargs["reply_evidence"]
        assert facts[0]["work"]["deal_id"] == ID
        assert "Revised vector logo" in json.dumps(facts)
        assert draft.await_args.args[1]["contact"] == "mara@example.test"
        assert "approval" in done["reply"]
    else:
        draft.assert_not_called()
        assert len(reads) == 2  # original exact read plus the sole title correction
        assert "No proposal" in done["reply"]
