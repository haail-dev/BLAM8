"""Scripted infrastructure verification; requests never reveal evaluator facts."""
import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from app import concierge, concierge_coverage as coverage, concierge_data, concierge_reply, trace

ID = "00000000-0000-0000-0000-000000000137"
OTHER = "00000000-0000-0000-0000-000000000138"
QUESTION = "Please write back to Mara about where the Harbour catalogue has got to."
ROW = {"deal_id": ID, "title": "Harbour catalogue production", "status": "open",
       "stage": "In progress", "contact_email": "nico@example.test", "contact_id": "nico",
       "recorded_fields": [{"key": "needed", "label": "Still needed",
                            "value": "Revised vector logo", "truncated": False}],
       "activities": [], "more_activities": None, "more_visible_fields": None}


def result(*rows, complete=True):
    return {"deals": deepcopy(list(rows)), "count": len(rows), "complete": complete,
            "total_matches": len(rows) if complete else None}


def response(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop, model="scripted",
              usage=NS(input_tokens=10, output_tokens=2, cache_read_input_tokens=0,
                       cache_creation_input_tokens=0))


def call(name, **args):
    return NS(type="tool_use", name=name, id="call-"+name, input=args)


def answer(work="Harbour catalogue", reply="The recorded work still needs revised artwork.", **extra):
    return response(call("answer", reply=reply, work=work, **extra))


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(concierge, "client", lambda: None)
    provider = AsyncMock()
    monkeypatch.setattr(concierge.llm, "create", provider)
    receipts = []
    monkeypatch.setattr(trace, "emit", lambda *a, **k: receipts.append(k))
    calls = []
    values = []

    def lookup(tenant, client, args, member=None):
        assert tenant == "synthetic-tenant" and client is sentinel
        calls.append(deepcopy(args))
        out = values.pop(0)
        if isinstance(out, Exception):
            raise out
        return deepcopy(out)

    sentinel = object()
    monkeypatch.setitem(concierge_data._EXECUTORS, "list_deals", lookup)

    async def execute(name, args):
        return await concierge_data.execute("synthetic-tenant", sentinel, name, args, full_qa=True)

    def run(sequence, rows, *, question=QUESTION, **kw):
        provider.side_effect = sequence
        values[:] = rows
        return asyncio.run(concierge.answer_business(
            question, tools=concierge_data.tools_for(True), tool_executor=execute,
            tenant_id="synthetic-tenant", **kw))
    return NS(run=run, calls=calls, provider=provider, receipts=receipts, execute=execute)


def test_correct_work_requires_no_correction_or_extra_model_call(rig):
    out = rig.run([response(call("list_deals", deal_id=ID)), answer()], [result(ROW)])
    assert out.action is None
    assert rig.calls == [{"deal_id": ID}]
    assert rig.provider.await_count == 2
    assert out.usage.coverage["decision"] == "covered"
    assert out.usage.coverage["correction"] is None


@pytest.mark.parametrize("question,title,blocker", [
    (QUESTION, "Harbour catalogue", "Revised vector logo"),
    ("Could you prepare an email updating Quinn on the Orchid translation?", "Orchid translation", "Source tables"),
    ("What is the progress on the Birch House sink leak?", "Birch House sink leak", "Resident access confirmation"),
])
def test_material_work_omission_gets_one_search_then_normal_exact_read(rig, question, title, blocker):
    row = dict(ROW, title=title, recorded_fields=[{"label": "Needed", "value": blocker}])
    summary = {k: v for k, v in row.items() if k not in {"recorded_fields", "activities"}}
    out = rig.run([answer(title, "All done."), response(call("list_deals", deal_id=ID)), answer(title)],
                  [result(summary), result(row)], question=question)
    assert blocker.lower() not in question.lower()
    assert rig.calls == [{"query": title, "status": "all", "limit": 20}, {"deal_id": ID}]
    assert out.usage.coverage["decision"] == "covered"
    correction = out.usage.coverage["correction"]
    assert correction["retrievals"] == 1 and correction["provider_calls_for_lookup"] == 0
    assert correction["subsequent_usage"]["input_tokens"] == 20
    assert out.usage["input_tokens"] == 30


