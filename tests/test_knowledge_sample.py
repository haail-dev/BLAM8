"""Knowledge readiness follows a typical enquiry, the saved facts and the owner's approval."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

import app
from app import knowledge_sample
from tests.knowledge_review_fixture import review_store


def knowledge(*contents):
    return {"sources": [{"source": str(i), "content": value} for i, value in enumerate(contents)],
            "reviews": []}


def test_approved_reply_expires_when_business_facts_or_voice_change():
    cfg = {"tone": "Warm"}
    facts = knowledge("Four hours for £750", "Eight hours for £1,200")
    approved = {"version": knowledge_sample.version(cfg, facts), "approved": True}
    cfg["onboarding_state"] = {"knowledge_sample": approved}
    facts["sources"].reverse()
    assert knowledge_sample.current(cfg, facts) == approved
    assert not knowledge_sample.current(dict(cfg, tone="Formal"), facts)
    facts["sources"][0]["content"] = "Eight hours by individual quote"
    assert not knowledge_sample.current(cfg, facts)


def test_mailbox_notes_and_pending_reviews_cannot_qualify():
    facts = knowledge("Private fact")
    facts["sources"][0]["mailbox_id"] = "other-inbox"
    assert not knowledge_sample.can_test(facts)
    facts["sources"].extend(knowledge("Public fact")["sources"])
    assert knowledge_sample.can_test(facts)
    facts["reviews"].append({"state": "pending"})
    assert not knowledge_sample.can_test(facts)


@pytest.fixture
def services(monkeypatch):
    def install(question="", outcome="ok", missing=""):
        response = SimpleNamespace(model="test", usage={}, content=[SimpleNamespace(type="text", text=json.dumps({
            "subject": "Wedding photography availability", "enquiry": "Do you offer wedding photography?", "question": question}))])
        planner = AsyncMock(return_value=response)
        reader = AsyncMock(return_value=SimpleNamespace(outcome=outcome))
        writer = AsyncMock(return_value=SimpleNamespace(model="test", usage={}, deferred=bool(missing),
            blocked="", missing=missing, text="I offer four hours for £750."))
        for name, value in {
            "agent": SimpleNamespace(draft_reply=writer, escalation_match=lambda *a: None), "concierge": SimpleNamespace(client=Mock()),
            "knowledge": SimpleNamespace(retrieve=reader, render_for_prompt=Mock(return_value="Approved facts")),
            "llm": SimpleNamespace(create=planner), "usage": SimpleNamespace(record_anthropic=Mock())
        }.items():
            monkeypatch.setattr(app, name, value, raising=False)
        return planner, reader, writer
    return install


def test_empty_knowledge_shows_only_the_customer_enquiry(services):
    question = "How do you price a half day?"
    _, reader, writer = services(question)
    sample = asyncio.run(knowledge_sample.prepare("tenant", {}, knowledge(), ""))
    assert "question" not in sample
    assert sample["enquiry"] and not sample["approved"] and not sample["reply"]
    assert sample["subject"] == "Wedding photography availability"
    reader.assert_not_awaited()
    writer.assert_not_awaited()


def test_rehearsal_reuses_enquiry_and_drafts_using_approved_context(services):
    planner, reader, writer = services()
    facts = knowledge("Four hours for £750")
    facts["sources"].append({"source":"private", "mailbox_id":"mailbox", "content":"PRIVATE"})
    enquiry = "What does half a day cost?"
    sample = asyncio.run(knowledge_sample.prepare("tenant", {"industry":"Photographer"}, facts, enquiry))
    assert sample["enquiry"] == enquiry and sample["reply"] == "I offer four hours for £750."
    assert not sample.get("question") and not sample["approved"] and sample["id"]
    planner.assert_not_awaited()
    reader.assert_awaited_once_with("tenant", sample["subject"] + "\n" + enquiry, whole_if_small=True)
    assert writer.await_args.args[1]["body"] == enquiry
    assert writer.await_args.args[1]["subject"] == sample["subject"]
    assert writer.await_args.kwargs == dict(knowledge="Approved facts", tenant_id="tenant",
                                           log_operation="concierge_onboard")


def test_native_draft_deferral_shows_the_reason(services):
    services(missing="Whether travel is included")
    sample = asyncio.run(knowledge_sample.prepare("tenant", {}, knowledge("We photograph weddings"), ""))
    assert "travel" in sample["hold_reason"] and not sample["reply"]


def test_truncated_notes_get_full_retrieval_even_when_planner_sees_gap(services):
    _, reader, writer = services(question="How much is a half day?")
    sample = asyncio.run(knowledge_sample.prepare("tenant", {}, knowledge("A"*2001), ""))
    reader.assert_awaited_once()
    writer.assert_awaited_once()
    assert sample["reply"] and not sample.get("question")


def test_retrieval_outage_cannot_produce_approval_candidate(services):
    _, _, writer = services(outcome="failed")
    with pytest.raises(HTTPException, match="could not be checked"):
        asyncio.run(knowledge_sample.prepare("tenant", {}, knowledge("Our prices vary"), ""))
    writer.assert_not_awaited()

def test_owner_can_only_advance_with_current_approved_reply(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import onboarding, onboarding_routes, onboarding_state, setup_handoff
    from app.auth import TenantCtx, require_tenant
    from app.security import require_csrf

    web = FastAPI()
    web.include_router(onboarding.router)
    ctx = TenantCtx(tenant_id="sample-tenant", client=None)
    web.dependency_overrides[require_tenant] = lambda: ctx
    web.dependency_overrides[require_csrf] = lambda: None
    client = TestClient(web, follow_redirects=False)
    facts = knowledge("Four hours for £750")
    cfg = {"agent_name":"Owner", "sign_off":"Thanks", "tone":"Warm"}
    cfg["onboarding_state"] = {"version": 1, "revision": 0, "guide": {"final_knowledge": True, "status": "finished"}}
    saved_flags = []
    completed = []
    monkeypatch.setattr(onboarding_routes, "require_manager", lambda acting: None)
    monkeypatch.setattr(onboarding.db, "get_tenant_config", lambda *args, **kwargs: cfg)
    monkeypatch.setattr(knowledge_sample.knowledge_review, "load", lambda tenant: facts)
    monkeypatch.setattr(onboarding.fairuse, "onboarding_allowed", lambda *args, **kwargs: True)
    monkeypatch.setattr(onboarding.db, "upsert_tenant_config", lambda tenant, data, **kw: saved_flags.append(data))
    monkeypatch.setattr(onboarding.db, "set_onboarded", lambda tenant, **kw: completed.append(tenant))
    monkeypatch.setattr(setup_handoff, "load_steps", lambda *a, **kw: [])
    monkeypatch.setattr(setup_handoff, "first_open", lambda steps: None)

    async def preview(tenant, cfg, knowledge, enquiry):
        assert tenant == ctx.tenant_id and enquiry == "How much for a half day?"
        return dict(id="preview", enquiry=enquiry, approved=False, question="", reply="Four hours is £750.",
                    version=knowledge_sample.version(cfg, knowledge))
    monkeypatch.setattr(knowledge_sample, "prepare", preview)
    monkeypatch.setattr(onboarding_state, "save", lambda acting, before, after: cfg.update(onboarding_state=after))

    def post(operation, **data):
        response = client.post("/onboarding/knowledge/sample", data=dict(operation=operation, **data))
        assert response.status_code == 303
        return response.headers["location"]

    assert "err=" in post("approve")
    assert "err=" in onboarding._finish(ctx).headers["location"]
    assert post("try", enquiry="How much for a half day?") == "/onboarding/knowledge"
    assert "err=" in post("approve", sample_id="stale")
    assert "err=" in onboarding._finish(ctx).headers["location"]
    facts["reviews"].append({"state":"pending"})
    assert "err=" in post("approve", sample_id="preview")
    facts["reviews"].clear()
    assert post("approve", sample_id="preview") == "/onboarding/knowledge"
    assert not saved_flags and not completed
    assert onboarding._finish(ctx).headers["location"] == "/app/"
    assert completed == [ctx.tenant_id] and saved_flags == [{"draft_hold": True}]
    facts["sources"][0]["content"] = "Four hours for £800"
    assert "err=" in onboarding._finish(ctx).headers["location"]
    assert "err=" in post("approve", sample_id="preview")


def test_arrival_reuses_the_enquiry_after_notes_change(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import onboarding, onboarding_routes, onboarding_state
    from app.auth import TenantCtx, require_tenant
    from app.security import require_csrf

    web = FastAPI()
    web.include_router(onboarding.router)
    ctx = TenantCtx(tenant_id='arrival', client=None)
    web.dependency_overrides[require_tenant] = lambda: ctx
    web.dependency_overrides[require_csrf] = lambda: None
    monkeypatch.setattr(onboarding_routes, 'require_manager', lambda acting: None)
    monkeypatch.setitem(onboarding.templates.env.globals, 'csrf_token', lambda _: 'test')
    facts = knowledge()
    cfg = {'business_brief': 'Wedding photography'}
    monkeypatch.setattr(onboarding.db, 'get_tenant_config', lambda *a, **kw: cfg)
    monkeypatch.setattr(knowledge_sample.knowledge_review, 'load', lambda _: facts)
    monkeypatch.setattr(onboarding_state, 'save', lambda ctx, before, after: cfg.update(onboarding_state=after))
    monkeypatch.setattr(onboarding.fairuse, 'onboarding_allowed', lambda *a, **kw: True)
    enquiries = []

    async def prepare(tenant, cfg, facts, enquiry):
        enquiries.append(enquiry)
        return dict(id='example', version=knowledge_sample.version(cfg, facts), subject='Half-day coverage',
                    enquiry=enquiry or 'Hi,\n\nDo you offer half-day coverage?', approved=False,
                    question='' if facts['sources'] else 'What are your coverage options?',
                    reply='We offer four hours.' if facts['sources'] else '')

    monkeypatch.setattr(knowledge_sample, 'prepare', prepare)
    client = TestClient(web)
    def arrive():
        response = client.post('/onboarding/knowledge/sample', data={'operation': 'ensure'})
        assert response.status_code == 200
        return response.text

    first = arrive()
    assert 'Half-day coverage' in first and 'What are your coverage options?' not in first and 'Awaiting your knowledge' in first
    assert 'data-sample-action' not in first and arrive() == first
    facts['sources'] = knowledge('Half days are four hours.')['sources']
    facts['reviews'].append({'state': 'pending'})
    assert 'data-sample-action' not in arrive()
    facts['reviews'].clear()
    assert 'Approve this reply' in arrive()
    assert enquiries == ['', 'Hi,\n\nDo you offer half-day coverage?']

def test_answer_stays_with_the_same_enquiry_and_grounds_native_reply(services):
    _, _, writer = services()
    enquiry = 'How much does a half day cost?'
    question = 'What is your half-day rate?'
    cfg = {'goals': 'Handle bookings', 'onboarding_state': {'knowledge_sample': {
        'enquiry': enquiry, 'subject': 'Half-day cover', 'question': question}}}
    result = asyncio.run(knowledge_sample.prepare('tenant', cfg, knowledge(question + '\nFour hours for £750'), enquiry))
    assert result['subject'] == 'Half-day cover' and result['enquiry'] == enquiry
    assert 'owner_question' not in result and 'owner_answer' not in result
    assert result['reply'] and 'goals' not in writer.await_args.args[0]


def test_suggested_setup_facts_use_explicit_values_and_preserve_scope():
    cfg = {'business_brief': 'We photograph weddings.', 'goals': 'Manage bookings',
           'onboarding_state': {'answers': {'private': {'state': 'deferred', 'value': 'Private'} }}}
    notes = knowledge_sample.setup_notes(cfg, {'service_types': [{'name': 'Half day', 'price': 750}]},
        {'bank_account_number': 'PRIVATE', 'extras': {'packages': [{'name': 'Portraits',
         'quantity': 2, 'unit': 'session', 'price': 150}]}})
    assert notes == [('What we do', 'We photograph weddings.'), ('Half day', 'Half day costs £750.'),
                     ('Portraits', 'Portraits includes 2 sessions for £150.')]

def test_short_answer_enters_review_attached_to_its_question(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import knowledge_review, onboarding
    from app.auth import TenantCtx, require_tenant
    from app.security import require_csrf

    web = FastAPI()
    web.include_router(onboarding.router)
    web.dependency_overrides[require_tenant] = lambda: TenantCtx("owner-test", None)
    web.dependency_overrides[require_csrf] = lambda: None
    facts, cfg = knowledge(), {}
    question = "What do you charge for four hours?"
    cfg["onboarding_state"] = {"knowledge_sample": {"id": "practice", "question": question,
        "version": knowledge_sample.version(cfg, facts)}}
    monkeypatch.setattr(onboarding.db, "get_tenant_config", lambda *a, **kw: cfg)
    monkeypatch.setattr(knowledge_review, "load", lambda *a: facts)
    monkeypatch.setattr(onboarding.kb, "is_configured", lambda: True)
    stage = Mock(return_value={"id":"review"})
    monkeypatch.setattr(knowledge_review, "stage", stage)
    response = TestClient(web, follow_redirects=False).post("/onboarding/knowledge/text",
        data={"answer_to":"practice", "content":"£750", "label":"Ignored"})
    assert response.headers["location"] == "/onboarding/knowledge/review/review"
    stage.assert_called_once_with("owner-test", [{"label":question, "content":question + "\n£750"}])


def test_setup_suggestions_stage_once_and_respect_review_decisions(monkeypatch, review_store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import onboarding, onboarding_routes
    from app.auth import TenantCtx, require_tenant
    from app.security import require_csrf

    web = FastAPI()
    web.include_router(onboarding.router)
    web.dependency_overrides[require_tenant] = lambda: TenantCtx('test-business', None)
    web.dependency_overrides[require_csrf] = lambda: None
    monkeypatch.setattr(onboarding_routes, 'require_manager', lambda ctx: None)
    diary = dict(status='confirmed', id='a', label='Visits', takes_bookings=True, requirements=['Access instructions'])
    cfg = dict(business_brief='We visit customers.', onboarding_state=dict(diaries={'a': diary}, answers={}))
    schedule = {'service_types': [dict(name='Home visit', minutes=60, price=50)]}
    invoices = {'payment_terms': 'Default terms', 'bank_account_number': 'Private'}
    monkeypatch.setattr(onboarding.db, 'get_tenant_config', lambda *a, **kw: cfg)
    monkeypatch.setattr(onboarding.db, 'get_scheduling_config', lambda *a, **kw: schedule)
    monkeypatch.setattr(onboarding.db, 'get_invoice_settings', lambda *a, **kw: invoices)
    def suggestions():
        return knowledge_sample.setup_suggestions(cfg, schedule, invoices, review_store.load('test-business'))
    entries = suggestions()
    assert [e['label'] for e in entries] == ['What we do', 'Visits booking details', 'Home visit']
    assert entries[-1]['content'] == 'Home visit lasts 60 minutes. Home visit costs £50.'
    client = TestClient(web, follow_redirects=False)
    version = knowledge_sample.knowledge_review.fingerprint(entries)
    def post(token):
        return client.post('/onboarding/knowledge/setup-notes', data={'version': token})
    assert post('stale').status_code == 303 and not review_store.rows
    assert post(version).headers['location'].startswith('/onboarding/knowledge#review-')
    assert post(version).status_code == 303
    assert len(review_store.rows) == 1 and not review_store.sources and not suggestions()
    row = review_store.rows[0]
    row['state'] = 'saved'
    row['payload']['entries'][0]['content'] = 'Edited by owner'
    assert not suggestions()
    row['state'] = 'discarded'
    assert not suggestions()
    schedule['service_types'][0]['price'] = 65
    assert [e['label'] for e in suggestions()] == ['Home visit']

    # A changed fact is a new suggestion. Both panels submit to this same route.
    kr = knowledge_sample.knowledge_review
    token = kr.fingerprint(suggestions())
    post_data = dict(version=token, operation='submit_notes', title_0='My visit', text_0='My visit lasts 45 minutes.')
    response = client.post('/onboarding/knowledge/setup-notes', data=post_data)
    assert 'err=' in response.headers['location'] and len(review_store.rows) == 1
    schedule['service_types'].append(dict(name='Walkthrough', minutes=20, price=10))
    post_data.update(version=kr.fingerprint(suggestions()), decision_0='keep', decision_1='discard')
    plans = []

    async def apply(tenant, stored, context, form, *, reviewer):
        notes, payload = kr.plan(context, stored, form)
        plans.append((notes, payload))
        target = next(r for r in review_store.rows if r['id'] == stored['id'])
        target.update(state='saved', payload=payload)
        return len(notes)

    monkeypatch.setattr(kr, 'admit', apply)
    response = client.post('/onboarding/knowledge/setup-notes', data=post_data)
    assert response.headers['location'] == '/onboarding/knowledge'
    notes, payload = plans[0]
    assert [n['content'].split('\n\n')[0] for n in notes] == ['My visit lasts 45 minutes.']
    assert [n['decision'] for n in payload['entries']] == ['keep', 'discard']
    assert payload['entries'][0]['label'] == 'My visit'
    assert not suggestions()
    client.post('/onboarding/knowledge/setup-notes', data=post_data)
    assert len(plans) == 1 and len(review_store.rows) == 2
