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


def ready_config(facts, cfg=None):
    cfg = dict(cfg or {})
    state = dict(cfg.get('onboarding_state') or {})
    question = 'What is included?'
    source = facts['sources'][0]
    fingerprint = knowledge_sample.knowledge_review.fingerprint
    state['knowledge_scope'] = dict(subjects=[question],
        evidence={fingerprint(question.casefold()): fingerprint(source['source'], source['content'])})
    return dict(cfg, onboarding_state=state)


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
    sample = asyncio.run(knowledge_sample.prepare("tenant", ready_config(facts, {"industry":"Photographer"}), facts, enquiry))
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
    sample = asyncio.run(knowledge_sample.prepare("tenant", ready_config(knowledge("We photograph weddings")), knowledge("We photograph weddings"), ""))
    assert "travel" in sample["hold_reason"] and not sample["reply"]


def test_truncated_notes_get_full_retrieval_even_when_planner_sees_gap(services):
    _, reader, writer = services(question="How much is a half day?")
    sample = asyncio.run(knowledge_sample.prepare("tenant", ready_config(knowledge("A"*2001)), knowledge("A"*2001), ""))
    reader.assert_awaited_once()
    writer.assert_awaited_once()
    assert sample["reply"] and not sample.get("question")


def test_retrieval_outage_cannot_produce_approval_candidate(services):
    _, _, writer = services(outcome="failed")
    with pytest.raises(HTTPException, match="could not be checked"):
        asyncio.run(knowledge_sample.prepare("tenant", ready_config(knowledge("Our prices vary")), knowledge("Our prices vary"), ""))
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
    cfg = ready_config(facts, cfg)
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
    facts = knowledge(question + '\nFour hours for £750')
    result = asyncio.run(knowledge_sample.prepare('tenant', ready_config(facts, cfg), facts, enquiry))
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

    # Each accepted card writes its own decision; other proposals remain optional.
    kr = knowledge_sample.knowledge_review
    schedule['service_types'].append(dict(name='Walkthrough', minutes=20, price=10))
    chosen, ignored = suggestions()
    post_data = dict(fact=chosen['provenance'][0]['setup_fact'], title='My visit', content='My visit lasts 45 minutes.')
    plans = []

    async def apply(tenant, stored, context, form, *, reviewer):
        notes, payload = kr.plan(context, stored, form)
        plans.append((notes, payload))
        target = next(r for r in review_store.rows if r['id'] == stored['id'])
        target.update(state='saved', payload=payload)
        return len(notes)

    monkeypatch.setattr(kr, 'admit', apply)
    accept = lambda: client.post('/onboarding/knowledge/setup-note', data=post_data)
    assert accept().headers['location'] == '/onboarding/knowledge'
    notes, payload = plans[0]
    assert [n['content'].split('\n\n')[0] for n in notes] == ['My visit lasts 45 minutes.']
    assert [n['decision'] for n in payload['entries']] == ['keep']
    assert payload['entries'][0]['label'] == 'My visit'
    assert suggestions() == [ignored]
    accept()
    assert len(plans) == 1 and len(review_store.rows) == 2


def test_subjects_follow_intent_and_target_public_site_gaps():
    from app import knowledge_collection as collection, kb_website
    cfg = {'goals': 'Answer emails about returns and delivery',
           'onboarding_state': {'guide': {'decisions': {'choice.diary': 'deferred', 'orientation.money': 'off'}}}}
    facts = knowledge('We have been trading since 1992.')
    plan = collection.subject_plan(cfg, facts)
    assert not plan['clarify'] and not plan['ready']
    assert [item['question'] for item in plan['items']] == ['returns', 'delivery']
    owner = cfg['onboarding_state'].setdefault('knowledge_scope', {})
    returns = {'source': 'Returns', 'content': 'Return unopened items within 21 days.'}
    facts['sources'].append(returns)
    facts['sources'].append(dict(source='Private', content='A private answer.', mailbox_id='other'))
    plan = collection.subject_plan(cfg, facts)
    assert {n['label'] for n in plan['notes']} == {'0', 'Returns'}
    owner['evidence'] = {plan['items'][0]['key']: plan['notes'][1]['id']}
    context = collection.context_for(cfg, {**facts, 'brief': ''})
    assert context['priority_subjects'] == ['delivery']
    html = '<a href="/history">History</a><a href="/delivery">Delivery times</a>'
    assert kb_website.discover_links('https://example.test', html, context)[0].endswith('/delivery')
    assert not collection.subject_plan(cfg, facts)['ready']
    delivery = {'source':'Shipping policy', 'content':'Orders reach customers within two days.'}
    facts['sources'].append(delivery)
    owner['evidence'][plan['items'][1]['key']] = knowledge_sample.knowledge_review.fingerprint(delivery['source'], delivery['content'])
    assert collection.subject_plan(cfg, facts)['ready']
    returns['content'] = 'Returns need advance agreement.'
    assert not collection.subject_plan(cfg, facts)['ready']