def test_search_only_gets_one_exact_detail_correction(rig):
    summary = {k: v for k, v in ROW.items() if k not in {"recorded_fields", "activities"}}
    out = rig.run([response(call("list_deals", query="Harbour catalogue")), answer(), answer()],
                  [result(summary), result(ROW)])
    assert rig.calls[-1] == {"deal_id": ID}
    assert out.usage.coverage["decision"] == "covered"
    assert out.usage.coverage["correction"]["reason"] == "detail_missing"


@pytest.mark.parametrize("question,query,title", [
    (QUESTION, "Harbour catalogue", "Harbour catalogue production"),
    ("How is the Orchid translation progressing?", "Orchid translation", "Orchid translation assignment"),
    ("What is the progress on the Cedar House repair?", "Cedar House repair", "Cedar House repair assessment"),
])
def test_returned_longer_title_keeps_request_grounded_search_identity(rig, question, query, title):
    row = dict(ROW, title=title)
    summary = {k: v for k, v in row.items() if k not in {"recorded_fields", "activities"}}
    out = rig.run([response(call("list_deals", query=query)), answer(title), answer(title)],
                  [result(summary), result(row)], question=question)
    assert out.usage.coverage["work"] == query
    assert out.usage.coverage["decision"] == "covered"
    assert rig.calls == [{"query": query}, {"deal_id": ID}]
    assert rig.provider.await_args_list[-1].kwargs['tool_choice']['type'] == 'any'


def test_declared_returned_title_does_not_bypass_ambiguity_or_partial_window():
    for complete, second, expected in [(True, True, 'ambiguous'), (False, False, 'partial')]:
        gate = coverage.Coverage(QUESTION)
        rows = [ROW] + ([dict(ROW, deal_id=OTHER)] if second else [])
        gate.record('list_deals', {'query': 'Harbour catalogue'}, result(*rows, complete=complete))
        gate.declare(ROW['title'])
        assert gate.assess() == expected


def test_unrelated_search_cannot_supply_a_declared_work_identity():
    gate = coverage.Coverage(QUESTION)
    gate.record('list_deals', {'query': 'Other work'}, result(dict(ROW, title='Other work production')))
    gate.declare('Other work production')
    assert gate.assess() == 'identity_missing'


@pytest.mark.parametrize("complete,second,expected", [
    (True, False, "covered"), (False, False, "partial"), (True, True, "ambiguous"),
])
def test_detail_reference_preserves_search_scope_after_id_lookup(complete, second, expected):
    gate = coverage.Coverage(QUESTION)
    gate.evidence = concierge_reply.Evidence()
    summary = {k: v for k, v in ROW.items() if k != "recorded_fields"}
    rows = [summary] + ([dict(summary, deal_id=OTHER)] if second else [])
    gate.record("list_deals", {"query": "Harbour catalogue"}, result(*rows, complete=complete))
    gate.record("list_deals", {"deal_id": ID}, result(ROW))
    ref = gate.evidence.record("list_deals", result(ROW))["draft_refs"]["deals[0]"]
    action = {"kind": "draft_reply", "content": ref}
    out = gate.apply(concierge.BusinessReply("Review it.", [], action, {}, "scripted"))
    assert gate.work == "Harbour catalogue"
    assert gate.assess() == expected
    assert bool(out.action) == (expected == "covered")


def test_automatic_detail_result_issues_refs_without_polluting_coverage():
    gate = coverage.Coverage(QUESTION)
    gate.evidence = concierge_reply.Evidence()
    gate.declare("Harbour catalogue")
    gate.remaining = 1
    gate.record("list_deals", {"query": gate.work}, result({k:v for k,v in ROW.items() if k != "recorded_fields"}))
    gate.bind(AsyncMock(return_value=result(ROW)))
    out = asyncio.run(gate.correct())
    ref = out["result"]["draft_refs"]["deals[0]"]
    assert gate.evidence.select(ref)[0]["work"] == ROW
    assert "draft_refs" not in json.dumps(gate.reads)


