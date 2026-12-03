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
    return dict(dict(kind="draft_reply", contact=CONTACT, content="Waiting for approval",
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
    reads.record("list_deals", {"error": "denied", "message": "restricted"})
    reads.record("list_deals", {"items": [{"deal_id": "one", "note": "Not yet agreed"}]})
    assert reads.select("agreed") == [{"source": "list_deals", "deal_id": "one",
                                      "field": "note", "value": "Not yet agreed"}]
    with pytest.raises(concierge_actions.ActionError):
        reads.select("restricted")


@pytest.mark.parametrize('quote', [
    'stage: Awaiting source tables',
    'Stage: Awaiting source tables',
    'Orchid translation — stage: Awaiting source tables',
    'Outstanding requirement: Awaiting source tables',
])
def test_exact_recorded_field_labels_preserve_source_identity(quote):
    reads = concierge_reply.Evidence()
    reads.record('list_deals', {'deals': [{'deal_id': 'one', 'title': 'Orchid translation',
        'stage': 'Awaiting source tables', 'recorded_fields': [
            {'label': 'Outstanding requirement', 'value': 'Awaiting source tables', 'truncated': False}]}]})
    facts = reads.select(quote)
    assert len(facts) == 1
    assert facts[0]['deal_id'] == 'one' and facts[0]['value'] == 'Awaiting source tables'


@pytest.mark.parametrize('quote', [
    'stage: agreed', 'status: Not yet agreed', 'Another work — stage: Not yet agreed',
    'Completed: Not yet agreed', 'stage: Confirmed',
])
def test_field_rendering_does_not_accept_invented_labels_values_or_identity(quote):
    reads = concierge_reply.Evidence()
    reads.record('list_deals', {'deals': [{'deal_id': 'one', 'title': 'Work', 'stage': 'Not yet agreed'}]})
    with pytest.raises(concierge_actions.ActionError):
        reads.select(quote)


def test_identical_labelled_values_on_distinct_work_remain_ambiguous():
    reads = concierge_reply.Evidence()
    reads.record('list_deals', {'deals': [dict(deal_id=id, stage='Not yet agreed') for id in ['one', 'two']]})
    with pytest.raises(concierge_actions.ActionError):
        reads.select('stage: Not yet agreed')


def test_repeated_exact_work_value_retains_both_field_meanings():
    reads = concierge_reply.Evidence()
    summary = dict(deal_id='one', title='Work', stage='Awaiting revised vector logo')
    reads.record('list_deals', {'deals': [summary]})
    reads.record('list_deals', {'deals': [dict(summary, recorded_fields=[
        {'label': 'Outstanding requirement', 'value': summary['stage'], 'truncated': False}])]})
    facts = reads.select(summary['stage'])
    assert len(facts) == 2
    assert {f['field'] for f in facts} == {'stage', 'value'}
    assert all(f['deal_id'] == 'one' and f['value'] == summary['stage'] for f in facts)


def test_same_work_different_full_values_remain_ambiguous():
    reads = concierge_reply.Evidence()
    reads.record('list_deals', {'deals': [dict(deal_id='one', stage='Not yet agreed', note='Previously agreed')]})
    with pytest.raises(concierge_actions.ActionError):
        reads.select('agreed')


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
        assert 'exact source excerpts' in content['description']
        assert 'No labels' in content['description'] and 'paraphrases' in content['description']


def test_selected_custom_value_keeps_its_meaning_and_limits():
    reads = concierge_reply.Evidence()
    reads.record("list_deals", {"deals": [{"deal_id": "one", "recorded_fields": [
        {"label": "Still needed", "value": "Written agreement", "truncated": False}]}]})
    assert reads.select("Written agreement") == [
        dict(source="list_deals", deal_id="one", label="Still needed", field="value",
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
