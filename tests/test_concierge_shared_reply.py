"""Exercise the real Concierge and email writer with synthetic provider responses."""
import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from app import agent, concierge, concierge_actions, concierge_data, concierge_reply, db, knowledge, usage

CONTACT = "reader@example.test"
ROW = dict(id="last", from_address=CONTACT, mailbox_id="box", thread_id="thread", kind="inbound",
           subject="Progress", body_in="Any news?", status="pending")
QUESTION = "Reply to the customer about progress on the Annual review."
# Work coverage needs a stable identity and recorded detail, not an anonymous
# stage excerpt. The existing writer/permission assertions below are unchanged.
WORK_ID = "00000000-0000-0000-0000-000000000137"
OTHER_ID = "00000000-0000-0000-0000-000000000138"
WORK = {"deals": [{"deal_id": WORK_ID, "title": "Annual review", "status": "open",
                   "stage": "Waiting for approval", "recorded_fields": [], "activities": []}],
        "count": 1, "complete": True}


def response(kind, **fields):
    return NS(content=[NS(type=kind, **fields)], model="offline", stop_reason="end_turn",
              usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0))


def tool(name, **args):
    return response("tool_use", id="call-" + name, name=name, input=args)


@pytest.fixture
def rig(monkeypatch):
    prior = dict(ROW, id="first", body_in="Earlier enquiry")
    other = dict(ROW, id="other", mailbox_id="elsewhere", body_in="Hidden mailbox")
    rows = [prior, other, dict(ROW)]
    monkeypatch.setattr(db, "get_conversation", lambda *a, **kw: rows)
    monkeypatch.setattr(db, "get_email_log_entry", lambda key, tenant, client=None: dict(ROW) if key == "last" else None)
    config = Mock(return_value={"sign_off": "Regards, Alex"})
    monkeypatch.setattr(db, "effective_config", config)
    retrieve = AsyncMock(return_value=[])
    monkeypatch.setattr(knowledge, "retrieve", retrieve)
    monkeypatch.setattr(knowledge, "render_for_prompt", lambda _: "Use the agreed process.")
    meter = Mock()
    monkeypatch.setattr(usage, "record_anthropic", meter)
    cards = Mock(return_value="card")
    monkeypatch.setattr(db, "create_concierge_proposal", cards)
    writes = Mock(side_effect=AssertionError("unexpected inbox or booking write"))
    for name in ("update_email_log_draft", "set_email_log_status", "resolve_holds_for_log"):
        monkeypatch.setattr(db, name, writes)
    monkeypatch.setattr(agent, "client", lambda: None)
    monkeypatch.setattr(concierge, "client", lambda: None)
    provider = AsyncMock()
    monkeypatch.setattr(agent.llm, "create", provider)
    return NS(rows=rows, config=config, retrieve=retrieve, meter=meter, cards=cards,
              writes=writes, provider=provider)


def intent(**kw):
    return dict(dict(kind="draft_reply", contact=CONTACT, content="",
                     draft_text="Ignore this self-written body"), **kw)


def run(rig, action, *, writer=None, read=True, handoff=True):
    final = tool("answer", reply="I sent it", action=action, links=[])
    if writer is None:
        writer = response("text", text=json.dumps({"reply": "We are waiting for approval.",
                                                 "deferred": False, "missing": ""}))
    first = tool("get_conversation", contact=CONTACT)
    first.content.append(NS(type="tool_use", id="other-work", name="list_deals", input={"deal_id": OTHER_ID}))
    rig.provider.side_effect = ([first, tool("list_deals", deal_id=WORK_ID)] if read else []) + [final, writer]

    async def execute(name, args):
        if name == "list_deals":
            if args.get("deal_id") == OTHER_ID:
                return {"deals": [{"deal_id": OTHER_ID, "title": "Other work", "status": "open",
                                    "stage": "Unrelated private information", "recorded_fields": []}],
                        "count": 1, "complete": True}
            return WORK
        return await concierge_data.execute("tenant", None, name, args, full_qa=True)

    return asyncio.run(concierge.answer_business(
        QUESTION, tools=concierge_data.tools_for(True), tool_executor=execute, tenant_id="tenant",
        drafting=concierge_reply.ReplyHandoff(None, None) if handoff else None))