def test_correction_still_allows_another_lookup_before_answer(rig):
    summary = {k: v for k, v in ROW.items() if k not in {"recorded_fields", "activities"}}
    out = rig.run([response(call('list_deals', query='Harbour catalogue')), answer(),
                   response(call('list_deals', deal_id=ID)), answer()],
                  [result(summary), result(ROW), result(ROW)])
    assert out.usage.coverage['decision'] == 'covered'
    for call_args in rig.provider.await_args_list[2:]:
        assert call_args.kwargs['tool_choice']['type'] == 'any'
        assert 'list_deals' in [t['name'] for t in call_args.kwargs['tools']]


@pytest.mark.parametrize("lookup,decision", [
    ({"error": "lookup_failed"}, "failed"),
    ({"locked": True}, "restricted"),
    ({"error": "not_your_door"}, "restricted"),
    (result(), "empty"),
    (result(dict(ROW, text_truncated=True)), "partial"),
    (result(dict(ROW, title="Other work", deal_id=OTHER)), "work_missing"),
])
def test_inconclusive_correction_does_not_allow_completion_or_draft(rig, lookup, decision):
    out = rig.run([answer(reply="Everything is complete.", action={"kind": "draft_reply"}), answer()], [lookup])
    assert out.action is None and "No proposal was prepared" in out.reply
    assert out.usage.coverage["decision"] == decision
    assert len(rig.calls) == 1


def test_ambiguous_candidates_are_not_arbitrarily_selected(rig):
    second = dict(ROW, deal_id=OTHER, title="Harbour catalogue revised edition")
    out = rig.run([response(call("list_deals", query="Harbour catalogue")), answer()], [result(ROW, second)])
    assert out.action is None and "Which work record" in out.reply
    assert len(rig.calls) == 1
    assert out.usage.coverage["decision"] == "ambiguous"


def test_current_and_historical_work_are_distinct(rig):
    old = dict(ROW, deal_id=OTHER, status="won", stage="Delivered")
    out = rig.run([response(call("list_deals", query="Harbour catalogue", status="all")), answer()], [result(ROW, old)])
    assert out.usage.coverage["work_id"] == ID
    c = coverage.Coverage("What is the status of the completed Harbour catalogue?")
    c.declare("Harbour catalogue")
    c.record("list_deals", {"status": "all"}, result(ROW, old))
    assert c.assess() == "covered" and c.selected["deal_id"] == OTHER


def test_correction_allowance_does_not_reset_and_loop_cap_is_preserved(rig, monkeypatch):
    monkeypatch.setattr(concierge, "BUSINESS_TOOL_LOOP_MAX", 2)
    summary = {k:v for k,v in ROW.items() if k != "recorded_fields"}
    out = rig.run([answer(), answer()], [result(summary)])
    assert rig.provider.await_count == 2 and len(rig.calls) == 1
    assert out.action is None and out.usage.coverage["decision"] == "detail_missing"


def test_last_round_and_cancellation_do_not_start_correction(rig, monkeypatch):
    monkeypatch.setattr(concierge, "BUSINESS_TOOL_LOOP_MAX", 1)
    out = rig.run([answer()], [])
    assert not rig.calls and out.action is None
    out = rig.run([], [], cancelled=lambda: True)
    assert out.reply == "" and not rig.calls


def test_simple_request_avoids_work_retrieval(rig):
    out = rig.run([answer("", "You're welcome.")], [], question="Thanks for your help.")
    assert not rig.calls and rig.provider.await_count == 1
    assert out.reply == "You're welcome." and out.usage.coverage["decision"] == "not_required"


def test_model_cannot_replace_requested_work_or_reuse_another_request(rig):
    out = rig.run([answer("Unrelated account", "All done.")], [])
    assert not rig.calls and out.usage.coverage["decision"] == "identity_missing"
    a, b = coverage.Coverage(QUESTION), coverage.Coverage(QUESTION)
    a.declare("Harbour catalogue"); a.record("list_deals", {"deal_id": ID}, result(ROW))
    assert a.assess() == "covered"
    assert b.assess() == "identity_missing" and not b.reads