def test_confirmed_booking_and_money_scope_override_generic_goals():
    from app.knowledge_collection import subject_plan
    cfg = {'goals': 'Manage bookings, Follow up quotes', 'onboarding_state': {
        'guide': {'decisions': {'choice.diary': 'needed', 'orientation.money': 'deferred'}},
        'diaries': {'one': {'status':'confirmed','takes_bookings':True,'label':'Site visit'}}}}
    facts = knowledge('The business owner arranges and confirms booking times.')
    facts['reviews'].append({'state':'saved','payload':{'origin':'Onboarding setup','entries':[{
        'admitted_source':'0','label':'Booking times','provenance':[{
        'setup_fact':knowledge_sample.knowledge_review.fingerprint('Booking times',facts['sources'][0]['content'])}]}]}})
    plan = subject_plan(cfg, facts)
    assert not plan['clarify'] and not plan['ready']
    assert len(plan['items']) == 2 and 'Site visit' in plan['items'][0]['question']
    assert plan['items'][1]['evidence'] == 'Booking times'
    cfg['onboarding_state']['guide']['decisions'] = {'choice.diary':'off','orientation.money':'needed'}
    cfg['onboarding_state']['money_assistance'] = {'mode':'review','documents':['quotes','invoices']}
    plan = subject_plan(cfg, facts)
    assert [i['search'] for i in plan['items']] == ['quote estimate follow up expiry validity','invoices payments deposits terms']
    assert not plan['ready']
    assert subject_plan({'goals':'Answer enquiries'}, facts)['clarify']


def test_owner_sets_scope_and_links_current_evidence(monkeypatch, review_store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import knowledge_collection, onboarding, onboarding_routes, onboarding_state
    from app.auth import TenantCtx, require_tenant
    from app.security import require_csrf
    web = FastAPI()
    web.include_router(onboarding.router)
    web.dependency_overrides[require_tenant] = lambda: TenantCtx('scope-test', None)
    web.dependency_overrides[require_csrf] = lambda: None
    monkeypatch.setattr(onboarding_routes,'require_manager',lambda ctx: None)
    cfg = {'goals':'Answer enquiries'}
    monkeypatch.setattr(onboarding.db,'get_tenant_config',lambda *args, **kwargs: cfg)
    monkeypatch.setattr(onboarding_state,'save',lambda ctx,before,after: cfg.update(onboarding_state=after))
    review_store.sources.append({'source':'Delivery','mailbox_id':None,'content':'Orders arrive within three days.'})
    client = TestClient(web,follow_redirects=False)
    def plan():
        return knowledge_collection.subject_plan(cfg, review_store.load('scope-test'))
    def post(**data):
        return client.post('/onboarding/knowledge/scope',data=data).headers['location']
    token = plan()['token']
    assert post(token=token,subjects='Delivery times') == '/onboarding/knowledge'
    assert 'err=' in post(token=token, subjects='Wrong subject')
    current = plan()
    assert 'err=' in post(token=current['token'],subject=current['items'][0]['key'],source='foreign')
    assert post(token=current['token'],subject=current['items'][0]['key'],source=current['notes'][0]['id']) == '/onboarding/knowledge'
    assert plan()['ready']


def test_chat_answer_covers_only_selected_subject_and_accepts_once(monkeypatch, review_store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import knowledge_collection, knowledge_review, onboarding, onboarding_routes
    from app.auth import TenantCtx, require_tenant
    from app.security import require_csrf

    web = FastAPI()
    web.include_router(onboarding.router)
    web.dependency_overrides[require_tenant] = lambda: TenantCtx('subject-test', None)
    web.dependency_overrides[require_csrf] = lambda: None
    monkeypatch.setattr(onboarding_routes, 'require_manager', lambda ctx: None)
    monkeypatch.setattr(onboarding.kb, 'is_configured', lambda: True)
    cfg = {'goals': 'Answer emails about returns and delivery'}
    monkeypatch.setattr(onboarding.db, 'get_tenant_config', lambda *args, **kwargs: cfg)

    async def admit(tenant, row, context, form, *, reviewer):
        notes, payload = knowledge_review.plan(context, row, form)
        review_store.rows[0].update(state='saved', payload=payload)
        for note in notes:
            review_store.sources.append(dict(source=note['label'], content=note['content'], mailbox_id=None))

    monkeypatch.setattr(knowledge_review, 'admit', admit)
    def items():
        return knowledge_collection.subject_plan(cfg, review_store.load('subject-test'))['items']

    client = TestClient(web, follow_redirects=False)
    picked = next(item for item in items() if 'delivery' in item['question'].lower())
    data = dict(subject=picked['key'], title='Delivery days', content='We deliver on Saturdays.')
    route = '/onboarding/knowledge/subject-answer'
    assert client.post(route, data=data).headers['location'] == '/onboarding/knowledge'
    assert [item['key'] for item in items() if item['evidence']] == [picked['key']]
    assert client.post(route, data=data).headers['location'] == '/onboarding/knowledge'
    assert 'err=' in client.post(route, data=dict(data, subject='stale')).headers['location']
    assert len(review_store.rows) == len(review_store.sources) == 1