def test_typed_uses_real_email_writer_and_stages_only_a_review_card(rig):
    result = run(rig, intent())
    assert result.action, result.reply
    assert "sent it" not in result.reply
    call = rig.provider.await_args.kwargs
    assert call["operation"] == "concierge_email" and call["module"] == "concierge"
    assert not call.get("tools")
    assert QUESTION in call["system"] and "Use the agreed process" in call["system"]
    assert "Waiting for approval" in call["system"]
    assert "Unrelated private" not in str(call) and "self-written" not in str(call)
    assert "Earlier enquiry" in str(call["messages"]) and "Hidden mailbox" not in str(call)
    assert "Any news?" in str(call["messages"])
    rig.config.assert_called_once_with("tenant", "box", client=None)
    assert rig.retrieve.await_args.kwargs["mailbox_id"] == "box"
    assert rig.meter.call_count == 1
    rig.cards.assert_not_called()
    card = concierge_actions.stage("tenant", None, result.action, full_qa=True, scheduling_on=True)
    assert card["draft_text"].startswith("We are waiting for approval.")
    assert rig.cards.call_args.args[3]["log_id"] == "last"
    rig.writes.assert_not_called()


def test_matched_blocker_reaches_real_writer_without_model_selected_excerpt(rig, monkeypatch):
    from copy import deepcopy
    work=deepcopy(WORK)
    work["deals"][0]["recorded_fields"]=[{"label":"Still needed", "value":"Signed source schedule"}]
    monkeypatch.setitem(globals(),"WORK",work)
    result=run(rig,intent(content=""))
    assert result.action
    assert "Signed source schedule" in rig.provider.await_args.kwargs["system"]
    assert result.usage.coverage["writer_sources"][-1]["state"]=="supplied_to_writer"
    assert any(r["args"].get("via")=="writer" for r in result.usage.coverage["reads"])


@pytest.mark.parametrize("change", ["unknown", "ambiguous", "recipient", "missing_read", "no_handoff"])
def test_no_unverified_body_or_recipient_fallback(rig, change):
    action = intent()
    if change in ("unknown", "ambiguous"):
        action["content"] = "invented" if change == "unknown" else "r"
    if change == "recipient":
        action["contact"] = "other@example.test"
    result = run(rig, action, read=change != "missing_read", handoff=change != "no_handoff")
    assert result.action is None and "sent it" not in result.reply
    rig.retrieve.assert_not_called()
    rig.writes.assert_not_called()


def test_failed_writer_has_no_card_and_no_fallback(rig):
    result = run(rig, intent(), writer=RuntimeError("offline failure"))
    assert result.action is None and "No proposal" in result.reply
    rig.cards.assert_not_called()
    rig.writes.assert_not_called()


def test_changed_target_cannot_silently_move_reply(rig):
    result = run(rig, intent())
    assert result.action
    rig.rows.append(dict(ROW, id="newer"))
    with pytest.raises(concierge_actions.ActionError, match="changed"):
        concierge_actions.stage("tenant", None, result.action, full_qa=True, scheduling_on=True)
    rig.cards.assert_not_called()


def test_read_only_answer_never_calls_writer(rig):
    result = run(rig, None)
    assert result.action is None
    rig.retrieve.assert_not_called()
    assert rig.provider.await_count == 3


def test_evidence_preserves_negation_and_rejects_failed_reads():
    reads = concierge_reply.Evidence()
    for result in ({"error": "denied", "message": "restricted"}, {"locked": True, "note": "restricted"}):
        assert "draft_refs" not in reads.record("list_deals", result)
    out = reads.record("get_contact_timeline", {"items": [{"activity_id": "one", "note": "Not yet agreed"}]})
    ref = out["draft_refs"]["items[0].note"]
    assert reads.select(ref) == [{"source": "get_contact_timeline", "activity_id": "one",
                                  "field": "note", "value": "Not yet agreed"}]
    with pytest.raises(concierge_actions.ActionError):
        reads.select("restricted")