@pytest.mark.parametrize("recipient", ["mara@example.test", "nico@example.test"])
def test_writer_receives_blocker_even_when_model_selects_no_work_excerpt(recipient):
    name = "Mara" if recipient.startswith("mara") else "Nico"
    c = coverage.Coverage(QUESTION.replace("Mara", name)); c.declare("Harbour catalogue")
    c.record("list_deals", {"deal_id": ID}, result(ROW))
    c.record("search_contacts", {"query": name}, {"contacts": [{"name": name, "email": recipient}]})
    facts = c.writer_facts([], recipient)
    assert facts[0]["work"]["recorded_fields"][0]["value"] == "Revised vector logo"
    assert facts[0]["work"]["contact_email"] == "nico@example.test"
    assert c.writer_sources[-1]["recipient"] == recipient
    assert facts[0]["work"]["more_activities"] is None


def test_wrong_work_and_unrelated_support_cannot_enter_writer():
    c = coverage.Coverage(QUESTION); c.declare("Harbour catalogue")
    c.record("list_deals", {"deal_id": ID}, result(ROW))
    c.record("search_contacts", {"query": "Mara"}, {"contacts": [{"name": "Mara", "email": "mara@example.test"}]})
    from app.concierge_actions import ActionError
    with pytest.raises(ActionError, match="different work"):
        c.writer_facts([{"source": "list_deals", "deal_id": OTHER, "value": "Delivered"}], "mara@example.test")
    with pytest.raises(ActionError, match="connect"):
        c.writer_facts([{"source": "get_conversation", "subject": "Other work", "value": "Agreed"}], "mara@example.test")


def test_offer_stays_qualified_and_unsent_draft_is_not_agreement():
    reads = concierge_reply.Evidence()
    shown = reads.record("get_conversation", {"contact": "emery@example.test", "messages": [
        {"subject": "Harbour catalogue", "customer_wrote": "We can offer Friday provided the artwork arrives. Nothing is confirmed.",
         "agent_reply": "Friday is confirmed.", "reply_status": "pending"}]})
    assert "messages[0].agent_reply" not in shown["draft_refs"]
    fact = reads.select(shown["draft_refs"]["messages[0].customer_wrote"])
    assert fact[0]["value"].endswith("Nothing is confirmed.")
    from app.concierge_actions import ActionError
    with pytest.raises(ActionError, match="reference"):
        reads.select("Friday is confirmed.")


def test_voice_draft_gate_runs_before_effectful_executor():
    c = coverage.Coverage(QUESTION); c.remaining = 3
    effects = []
    async def execute(name, args):
        if name == "list_deals":
            return {"locked": True}
        effects.append(name)
        return {"status": "pending"}
    run = c.bind(execute)
    out = asyncio.run(run("draft_email", {"work": "Harbour catalogue", "contact": "mara@example.test"}))
    assert out["error"] == "evidence_incomplete" and not effects


def test_permission_boundary_applies_to_automatic_lookup(monkeypatch):
    forbidden = AsyncMock(side_effect=AssertionError("restricted CRM must not run"))
    monkeypatch.setitem(concierge_data._EXECUTORS, "list_deals", forbidden)
    async def execute(name, args):
        return await concierge_data.execute("tenant-b", None, name, args, full_qa=False)
    c=coverage.Coverage(QUESTION);c.declare("Harbour catalogue");c.remaining=2;c.bind(execute)
    asyncio.run(c.correct())
    assert c.assess() == "restricted"
    forbidden.assert_not_called()


def test_primary_work_contact_cannot_replace_explicit_recipient():
    c = coverage.Coverage(QUESTION); c.declare("Harbour catalogue")
    c.record("list_deals", {"deal_id": ID}, result(dict(ROW, contact_name="Nico")))
    c.record("search_contacts", {"query": "Mara"}, {"contacts": [{"name": "Mara", "email": "mara@example.test"}]})
    from app.concierge_actions import ActionError
    with pytest.raises(ActionError, match="requested recipient"):
        c.writer_facts([], "nico@example.test")


def test_partial_candidate_window_is_not_narrowed_to_arbitrary_first_row(rig):
    out = rig.run([response(call("list_deals", query="Harbour catalogue", limit=1)), answer()],
                  [result(ROW, complete=False)])
    assert len(rig.calls) == 1 and out.usage.coverage["decision"] == "partial"
    assert "incomplete" in out.reply


@pytest.mark.parametrize("declared_late", [False, True])
def test_streamed_work_answer_waits_for_coverage(rig, monkeypatch, declared_late):
    spoken = []
    question = "Tell me about the Harbour catalogue." if declared_late else QUESTION
    async def stream(*, on_delta, **kw):
        raw = json.dumps({"reply": "Everything is complete.", "work": "Harbour catalogue",
                          "links": [], "action": {"kind": "", "fields": "{}"}})
        await on_delta(raw[:30]); await on_delta(raw[30:])
        assert not spoken
        return response(NS(type="text", text=raw), stop="end_turn")
    monkeypatch.setattr(concierge.llm, "stream", stream)
    monkeypatch.setattr(concierge, "BUSINESS_TOOL_LOOP_MAX", 1)
    out = rig.run([], [], question=question, voice_mode=True,
                  on_delta=lambda text, round: spoken.append(text))
    assert "Everything is complete" not in "".join(spoken)
    assert out.reply in "".join(spoken) and out.action is None


def test_background_worker_uses_same_gate_without_proposing_action(rig, monkeypatch):
    from app import concierge_tasks, db, fairuse, usage
    saved = []
    monkeypatch.setattr(db, "update_concierge_task", lambda key, fields: saved.append(fields))
    monkeypatch.setattr(concierge_tasks, "_publish", lambda *a, **k: None)
    monkeypatch.setattr(fairuse, "consume", lambda *a, **k: (True, None))
    monkeypatch.setattr(usage, "record_anthropic", lambda *a, **k: None)
    monkeypatch.setattr(concierge_tasks.settings, "concierge_task_loop", "single")
    rig.provider.side_effect = [answer("Unrelated work", "All done.")]
    asyncio.run(concierge_tasks._run_one(
        {"id": "task", "batch_id": "batch", "title": "Progress", "instruction": QUESTION},
        tenant={"name": "Synthetic"}, tenant_id="synthetic-tenant", user_id="operator",
        member=None, full_qa=True, scheduling_on=True))
    assert saved[-1]["status"] == "needs_you"
    assert "Which work record" in saved[-1]["outcome"] and not rig.calls


def test_work_state_does_not_establish_a_named_persons_agreement():
    c = coverage.Coverage("What is the progress on Birch House? Has Robin agreed access?")
    c.declare("Birch House")
    c.record("list_deals", {"deal_id": ID}, result(dict(ROW, title="Birch House")))
    c.record("search_contacts", {"query": "Robin"}, {"contacts": [
        {"name": "Robin", "email": "robin@example.test"}, {"name": "Drew", "email": "drew@example.test"}]})
    c.record("get_conversation", {"contact": "drew@example.test"}, {
        "contact": "drew@example.test", "count": 1, "messages": [
            {"subject": "Birch House", "customer_wrote": "I offered a visit if Robin agrees."}]})
    assert c.assess() == "correspondence_missing"
    c.record("get_conversation", {"contact": "robin@example.test"}, {
        "contact": "robin@example.test", "count": 1, "messages": [
            {"subject": "Birch House", "customer_wrote": "I have not agreed access yet."}]})
    assert c.assess() == "covered"  # establishes that the source was checked, not a positive agreement
    assert c.receipt({})["required_categories"][-1] == "correspondence"


def test_worker_retry_keeps_one_correction_allowance_without_sharing_evidence():
    allowance = {"used": False}
    calls = []
    async def execute(name, args):
        calls.append(args)
        return {"error": "lookup_failed"}
    for _ in range(2):
        c=coverage.Coverage(QUESTION, correction_allowance=allowance)
        c.declare("Harbour catalogue");c.remaining=2;c.bind(execute)
        assert not c.reads
        asyncio.run(c.correct())
    assert len(calls)==1


def test_explicit_stable_id_can_correct_a_historical_record(rig):
    old=dict(ROW,status="won",stage="Delivered")
    out=rig.run([answer(ID),answer(ID)], [result(old)],
                question=f"What is the progress recorded for {ID}?")
    assert rig.calls==[{"deal_id":ID}]
    assert out.usage.coverage["decision"]=="covered"