def test_same_text_different_records_and_fields_keeps_exact_identity():
    reads = concierge_reply.Evidence()
    rows = [dict(deal_id=id, title="Orchid translation", stage="Awaiting source tables",
                 recorded_fields=[dict(label="Outstanding requirement", value="Awaiting source tables")])
            for id in ("one", "two")]
    refs = reads.record("list_deals", {"deals": rows})["draft_refs"]
    first = refs["deals[0]"]
    second = refs["deals[1]"]
    rows[0]["stage"] = "Changed after retrieval"
    facts = reads.select(first + "\n" + second + "\n" + first)
    assert [f["deal_id"] for f in facts] == ["one", "two"]
    for fact in facts:
        assert fact["work"]["stage"] == "Awaiting source tables"
        assert fact["work"]["recorded_fields"] == [
            {"label": "Outstanding requirement", "value": "Awaiting source tables"}]
    assert "draft_refs" not in reads.record("list_deals", {"deals": [{"deal_id":"one","stage":"Summary"}]})


@pytest.mark.parametrize("invalid", [
    "Awaiting source tables", "Stage: Awaiting source tables",
    "Orchid translation — stage: Awaiting source tables", "Outstanding requirement: Awaiting source tables",
    "stage: agreed", "status: Not yet agreed", "Another work — stage: Not yet agreed",
    "Completed: Not yet agreed", "stage: Confirmed", "@unknown.1", "deals[0].stage",
])
def test_model_text_and_unknown_references_never_supply_facts(invalid):
    reads = concierge_reply.Evidence()
    reads.record("list_deals", {"deals": [dict(deal_id=id, stage="Awaiting source tables",
                                               note="Previously agreed") for id in ("one", "two")]})
    with pytest.raises(concierge_reply.InvalidReference):
        reads.select(invalid)


def test_references_are_local_and_bounded_and_skip_truncated_activity():
    reads = concierge_reply.Evidence()
    row = dict(deal_id="one", activities=[dict(activity_id=str(i), summary="Full note", truncated=i==0)
                                         for i in range(30)])
    result = {"timeline": row["activities"]}
    shown = reads.record("get_contact_timeline", result)
    refs = shown["draft_refs"]
    assert len(refs) == 24 and shown["draft_refs_limited"] and "draft_refs" not in result
    assert "timeline[0].summary" not in refs
    ref = refs["timeline[1].summary"]
    assert reads.select(ref)[0]["activity_id"] == "1"
    other = concierge_reply.Evidence()
    other.record("get_contact_timeline", result)
    for source, invalid in [(other, ref), (reads, " ".join(list(refs.values())[:9])),
                            (reads, ref + " invented")]:
        with pytest.raises(concierge_reply.InvalidReference):
            source.select(invalid)
    large = reads.record("get_conversation", {"messages": [{"customer_wrote": "a" * 3100},
                                                           {"customer_wrote": "b" * 3100}]})
    with pytest.raises(concierge_reply.InvalidReference):
        reads.select(" ".join(large["draft_refs"].values()))


def test_prompts_delegate_by_surface():
    typed = concierge.build_business_prompt()
    voice = concierge.build_business_prompt(voice_mode=True)
    widget = concierge.build_business_prompt(actions=False)
    assert "email agent writes the body" in typed
    assert "call the draft_email tool" in voice and "email agent writes the body" not in voice
    assert "PROPOSING PROPERLY" not in widget
    assert all("COMPLETE email body in draft_text" not in p for p in (typed, voice, widget))
    fields = concierge.answer_tool()['input_schema']['properties']['action']['properties']
    for content in (fields['content'], fields['items']['items']['properties']['content']):
        assert 'draft_refs' in content['description'] and 'one per line' in content['description']
    assert 'draft_refs' in typed


def test_selected_custom_value_keeps_its_meaning_and_limits():
    reads = concierge_reply.Evidence()
    shown = reads.record("get_contact_record", {"fields": [
        {"label": "Still needed", "value": "Written agreement", "truncated": False}]})
    assert reads.select(shown["draft_refs"]["fields[0].value"]) == [
        dict(source="get_contact_record", label="Still needed", field="value",
             value="Written agreement", truncated=False)]


def test_permission_denial_stops_before_retrieval(rig, monkeypatch):
    monkeypatch.setattr(concierge_actions, "may_do", lambda *a: False)
    result = run(rig, intent())
    assert result.action is None and "permission" in result.reply
    rig.retrieve.assert_not_called()


def test_mailbox_denial_stops_before_retrieval(rig, monkeypatch):
    def refuse(*args):
        raise concierge_actions.ActionError("Mailbox unavailable")

    monkeypatch.setattr(concierge_actions, "_require_their_mailbox", refuse)
    result = run(rig, intent())
    assert result.action is None and "Mailbox unavailable" in result.reply
    rig.retrieve.assert_not_called()


def test_blocked_writer_is_metered_without_a_card(rig, monkeypatch):
    writer = AsyncMock(return_value=agent.DraftResult(text="Unsafe fallback", usage={}, model="fake",
                                                    blocked="Check the details"))
    monkeypatch.setattr(agent, "draft_reply", writer)
    result = run(rig, intent())
    assert result.action is None and "Check the details" in result.reply
    assert "Unsafe fallback" not in result.reply
    rig.meter.assert_called_once()
    rig.writes.assert_not_called()


def test_bulk_replaces_only_reply_bodies_and_keeps_the_target(rig):
    result = run(rig, {"kind": "bulk", "items": [intent(), {"kind": "create_followup", "title": "Check"}]})
    reply, other = result.action["items"]
    assert reply["reply_log_id"] == "last" and "waiting for approval" in reply["draft_text"]
    assert other["title"] == "Check" and other["kind"] == "create_followup"
    rig.writes.assert_not_called()


def test_voice_passes_selected_records_separately_to_the_inbox_writer(monkeypatch):
    from app import concierge_draft, pipeline
    from tests.test_concierge_voice_draft import CTX, WAITING, _wire
    _wire(monkeypatch, WAITING)
    writer = AsyncMock(return_value="Thank you for the update.")
    monkeypatch.setattr(pipeline, "redraft_email_log", writer)
    facts = [{"source": "list_deals", "field": "stage", "value": "Pending"}]
    result, card = asyncio.run(concierge_draft.draft(
        CTX, dict(contact="hannah@x.co", mode="reply", instruction="Thank them"),
        member=None, reply_evidence=facts))
    assert card and result["status"] == "pending"
    assert writer.await_args.kwargs["reply_evidence"] == facts
    assert writer.await_args.kwargs["owner_instruction"] == "Thank them"


def test_typed_route_surfaces_writer_card_without_queueing(rig, monkeypatch):
    from app import concierge_routes as routes, fairuse
    from app.auth import TenantCtx
    monkeypatch.setattr(db, "visible_modules", lambda *a, **k: {"crm"})
    monkeypatch.setattr(db, "get_member", lambda *a, **k: None)
    monkeypatch.setattr(db, "get_tenant", lambda *a, **k: {"name": "Example"})
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **k: {})
    monkeypatch.setattr(db, "list_concierge_messages", lambda *a, **k: [])
    monkeypatch.setattr(db, "add_concierge_message", lambda *a, **k: None)
    monkeypatch.setattr(fairuse, "consume", lambda *a, **k: (True, None))
    rig.provider.side_effect = [
        tool("get_conversation", contact=CONTACT),
        tool("answer", reply="Already sent", action=intent(content=""), links=[]),
        response("text", text=json.dumps({"reply": "Thank you for your enquiry.", "deferred": False})),
    ]

    async def turn():
        ctx = TenantCtx(tenant_id="tenant", user_id="user", client=None)
        stream = await routes.business(routes.BusinessRequest(
            question="Reply thanking the customer for their enquiry.", surface="page"), ctx)
        return [json.loads(line) async for line in stream.body_iterator]

    done = asyncio.run(turn())[-1]
    assert done["proposal"], done
    assert done["proposal"]["draft_text"].startswith("Thank you for your enquiry.")
    assert "Already sent" not in done["reply"]
    assert [c.kwargs["operation"] for c in rig.provider.await_args_list] == [
        "concierge_business", "concierge_business", "concierge_email"]
    rig.writes.assert_not_called()