def test_later_missing_evidence_cannot_deny_a_voice_draft_already_created():
    c=coverage.Coverage(QUESTION);c.draft_status="pending"
    out=c.apply(concierge.BusinessReply("Done",[],None,{},"scripted"))
    assert "waiting for approval" in out.reply and "no proposal" not in out.reply.lower()


def test_exact_read_does_not_erase_an_incomplete_candidate_window():
    c=coverage.Coverage(QUESTION);c.declare("Harbour catalogue")
    c.record("list_deals",{"query":"Harbour catalogue","limit":1},result(ROW,complete=False))
    c.record("list_deals",{"deal_id":ID},result(ROW))
    assert c.assess()=="partial"


def test_orchestration_rejects_cross_request_or_tenant_coverage_reuse(rig):
    c=coverage.Coverage("Thanks for your help.")
    rig.run([answer("", "You're welcome.")],[],question=c.question,coverage=c)
    with pytest.raises(ValueError,match="one request"):
        asyncio.run(concierge.answer_business(c.question, tools=[], tool_executor=rig.execute,
                                             tenant_id="different-tenant", coverage=c))


def test_malformed_stream_cannot_escape_before_retry_declares_work(rig, monkeypatch):
    spoken = []
    raw = '{"reply":"Everything is complete ('
    async def stream(*, on_delta, **kw):
        await on_delta(raw)
        return response(NS(type="text", text=raw), stop="end_turn")
    monkeypatch.setattr(concierge.llm, "stream", stream)
    monkeypatch.setattr(concierge, "BUSINESS_TOOL_LOOP_MAX", 1)
    retry = json.dumps({"reply": "Everything is complete.", "work": "Harbour catalogue",
                        "links": [], "action": {"kind": "", "fields": "{}"}})
    out = rig.run([response(NS(type="text", text=retry), stop="end_turn")], [],
                  question="Tell me about the Harbour catalogue.", voice_mode=True,
                  on_delta=lambda text, round: spoken.append(text))
    assert "Everything is complete" not in "".join(spoken)
    assert out.reply in "".join(spoken) and out.action is None


def test_required_correspondence_crosses_handoff_even_when_excerpt_omitted():
    c = coverage.Coverage("Reply to Mara about progress on Harbour catalogue and the offered press availability.")
    c.declare("Harbour catalogue")
    c.record("list_deals", {"deal_id": ID}, result(ROW))
    c.record("search_contacts", {"query": "Mara"}, {"contacts": [{"name": "Mara", "email": "mara@example.test"}]})
    c.record("get_conversation", {"contact": "emery@example.test"}, {
        "contact": "emery@example.test", "count": 2, "messages": [
            {"subject": "Harbour catalogue", "customer_wrote": "Friday is offered only if the artwork arrives. Nothing is confirmed."},
            {"subject": "Other project", "customer_wrote": "An unrelated private arrangement."}]})
    facts = c.writer_facts([], "mara@example.test")
    assert facts[1]["contact"] == "emery@example.test"
    assert facts[1]["value"].endswith("Nothing is confirmed.")
    assert "unrelated private" not in json.dumps(facts)
    assert c.writer_sources[-1]["sources"] == ["list_deals", "get_conversation"]


def topic_read(gate, query="Harbour catalogue", *, name="search_conversations", outcome=None):
    gate.record(name, {"query": query}, outcome if outcome is not None else {
        "conversations": [{"subject": query}], "count": 1})


def test_missing_declaration_recovers_only_a_lookup_hint():
    gate = coverage.Coverage(QUESTION)
    topic_read(gate)
    gate.declare("")
    assert gate.assess() == "work_missing"
    assert gate.work == "Harbour catalogue" and gate.selected is None
    assert gate.receipt({})["work_id"] is None


@pytest.mark.parametrize("queries,expected", [
    (["Harbour catalogue", "HARBOUR   catalogue"], "work_missing"),
    (["Harbour catalogue", "catalogue"], "identity_missing"),
    (["Other project"], "identity_missing"),
    (["Mara"], "identity_missing"),
    ([""], "identity_missing"),
    ([None], "identity_missing"),
    ([{}], "identity_missing"),
    (["x" * 201], "identity_missing"),
])
def test_query_recovery_requires_one_bounded_owner_grounded_phrase(queries, expected):
    gate = coverage.Coverage(QUESTION)
    for query in queries:
        topic_read(gate, query)
    assert gate.assess() == expected


@pytest.mark.parametrize("name,outcome", [
    ("search_contacts", {"count": 1}),
    ("get_conversation", {"count": 1, "subject": "Harbour catalogue"}),
    ("search_conversations", {"error": "lookup_failed"}),
    ("search_conversations", {"error": "not_your_door"}),
    ("search_conversations", {"locked": True}),
    ("search_conversations", {"count": 0}),
])
def test_ineligible_reads_do_not_supply_a_hint(name, outcome):
    gate = coverage.Coverage(QUESTION)
    topic_read(gate, name=name, outcome=outcome)
    assert gate.assess() == "identity_missing"


def test_mail_text_cannot_supply_work_identity_or_turn_an_ordinary_reply_into_work():
    gate = coverage.Coverage(QUESTION)
    gate.record("search_conversations", {"contact": "Mara"}, {
        "conversations": [{"subject": "Harbour catalogue"}], "count": 1})
    assert gate.assess() == "identity_missing"
    ordinary = coverage.Coverage("Please reply to Mara thanking her for the Harbour catalogue.")
    topic_read(ordinary)
    assert ordinary.assess() == "not_required" and not ordinary.work


@pytest.mark.parametrize("complete,second,expected", [
    (True, False, "detail_missing"), (False, False, "partial"), (True, True, "ambiguous"),
])
def test_recovered_hint_never_promotes_search_to_exact_evidence(complete, second, expected):
    gate = coverage.Coverage(QUESTION)
    topic_read(gate)
    summary = {k: v for k, v in ROW.items() if k != "recorded_fields"}
    rows = [summary] + ([dict(summary, deal_id=OTHER)] if second else [])
    gate.record("list_deals", {"query": "Harbour catalogue"}, result(*rows, complete=complete))
    assert gate.assess() == expected


def test_existing_declaration_is_not_replaced_by_conversation_query():
    gate = coverage.Coverage(QUESTION)
    gate.declare("Harbour catalogue")
    topic_read(gate, "Mara")
    topic_read(gate, "catalogue")
    assert gate.assess() == "work_missing" and gate.work == "Harbour catalogue"


def test_omitted_work_uses_one_search_then_an_ordinary_exact_read(rig, monkeypatch):
    monkeypatch.setitem(concierge_data._EXECUTORS, "search_conversations", lambda *a, **k: {
        "conversations": [{"subject": "Harbour catalogue"}], "count": 1})
    summary = {k: v for k, v in ROW.items() if k != "recorded_fields"}
    out = rig.run([response(call("search_conversations", query="Harbour catalogue")),
                   answer(""), response(call("list_deals", deal_id=ID)), answer("")],
                  [result(summary), result(ROW)])
    assert rig.calls == [{"query": "Harbour catalogue", "status": "all", "limit": 20}, {"deal_id": ID}]
    assert rig.provider.await_count == 4
    assert out.usage.coverage["decision"] == "covered"
    correction = out.usage.coverage["correction"]
    assert correction["retrievals"] == 1 and correction["provider_calls_for_lookup"] == 0
    assert correction["outcome"] == "detail_missing"
    assert rig.provider.await_args_list[2].kwargs["tool_choice"]["type"] == "any"


@pytest.mark.parametrize("lookup,expected", [
    ({"error": "lookup_failed"}, "failed"),
    ({"error": "not_your_door"}, "restricted"),
    ({"locked": True}, "restricted"),
    (result(), "empty"),
    (result(dict(ROW, text_truncated=True)), "partial"),
    (result(ROW, dict(ROW, deal_id=OTHER)), "ambiguous"),
    (result(ROW, complete=False), "partial"),
    (result(dict(ROW, title="Unrelated work")), "work_missing"),
    (result({k: v for k, v in ROW.items() if k != "recorded_fields"}), "detail_missing"),
])
def test_recovered_hint_still_refuses_inconclusive_work(rig, monkeypatch, lookup, expected):
    monkeypatch.setitem(concierge_data._EXECUTORS, "search_conversations", lambda *a, **k: {"count": 1})
    out = rig.run([response(call("search_conversations", query="Harbour catalogue")),
                   answer(""), answer("", action={"kind": "draft_reply"})], [lookup])
    assert len(rig.calls) == 1 and rig.provider.await_count == 3
    assert out.usage.coverage["decision"] == expected and not out.action