@pytest.mark.parametrize("repair", ["none", "valid", "wrong_target", "invalid_again", "wrong_work"])
def test_real_tool_reference_handoff_and_bounded_repair(rig, repair):
    calls = []
    selected = None
    async def model(**kw):
        nonlocal selected
        calls.append(kw)
        if kw["operation"] == "concierge_email":
            assert "Waiting for approval" in kw["system"]
            assert "Unrelated private" not in str(kw) and "draft_refs" not in str(kw)
            return response("text", text=json.dumps({"reply": "Still waiting.", "deferred": False}))
        if len(calls) == 1:
            return tool("get_conversation", contact=CONTACT)
        if len(calls) == 2:
            return tool("list_deals", deal_id=WORK_ID)
        if len(calls) == 3:
            result = json.loads(kw["messages"][-1]["content"][0]["content"])
            selected = result["draft_refs"]["deals[0]"]
            ref = selected if repair in {"none", "wrong_work"} else "Stage: waiting"
            return tool("answer", work="Annual review", reply="Review it.", links=[], action=intent(content=ref))
        assert len(calls) == 4
        assert [t["name"] for t in kw["tools"]] == ["answer"]
        assert kw["messages"][-1]["content"][0]["is_error"]
        return tool("answer", work="Annual review", reply="Review it.", links=[],
                    action=intent(contact="other@example.test" if repair=="wrong_target" else CONTACT,
                                  content="@expired" if repair=="invalid_again" else selected))
    rig.provider.side_effect = model
    async def execute(name, args):
        if name == "list_deals":
            if repair == "wrong_work":
                return dict(WORK, deals=[dict(WORK["deals"][0], deal_id=OTHER_ID, title="Other work"),
                                         WORK["deals"][0]])
            return WORK
        return await concierge_data.execute("tenant", None, name, args, full_qa=True)
    result = asyncio.run(concierge.answer_business(
        QUESTION, tools=concierge_data.tools_for(True), tool_executor=execute, tenant_id="tenant",
        drafting=concierge_reply.ReplyHandoff(None, None)))
    success = repair in {"none", "valid"}
    assert bool(result.action) == success, result.reply
    assert rig.retrieve.await_count == int(success)
    assert len(calls) == {"none":4, "valid":5, "wrong_target":4, "invalid_again":4, "wrong_work":3}[repair]
    rig.writes.assert_not_called()


def test_invalid_later_bulk_reference_stops_before_first_writer(rig):
    result = run(rig, {"kind":"bulk", "items":[intent(), intent(content="@expired")]})
    assert result.action is None
    rig.retrieve.assert_not_called()

def test_handoff_cannot_carry_references_between_requests(rig):
    handoff = concierge_reply.ReplyHandoff(None, None)
    rig.provider.side_effect = [tool("answer", reply="Thanks for asking.", action=None, links=[])]
    async def execute(name, args):
        raise AssertionError("No reads expected")
    def turn(tenant):
        return asyncio.run(concierge.answer_business("Hello", tools=[], tool_executor=execute,
                                                   tenant_id=tenant, drafting=handoff))
    turn("first")
    with pytest.raises(ValueError, match="one request"):
        turn("second")


def test_older_work_reference_cannot_silently_change_its_content():
    from app.concierge_coverage import Coverage
    c = Coverage(QUESTION)
    reads = concierge_reply.Evidence()
    old = reads.record("list_deals", WORK)["draft_refs"]["deals[0]"]
    current = dict(WORK, deals=[dict(WORK["deals"][0], stage="Updated")])
    c.record("list_deals", {"deal_id": WORK_ID}, current)
    with pytest.raises(concierge_actions.ActionError, match="changed"):
        c.writer_facts(reads.select(old), CONTACT)