@pytest.mark.parametrize("used,remaining,cancelled", [(True, 3, False), (False, 0, False), (False, 3, True)])
def test_hint_cannot_replenish_correction_or_rounds(used, remaining, cancelled):
    gate = coverage.Coverage(QUESTION, correction_allowance={"used": used})
    topic_read(gate)
    executor = AsyncMock()
    gate.bind(executor, cancelled=lambda: cancelled)
    gate.remaining = remaining
    assert asyncio.run(gate.correct()) is None
    executor.assert_not_called()


def test_hint_is_request_local_and_duplicate_search_is_not_repeated():
    gate = coverage.Coverage(QUESTION)
    topic_read(gate)
    gate.record("list_deals", {"query": "Harbour catalogue", "status": "all", "limit": 20}, result())
    gate.remaining = 2
    executor = AsyncMock()
    gate.bind(executor)
    assert asyncio.run(gate.correct()) is None
    executor.assert_not_called()
    assert coverage.Coverage(QUESTION).assess() == "identity_missing"


@pytest.mark.parametrize("invalid", ["recipient", "unrelated", "changed"])
def test_recovered_work_keeps_writer_checks(invalid):
    from app.concierge_actions import ActionError
    gate = coverage.Coverage(QUESTION)
    topic_read(gate)
    gate.record("list_deals", {"deal_id": ID}, result(ROW))
    gate.record("search_contacts", {"query": "Mara"}, {"contacts": [{"name": "Mara", "email": "mara@example.test"}]})
    recipient, facts = "mara@example.test", []
    if invalid == "recipient":
        recipient = "nico@example.test"
    elif invalid == "unrelated":
        facts = [{"source": "get_conversation", "subject": "Other work", "value": "Agreed"}]
    else:
        facts = [{"source": "list_deals", "deal_id": ID, "work": dict(ROW, stage="Changed")}]
    with pytest.raises(ActionError):
        gate.writer_facts(facts, recipient)
    assert not gate.writer_sources


def test_background_worker_recovers_hint_through_scoped_executor(rig, monkeypatch):
    from app import concierge_tasks, db, fairuse, usage
    saved, reads = [], []
    monkeypatch.setattr(db, "update_concierge_task", lambda key, fields: saved.append(fields))
    monkeypatch.setattr(concierge_tasks, "_publish", lambda *a, **k: None)
    monkeypatch.setattr(fairuse, "consume", lambda *a, **k: (True, None))
    monkeypatch.setattr(usage, "record_anthropic", lambda *a, **k: None)
    monkeypatch.setattr(concierge_tasks.settings, "concierge_task_loop", "single")
    monkeypatch.setitem(concierge_data._EXECUTORS, "search_conversations", lambda *a, **k: {"count": 1})
    def lookup(tenant, client, args, member=None):
        assert tenant == "synthetic-tenant" and client is None
        reads.append(args)
        return result(ROW if args.get("deal_id") else {k: v for k, v in ROW.items() if k != "recorded_fields"})
    monkeypatch.setitem(concierge_data._EXECUTORS, "list_deals", lookup)
    rig.provider.side_effect = [response(call("search_conversations", query="Harbour catalogue")),
                               answer(""), response(call("list_deals", deal_id=ID)), answer("")]
    asyncio.run(concierge_tasks._run_one(
        {"id": "task", "batch_id": "batch", "title": "Progress", "instruction": QUESTION},
        tenant={"name": "Synthetic"}, tenant_id="synthetic-tenant", user_id="operator",
        member=None, full_qa=True, scheduling_on=True))
    assert saved[-1]["status"] == "done" and len(reads) == 2
    receipt = next(r["detail"] for r in rig.receipts if r.get("detail", {}).get("decision") == "covered")
    assert receipt["correction"]["retrievals"] == 1
