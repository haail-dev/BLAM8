"""Guide caller -> real proposal -> HTTP -> disposable SQL, no model network."""
from copy import deepcopy
import json
from types import SimpleNamespace
import pytest
from app import guided_setup, guided_setup_routes as routes, concierge, concierge_routes, db, llm, usage
from app import setup_catalogue, setup_card_routes, onboarding_state
from app.auth import TenantCtx
from tests.test_agnostic_onboarding import cluster, database, journey, REAL_MANAGER


def seed_reviewed_voice(j):
    for field in ('agent_name','tone','sign_off'):
        j.execute('alter table tenant_config add column if not exists '+field+' text')
    j.execute('update tenant_config set agent_name=%s,tone=%s,sign_off=%s where tenant_id=%s',
              'Office team','Professional','Regards',j.tenant)


@pytest.fixture
def guide_journey(journey, monkeypatch):
    j=journey
    j.execute((__import__('pathlib').Path(__file__).resolve().parents[1]/'db/migrations/20261023_guided_setup.sql').read_text())
    j.execute((__import__('pathlib').Path(__file__).resolve().parents[1]/'db/migrations/20261130172502_setup_field_suggestions.sql').read_text())
    monkeypatch.setattr(routes,'require_manager',lambda ctx:None)
    monkeypatch.setattr(db,'get_tenant',lambda *a,**k:{'name':'Example business'})
    monkeypatch.setattr(db,'active_modules',lambda *a,**k:{'scheduling','crm'})
    monkeypatch.setattr(db,'list_mailboxes',lambda *a,**k:[])
    monkeypatch.setattr(db,'list_knowledge_sources',lambda *a,**k:[])
    monkeypatch.setattr(db,'knowledge_source_texts',lambda *a,**k:[])
    monkeypatch.setattr(db,'crm_list_field_definitions',lambda *a,**k:[])
    monkeypatch.setattr(usage,'record_anthropic',lambda *a,**k:None)
    monkeypatch.setattr(usage,'record_provider',lambda *a,**k:None,raising=False)
    # Permission is tested separately; SQL and card validation stay real.
    j.ctx=TenantCtx(j.tenant,j.rpc,'owner')
    def action(op,choice=None,expected=200,**extra):
        g=j.state().get('guide') or {}
        body=dict(revision=j.state()['revision'],stop=g.get('current','intro'),operation=op,**extra)
        if choice:body['choice']=choice
        response=j.http.post('/app/setup/guide/action',json=body)
        assert response.status_code==expected,response.text
        return response
    def move(stop):
        # Fixture setup only: seed a supported stop through the real metadata
        # RPC. Navigation semantics are separately driven through HTTP below.
        context=onboarding_state.load(j.ctx);state=deepcopy(context['state'])
        state['capabilities']={k:'needed' for k in guided_setup.contract.CAPABILITIES}
        assert stop in {s['id'] for s in guided_setup.steps({**context,'state':state})}
        state['guide']['current']=stop
        onboarding_state.save(j.ctx,context['state'],state)
    def diary(op,expected=200,**extra):
        g=j.state().get('guide') or {}
        response=j.http.post('/app/setup/guide/diary',json=dict(revision=j.state()['revision'],stop=g['current'],operation=op,**extra))
        assert response.status_code==expected,response.text
        return response
    j.guide_action=action;j.move=move;j.diary=diary
    action('start')
    action('relevance','needed')
    return j


def model(monkeypatch, changes, *, facts=None, guide_choice='unanswered', reply='Please clarify this choice.'):
    seen=[]
    answer=concierge.answer_help
    async def diagnosed(*args,**kwargs):
        try:return await answer(*args,**kwargs)
        except Exception as exc:
            seen.append({'synthetic_error':repr(exc)})
            raise
    monkeypatch.setattr(concierge,'answer_help',diagnosed)
    async def create(**kwargs):
        seen.append(kwargs)
        payload=dict(reply=reply,nav='',submit=None,recommend=[],held=[],no_dependants=False,
                     setup_changes=changes,guide_answers=facts or [],guide_choice=guide_choice)
        return SimpleNamespace(content=[SimpleNamespace(type='text',text=json.dumps(payload))],
            usage=SimpleNamespace(input_tokens=11,output_tokens=8),model='synthetic')
    monkeypatch.setattr(llm,'create',create)
    monkeypatch.setattr(concierge,'client',lambda:None)
    return seen


def change(page,revision,patches):
    return [dict(page=page,revision=revision,changes=[dict(op=p.get('op','append'),id=p.get('id',''),
        name=p.get('name','setting'),held=None,fields=[dict(field=k,value=v,source='owner_said',reference='Owner supplied this answer')
        for k,v in p['fields'].items()]) for p in patches])]


def turn(j,text,expected=200,history=()):
    description=j.http.get('/app/setup/guide/state').json()
    response=j.http.post('/app/setup/guide/turn',json=dict(revision=j.state()['revision'],
        stop=j.state()['guide']['current'],question=text,path=description['stop']['href'].split('#')[0],history=list(history)))
    assert response.status_code==expected,response.text
    return response


@pytest.mark.parametrize(('owner_message','choice'), [
    ('No, one customer record per couple is enough.', 'off'),
    ('Yes, each customer can have several separate sites.', 'needed'),
    ('I would like to decide about that later.', 'deferred'),
    ('Can you explain what a related record is?', 'unanswered'),
])
def test_conversational_relevance_updates_the_current_question(guide_journey,monkeypatch,owner_message,choice):
    j=guide_journey
    before=j.http.get('/app/setup/guide/state').json()
    stop=before['stop']
    assert stop['kind']=='relevance'
    seen=model(monkeypatch,[],guide_choice=choice)
    result=turn(j,owner_message).json()
    assert 'guide_choice' in seen[0]['output_config']['format']['schema']['required']
    assert result['guide_advanced'] == (choice!='unanswered')
    assert j.http.get('/app/setup/guide/state').json()['stop']==result['stop']
    if choice=='unanswered':
        assert result['stop']==stop and result['revision']==before['revision']
    else:
        assert j.state()['capabilities'][stop['capability']]==choice
        assert j.state()['guide']['decisions'][stop['id']]==choice
        assert result['stop']['id']!=stop['id']
        assert j.row('scheduling_config',j.tenant) is None


@pytest.mark.parametrize(('choice', 'paused'), [('off', False), ('deferred', True)])
def test_related_records_native_choice_advances_without_settings(guide_journey, choice, paused):
    j = guide_journey
    if paused:
        j.guide_action('pause')
    revision = j.state()['revision']
    path = f'/app/setup/guide/related-records?revision={revision}'
    assert j.http.post(path, data=dict(choice='needed')).status_code == 409
    response = j.http.post(path, data=dict(choice=choice), follow_redirects=False)
    assert response.status_code == 303, response.text
    target = '/app/setup/records#records.information' if paused else '/app/crm/fields'
    assert response.headers['location'].split('?')[0] == target
    state = j.state()
    assert state['capabilities']['related_records'] == choice
    assert state['guide']['current'] == 'relevance.records.information'
    review = state['reviews']['records.relationships']
    assert review['state'] == choice and review['at'] and review['by'] == 'owner'
    assert j.row('scheduling_config', j.tenant) is None
    assert j.http.post(path, data=dict(choice='off')).status_code == 409
    assert j.state() == state


@pytest.mark.parametrize('interrupted', [False, True])
def test_native_record_save_answers_relevance_after_settings_commit(guide_journey, monkeypatch, interrupted):
    from app import dashboard, setup_forms
    from tests.test_setup_forms_database import FORWARD
    j = guide_journey
    j.execute('alter table requirement_instances add column if not exists data jsonb, add column if not exists archived_at timestamptz')
    j.execute(FORWARD.read_text(encoding='utf8'))
    original = j.rpc.rpc
    def form_rpc(name, args):
        if name == 'save_setup_form_checked':
            return SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
        return original(name, args)
    monkeypatch.setattr(j.rpc, 'rpc', form_rpc)
    monkeypatch.setattr(dashboard, '_held_used', lambda *args: None)
    before = j.query('select setup_form_snapshot(%s,%s)', j.tenant, 'dependants')[0]
    revision = j.state()['revision']
    path = '/app/diary/dependants?guide_revision='
    data = dict(settings_snapshot=json.dumps(before), g_label='Site', f_group='0', f_label='Name')
    assert j.http.post(path + str(revision-1), data=data, follow_redirects=False).status_code == 409
    assert not j.query('select id from requirement_groups where tenant_id=%s', j.tenant)
    with monkeypatch.context() as guard:
        if interrupted:
            from fastapi import HTTPException
            def fail_guide_save(*args, **kwargs):
                raise HTTPException(503, 'Simulated guide save failure')
            guard.setattr(routes, 'save', fail_guide_save)
        response = j.http.post(path + str(revision), data=data, follow_redirects=False)
    assert response.status_code == 303, response.text
    if interrupted:
        assert 'guide=retry' in response.headers['location']
        assert j.state()['guide']['current'] == 'relevance.records.relationships'
        response = j.http.post(f'/app/setup/guide/related-records?revision={revision}',
                               data=dict(choice='needed'), follow_redirects=False)
        assert response.status_code == 303, response.text
    assert j.query('select label from requirement_groups where tenant_id=%s', j.tenant, all=True) == [('Site',)]
    assert j.state()['capabilities']['related_records'] == 'needed'
    assert j.state()['guide']['current'] not in ('relevance.records.relationships', 'question.records.relationships')
    assert any(answer['question'] == 'records.relationships' and answer['value'] is True
               for answer in j.state()['answers'].values())


def test_picker_saves_only_selected_types_and_opens_information(guide_journey, monkeypatch):
    from tests.test_setup_forms_database import FORWARD
    j = guide_journey
    j.execute('alter table requirement_instances add column if not exists data jsonb, add column if not exists archived_at timestamptz')
    j.execute(FORWARD.read_text(encoding='utf8'))
    original = j.rpc.rpc
    monkeypatch.setattr(j.rpc, 'rpc', lambda name, args: SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
                        if name == 'save_setup_form_checked' else original(name, args))
    snapshot = j.query('select setup_form_snapshot(%s,%s)', j.tenant, 'dependants')[0]
    path = '/app/setup/guide/record-types?revision=' + str(j.state()['revision'])
    def post(names):
        return j.http.post(path, data=dict(settings_snapshot=json.dumps(snapshot), labels=names), follow_redirects=False)
    for invalid in ([], ['Site', 'site'], ['Site', 'Unit', 'Supplier', 'Planner']):
        assert post(invalid).status_code == 400
    response = post(['Site', 'Unit'])
    assert response.status_code == 303, response.text
    assert response.headers['location'] == '/app/crm/fields'
    context = onboarding_state.load(j.ctx)
    assert [row['label'] for row in sorted(context['groups'], key=lambda row: row['display_order'])] == ['Site', 'Unit']
    assert all(not row['fields'] for row in context['groups'])
    assert context['state']['guide']['current'] == 'relevance.records.information'
    assert post(['Site']).status_code == 409
    j.guide_action('relevance', 'off')
    assert j.state()['guide']['current'] == 'relevance.records.progress'
    j.guide_action('relevance', 'needed')
    progress = j.state()['guide']
    assert progress['stages_first']
    assert progress['current'] == 'crm_settings/stage'


def test_picker_preserves_existing_fields_and_rejects_a_stale_snapshot(guide_journey, monkeypatch):
    from tests.test_setup_forms_database import FORWARD
    j = guide_journey
    j.execute('alter table requirement_instances add column if not exists data jsonb, add column if not exists archived_at timestamptz')
    j.execute(FORWARD.read_text(encoding='utf8'))
    original = j.rpc.rpc
    monkeypatch.setattr(j.rpc, 'rpc', lambda name, args: SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
                        if name == 'save_setup_form_checked' else original(name, args))
    def snapshot():
        return json.dumps(j.query('select setup_form_snapshot(%s,%s)', j.tenant, 'dependants')[0])
    path = '/app/setup/guide/record-types?revision=' + str(j.state()['revision'])
    before = snapshot()
    field = [dict(label='Reference', key='reference', type='text', durability='once')]
    j.execute('insert into requirement_groups(id,tenant_id,label,label_plural,cardinality,fields,display_order) '
              'values(gen_random_uuid(),%s,%s,%s,%s,%s,0)', j.tenant, 'Site', 'Sites', 'one', json.dumps(field))
    response = j.http.post(path, data=dict(settings_snapshot=before, labels=['Unit']), follow_redirects=False)
    assert response.status_code == 409
    response = j.http.post(path, data=dict(settings_snapshot=snapshot(), labels=['Unit']), follow_redirects=False)
    assert response.status_code == 303
    assert j.query('select label,cardinality,fields from requirement_groups where tenant_id=%s order by display_order',
                   j.tenant, all=True) == [('Site', 'one', field), ('Unit', 'many', [])]


def test_picked_record_types_get_separate_field_and_progress_suggestions():
    from app import setup_draft
    state = dict(guide=dict(decisions={'dependants/group': 'applied'}, drafts={'dependants/field': 'reviewed'}))
    stop = dict(kind='decision', page='dependants', id='dependants/field')
    assert not setup_draft.draftable(state, stop)
    assert setup_draft.draftable(state, {**stop, 'id': 'dependants/ladder'})


@pytest.mark.parametrize('choice', ['needed', 'off', 'deferred'])
def test_information_picker_without_related_types(guide_journey, monkeypatch, choice):
    from app import dashboard
    from tests.test_setup_forms_database import FORWARD
    j = guide_journey
    j.execute(FORWARD.read_text(encoding='utf8'))
    monkeypatch.setattr(dashboard, 'require_crm_write', lambda ctx: None)
    original = j.rpc.rpc
    monkeypatch.setattr(j.rpc, 'rpc', lambda name, args: SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
                        if name in ('save_setup_form_checked', 'setup_form_snapshot') else original(name, args))
    j.guide_action('relevance', 'off')
    description = j.http.get('/app/setup/guide/state').json()
    assert description['field_picker']['group'] == ''
    snap = j.query('select setup_form_snapshot(%s,%s)', j.tenant, 'crm_fields')[0]
    body = dict(group='', version='', revision=description['revision'], choice=choice,
                fields={}, settings_snapshot=json.dumps(snap))
    path = '/app/setup/guide/record-fields'
    invalid = j.http.post(path, json={**body, 'choice':'needed', 'fields':{'related':['Code']}})
    assert invalid.status_code == 400
    if choice == 'needed':
        body['fields'] = {'contact':['Phone number'], 'company':['Region'], 'deal':['Reference']}
        duplicate = j.http.post(path, json={**body, 'fields':{'company':['Region'], 'contact':['Code','Code']}})
        assert duplicate.status_code == 400
    response = j.http.post(path, json=body)
    assert response.status_code == 200, response.text
    assert response.json()['href'] == '/app/crm/settings'
    assert j.state()['guide']['current'] == 'relevance.records.progress'
    rows = j.query('select entity,label,required,probe_behaviour from crm_field_definitions where tenant_id=%s order by entity',
                   j.tenant, all=True)
    expected = [('company','Region',False,'passive'), ('contact','Phone number',False,'passive'),
                ('deal','Reference',False,'passive')] if choice == 'needed' else []
    assert rows == expected
    assert j.http.post(path, json=body).status_code == 409


@pytest.mark.parametrize(('record','brief','field'), [
    ('Venue','I photograph weddings at venues and call couples before the day.','Venue address'),
    ('Equipment','We inspect equipment by serial number and call the customer.','Serial number'),
])
def test_scoped_field_inference_and_common_fallback(monkeypatch, record, brief, field):
    import asyncio
    from app import setup_draft
    current = dict(group='saved-id', label=record)
    pack = dict(signals=[], gaps=[], date_sources=[], evidence_revision='1')
    empty = asyncio.run(setup_draft.record_field_options('tenant', pack, dict(group='',label=''), {}))
    assert empty['contact'] == [dict(label='Phone number', origin='common')] and 'related' not in empty
    pack['signals'].append(dict(id='business:business_brief', kind='business', trust='owner_submitted', text=brief))
    async def create(**kwargs):
        inputs = json.loads(kwargs['messages'][0]['content'])
        assert inputs['scopes']['related'] == record and inputs['signals'][0]['text'] == brief
        options = [dict(label=label, scope=scope, signal_id=signal) for scope,label,signal in (
            ('related',field,'business:business_brief'), ('contact','Phone number','business:business_brief'),
            ('contact','Email address','business:business_brief'), ('related','Noise','unknown'),
            ('unselected','Code','business:business_brief'))]
        return SimpleNamespace(model='synthetic', usage={}, content=[SimpleNamespace(type='text', text=json.dumps(dict(options=options)))])
    monkeypatch.setattr(llm, 'create', create)
    monkeypatch.setattr(concierge, 'client', lambda: None)
    monkeypatch.setattr(usage, 'record_anthropic', lambda *args, **kw: None)
    result = asyncio.run(setup_draft.record_field_options('tenant', pack, current, {}))
    assert result['related'] == [dict(label=field, origin='inferred')]
    assert result['contact'] == [dict(label='Phone number', origin='inferred')]


def test_progress_picker_keeps_settings_and_rejects_stale_writes(guide_journey, monkeypatch):
    from tests.test_setup_forms_database import FORWARD
    j = guide_journey
    j.execute(FORWARD.read_text(encoding='utf8'))
    original = j.rpc.rpc
    monkeypatch.setattr(j.rpc, 'rpc', lambda name, args: SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
                        if name == 'setup_form_snapshot' else original(name, args))
    j.move('relevance.records.progress')
    def body(phase, choice, **extra):
        snap = j.query('select setup_form_snapshot(%s,%s)', j.tenant, 'crm_settings')[0]
        return dict(phase=phase, choice=choice, revision=j.state()['revision'], settings_snapshot=json.dumps(snap), **extra)
    url = '/app/setup/guide/progress-choice'
    post = lambda payload: j.http.post(url, json=payload)
    stage = dict(label='Request received', stage_type='active')
    request = body('stages', 'needed', stages=[stage])
    assert post(dict(request, stages=[stage,stage])).status_code == 400
    assert post(dict(request, stages=[])).status_code == 400
    response = post(request)
    assert response.status_code == 200, response.text
    assert post(request).status_code == 409
    assert j.state()['guide']['current'] == 'crm_settings/quiet_days'
    days = body('quiet', 'needed', days=9)
    j.execute('update tenant_config set crm_quiet_days=12 where tenant_id=%s', j.tenant)
    assert post(days).status_code == 409
    assert post(body('quiet', 'off')).json()['href'] == '/app/setup/diary'
    assert j.row('tenant_config', j.tenant)['crm_quiet_days'] == 12
    assert j.query('select name,stage_type from crm_stages where tenant_id=%s', j.tenant, all=True) == [('Request received','active')]


def test_progress_suggestions_check_owner_evidence_and_reminder_interval(monkeypatch):
    import asyncio
    from app import setup_draft
    source = 'business:goals'
    quote = 'I follow up after two weeks.'
    pack = dict(signals=[dict(id=source, kind='business', text=quote, trust='owner_submitted'),
                         dict(id='record:group:a', kind='record', trust='config', text='Asset',
                              value={'label':'Asset','fields':[{'label':'Tag'}]})],
                date_sources=[], gaps=[], evidence_revision='x')
    async def fake(tenant, supplied, prompt, parameters, keys):
        assert parameters['records'][0]['fields'][0]['label'] == 'Tag'
        if 'stage_type' in keys:
            return [dict(label=name, reason='Track requests', signal_id=sid, stage_type='active')
                    for name,sid in [('Saved',source),('Request received',source),('Made up','unknown')]], {source}
        return [dict(label=label, reason=reason, signal_id=source)
                for label,reason in [('8',quote),('4','after four days'),('14',quote)]], {source}
    monkeypatch.setattr(setup_draft, '_grounded_options', fake)
    stages = asyncio.run(setup_draft.progress_options('tenant',pack,'stages',['Saved']))
    assert [s['label'] for s in stages] == ['Request received']
    assert asyncio.run(setup_draft.progress_options('tenant',pack,'quiet',[])) == [dict(days=14,reason=quote)]


def test_record_options_require_owner_evidence(monkeypatch):
    import asyncio
    from app import setup_draft
    async def create(**kwargs):
        assert 'We inspect units on customer sites.' in kwargs['messages'][0]['content']
        options = [dict(label=label, reason='Keep its inspection history.', signal_id=source)
                   for label, source in [('Site', 'business:business_brief'), ('Unit', 'business:business_brief'),
                                         ('unit', 'business:business_brief'), ('Venue', 'industry')]]
        return SimpleNamespace(model='synthetic', usage={}, content=[SimpleNamespace(type='text', text=json.dumps(dict(options=options)))])
    monkeypatch.setattr(llm, 'create', create)
    monkeypatch.setattr(concierge, 'client', lambda: None)
    monkeypatch.setattr(usage, 'record_anthropic', lambda *args, **kw: None)
    pack = dict(signals=[], gaps=[], date_sources=[], evidence_revision='1')
    assert asyncio.run(setup_draft.record_type_options('tenant', pack, [], 3)) == []
    pack['signals'].append(dict(id='business:business_brief', kind='business', trust='owner_submitted',
                                text='We inspect units on customer sites.'))
    result = asyncio.run(setup_draft.record_type_options('tenant', pack, [], 3))
    assert [row['label'] for row in result] == ['Site', 'Unit']


def test_explicit_yes_then_private_contact_field_reaches_review(guide_journey, monkeypatch):
    j = guide_journey
    j.guide_action('relevance', 'off')
    followup = 'Should other staff see the phone number?'
    model(monkeypatch, [], guide_choice='unanswered', reply=followup)
    first = turn(j, "Yes. I\u2019d like to keep a phone number for each couple. If they include it in an email, pick it up.").json()
    assert first['guide_advanced'] and first['reply'] == followup
    assert first['stop']['id'] == 'crm_fields/contact_field'
    proposal = change('crm_fields', 0, [dict(name='contact_field', fields=dict(label='Phone number',
        field_type='text', required=False, probe_behaviour='passive', durability='once', staff_can_see=False))])
    model(monkeypatch, proposal)
    second = turn(j, 'Just for me').json()
    assert second['pending']['ids'] and second['stop']['id'] == first['stop']['id']
    assert j.state()['capabilities']['record_information'] == 'needed'
    line, = j.row('tenant_config', j.tenant)['setup_cards']['crm_fields']['lines']
    assert line['fields']['staff_can_see'] is False and line['fields']['probe_behaviour'] == 'passive'
    assert not j.query('select id from crm_field_definitions where tenant_id=%s', j.tenant)


@pytest.mark.parametrize(('reply', 'expected'), [
    ('No. We do not need to track customer details.', 'off'),
    ("Yes, but only if it is optional.", None),
    ("Yes. I want to know how that works?", None),
])
def test_qualified_relevance_keeps_ambiguous_gate_open(guide_journey, monkeypatch, reply, expected):
    j = guide_journey
    j.guide_action('relevance', 'off')
    model(monkeypatch, [], guide_choice='unanswered')
    result = turn(j, reply).json()
    assert result['guide_advanced'] == (expected is not None)
    assert j.state()['capabilities'].get('record_information') == expected


def test_money_relevance_accepts_a_typed_yes(guide_journey):
    j = guide_journey
    j.move('relevance.charges.responsibility')
    result = turn(j, 'Yes.').json()
    assert result['guide_advanced']
    assert result['stop']['id'] != 'relevance.charges.responsibility'
    assert j.state()['capabilities']['charging'] == 'needed'
    assert j.row('invoice_settings', j.tenant) is None


def test_registry_accounts_for_entire_native_catalogue():
    actual=guided_setup.coverage()
    expected={e['id'] for e in setup_catalogue.entries() if e['page'] in guided_setup.ROUTES}
    assert {e['identity'] for e in actual}==expected
    assert len(actual)==len(expected)
    assert all(e['adapter'] in ('card','native_editor') and e['href'].startswith('/app/') for e in actual)


def test_grouped_questions_keep_controls_with_their_owning_subsection():
    rows=guided_setup.registry()
    assert set(rows['diary_settings/working_days']['catalogue'])=={
        'diary_settings/'+k for k in ('working_days','open_time','close_time','timezone')}
    late_cancel=next(s for s in rows.values() if 'diary_settings/late_cancel_hours' in s['catalogue'])
    assert late_cancel['substep']=='charges.terms'
    assert 'diary_settings/credits_spend' not in late_cancel['catalogue']


def test_module_limited_start_does_not_send_owner_to_an_unavailable_diary(guide_journey):
    context=onboarding_state.load(guide_journey.ctx)
    for modules in ({'crm'},{'tms'},{'fsm'},set()):
        context['modules']=modules
        sequence=guided_setup.steps(context)
        assert not any(s['href']=='/app/diary' for s in sequence)
        assert not any(s.get('page','').startswith('crm_') for s in sequence if 'crm' not in modules)


@pytest.mark.parametrize('choice', ['off', 'deferred', 'needed'])
def test_related_record_fields_follow_the_owners_choice(guide_journey, choice):
    context=onboarding_state.load(guide_journey.ctx)
    context['state']['capabilities'].update(related_records=choice, record_information='needed')
    ids={s['id'] for s in guided_setup.steps(context)}
    assert 'crm_fields/contact_field' in ids
    assert ('dependants/field' in ids) == (choice == 'needed')


def test_start_reuses_actual_saved_knowledge_and_about_you_without_applying(journey,monkeypatch):
    from app import knowledge_review as kr
    j=journey
    monkeypatch.setattr(routes,'require_manager',lambda ctx:None)
    text='How often should inspections occur?'
    sources=[dict(source='Owner facts',content='Inspect monthly.',mailbox_id=None)]
    evidence=kr.fingerprint([(s['source'],s['mailbox_id'],s['content']) for s in sources])
    saved=dict(version='review-v1',sources=sources,reviews=[dict(id='review-1',state='saved',payload=dict(
        entries=[],questions=[dict(topic='cadence',question=text)],topic_reviews={'cadence':dict(
            state='partial',evidence=evidence,questions=[dict(id=kr.fingerprint('cadence',text),
                question=text,status='answered',answer='Monthly')])}))])
    monkeypatch.setattr(kr,'load',lambda tid:deepcopy(saved))
    j.execute('alter table tenant_config add column if not exists business_brief text')
    j.execute('update tenant_config set business_brief=%s where tenant_id=%s','We inspect equipment.',j.tenant)
    r=j.http.post('/app/setup/guide/action',json=dict(revision=j.state()['revision'],stop='intro',operation='start'))
    assert r.status_code==200,r.text
    facts=list(j.state()['answers'].values())
    assert next(a for a in facts if a['question']=='activity.purpose')['value']=='We inspect equipment.'
    known=next(a for a in facts if a['question'].startswith('knowledge.'))
    assert known['value']=='Monthly' and known['provenance']['kind']=='knowledge_owner_review'
    assert known['question'] in j.state()['routed_questions']
    context=onboarding_state.load(__import__('app.auth',fromlist=['TenantCtx']).TenantCtx(j.tenant,j.rpc,'owner'))
    context['state']['capabilities']['time_occupancy']='needed'
    assert any(s.get('question_id')==known['question'] for s in guided_setup.steps(context))
    assert j.row('scheduling_config',j.tenant) is None
    assert j.row('invoice_settings',j.tenant) is None
    before=j.state()
    r=j.http.post('/app/setup/guide/action',json=dict(revision=before['revision'],stop='intro',operation='start'))
    assert r.status_code==400 and j.state()==before
    # Exercise the real Knowledge adapter, not only a synthetic candidate list.
    saved['sources'][0]['content']='Inspection intervals depend on the agreement.'
    saved['version']='review-v2'
    r=j.http.post('/app/setup/guide/action',json=dict(revision=j.state()['revision'],
        stop=j.state()['guide']['current'],operation='retry_knowledge'))
    assert r.status_code==200,r.text
    stale=next(a for a in j.state()['answers'].values() if a['question']==known['question'])
    assert stale['state']=='unknown' and stale['value'] is None
    assert stale['history'][-1]['value']=='Monthly'


def test_explanations_preserve_one_proposal_and_resume_the_exact_control(guide_journey,monkeypatch):
    j=guide_journey;j.move('diary_settings/min_notice_hours')
    model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':24}),dict(fields={'key':'horizon_days','value':60})]))
    turn(j,'24 hours notice, 60 days ahead.')
    proposal=deepcopy(j.state()['guide']['pending']['diary_settings/min_notice_hours'])
    revision=j.state()['revision']
    blocked=j.guide_action('next',expected=400)
    assert 'outstanding suggested settings' in blocked.json()['detail']
    assert j.state()['revision']==revision
    # Owners who previously advanced with a pending card can resume there.
    j.move('explain.diary_settings/min_notice_hours')
    d=j.http.get('/app/setup/guide/state').json()
    assert d['pending']['proposal']==proposal['proposal']
    j.guide_action('next',expected=400);j.guide_action('pause');j.guide_action('resume')
    d=j.http.get('/app/setup/guide/state').json()
    assert d['stop']['id']=='explain.diary_settings/min_notice_hours'
    assert d['stop']['anchor']=='setting.min_notice_hours'
    assert j.row('scheduling_config',j.tenant) is None
    accept_current(j,'diary_settings')
    assert j.state()['guide']['decisions']['diary_settings/min_notice_hours']=='applied'
    assert j.state()['guide']['current']=='explain.diary_settings/min_notice_hours'
    assert j.guide_action('next').json()['stop']['kind'] != 'explanation'


def test_exact_prior_setting_answer_prepares_one_card_without_reasking_or_saving(guide_journey):
    j=guide_journey
    j.answer('setting.invoice_settings.payment_terms','After completion')
    stop=next(s['id'] for s in guided_setup.registry().values() if 'invoice_settings/payment_terms' in s['catalogue'])
    j.move(stop);j.guide_action('resume')
    pending=deepcopy(j.state()['guide']['pending'][stop])
    card=j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']
    assert len(card['lines'])==1 and card['lines'][0]['fields']=={'key':'payment_terms','value':'After completion'}
    assert j.row('invoice_settings',j.tenant) is None
    j.guide_action('pause');j.guide_action('resume')
    assert j.state()['guide']['pending'][stop]==pending
    assert j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']==card


def test_knowledge_retry_is_visible_without_losing_position_or_owner_answers(guide_journey,monkeypatch):
    from app import knowledge_review
    j=guide_journey;j.move('question.activity.purpose')
    j.answer('activity.purpose','Inspect equipment')
    before=deepcopy(j.state()['answers'])
    def unavailable(tid):raise routes.HTTPException(503,'synthetic source failure')
    monkeypatch.setattr(knowledge_review,'load',unavailable)
    j.guide_action('retry_knowledge')
    assert j.state()['guide']['knowledge_unavailable'] is True
    assert j.state()['guide']['current']=='question.activity.purpose'
    assert j.state()['answers']==before
    monkeypatch.setattr(knowledge_review,'load',lambda tid:dict(sources=[],reviews=[],metadata=[],version='empty'))
    j.guide_action('retry_knowledge')
    assert j.state()['guide']['knowledge_unavailable'] is False and j.state()['answers']==before


@pytest.mark.parametrize('removed',[False,True])
def test_changed_or_removed_knowledge_is_unresolved_before_proposal_review_and_model(guide_journey,monkeypatch,removed):
    j=guide_journey
    q=dict(id='knowledge.payment-question',canonical='setting.invoice_settings.payment_terms',state='answered',
           answer='Within 14 days',evidence_revision='v1',source_review='review')
    candidates=[q]
    monkeypatch.setattr(onboarding_state,'knowledge_candidates',lambda _:deepcopy(candidates))
    j.guide_action('retry_knowledge')
    j.answer('setting.invoice_settings.default_quote_valid_days',30)
    key=onboarding_state.key_for(q['canonical'],'organisation','organisation')
    q.update(answer='Before work begins',evidence_revision='v2')
    if removed:candidates.clear()
    j.guide_action('retry_knowledge')
    answer=j.state()['answers'][key]
    assert answer['state']=='unknown' and answer['value'] is None
    assert answer['history'][-1]['value']=='Within 14 days'
    stop=next(s['id'] for s in guided_setup.registry().values() if 'invoice_settings/payment_terms' in s['catalogue'])
    j.move(stop);j.guide_action('resume')
    assert not (j.row('tenant_config',j.tenant).get('setup_cards') or {}).get('invoice_settings')
    d=j.http.get('/app/setup/guide/state').json()
    assert not any(a['question']==q['canonical'] for a in d['answers'])
    assert d['knowledge_conflicts'][0]['earlier']['value']=='Within 14 days'
    context=routes.context_for(j.ctx)
    model_answer=next(a for a in guided_setup.model_data(context,d['stop'])['answers'] if a['question']==q['canonical'])
    assert model_answer['state']=='unknown' and model_answer['value'] is None
    turn(j,'Use the terms you already know',expected=400)
    j.move('review.charges.terms');j.guide_action('review',expected=400)
    resumed=routes.context_for(j.ctx)
    assert stop in guided_setup.unresolved_required(resumed,'charges.terms')
    assert resumed['state']['reviews']['charges.terms']['state']=='deferred'
    assert j.http.get('/app/setup/guide/state').json()['stop']['kind']!='review'
    j.move(stop)
    j.guide_action('knowledge_keep_earlier' if removed else 'knowledge_use_updated',q['id'])
    card=j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']
    terms=next(l for l in card['lines'] if l['fields']['key']=='payment_terms')
    assert terms['fields']['value']==('Within 14 days' if removed else 'Before work begins')
    assert j.row('invoice_settings',j.tenant) is None


def test_existing_knowledge_card_requires_resolution_before_accept_or_refresh(guide_journey,monkeypatch):
    j=guide_journey
    j.execute('insert into invoice_settings(tenant_id,payment_terms) values(%s,%s)',j.tenant,'Existing saved terms')
    q=dict(id='knowledge.payment-question',canonical='setting.invoice_settings.payment_terms',state='answered',
           answer='Within 14 days',evidence_revision='v1',source_review='review')
    monkeypatch.setattr(onboarding_state,'knowledge_candidates',lambda _: [deepcopy(q)])
    j.guide_action('retry_knowledge')
    stop=next(s['id'] for s in guided_setup.registry().values() if 'invoice_settings/payment_terms' in s['catalogue'])
    j.move(stop);j.guide_action('resume')
    card=j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings'];ids=[l['id'] for l in card['lines']]
    q.update(answer='Before work begins',evidence_revision='v2')
    before=j.state()
    assert j.http.get('/app/setup/guide/state').json()['knowledge_conflicts']
    assert j.state()==before  # Read-only freshness is not a hidden metadata write.
    preview_response=j.http.post('/concierge/setup-cards/invoice_settings/preview',json=dict(revision=card['revision'],ids=ids))
    assert preview_response.status_code==200,preview_response.text
    preview=preview_response.json()
    r=j.http.post('/concierge/setup-cards/invoice_settings/accept',json=dict(revision=card['revision'],ids=ids,settings_version=preview['settings_version']))
    assert r.status_code==409 and 'Knowledge changed' in r.text
    j.guide_action('refresh_preview',expected=400)
    assert j.row('invoice_settings',j.tenant)['payment_terms']=='Existing saved terms'
    j.guide_action('knowledge_use_updated',q['id'])
    changed=j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']
    assert changed['lines'][0]['id']==card['lines'][0]['id'] and changed['lines'][0]['fields']['value']=='Before work begins'
    assert not j.http.get('/app/setup/guide/state').json()['knowledge_conflicts']
    accept_current(j,'invoice_settings')
    assert j.row('invoice_settings',j.tenant)['payment_terms']=='Before work begins'
    q.update(answer='Another source change',evidence_revision='v3')
    j.guide_action('retry_knowledge')
    assert not j.http.get('/app/setup/guide/state').json()['knowledge_conflicts']
    assert j.row('invoice_settings',j.tenant)['payment_terms']=='Before work begins'


def test_independent_owner_answer_survives_knowledge_refresh(guide_journey,monkeypatch):
    j=guide_journey
    q=dict(id='knowledge.payment-question',canonical='setting.invoice_settings.payment_terms',state='answered',
           answer='Within 14 days',evidence_revision='v1',source_review='review')
    monkeypatch.setattr(onboarding_state,'knowledge_candidates',lambda _: [deepcopy(q)])
    j.guide_action('retry_knowledge');j.answer(q['canonical'],'On completion')
    q.update(answer='Before work begins',evidence_revision='v2')
    j.guide_action('retry_knowledge')
    answer=j.state()['answers'][onboarding_state.key_for(q['canonical'],'organisation','organisation')]
    assert answer['value']=='On completion' and answer['state']=='answered'


@pytest.mark.parametrize('resolution',['edit','earlier','leave_then_updated'])
def test_knowledge_conflict_cannot_be_cleared_by_editing_another_setting(guide_journey,monkeypatch,resolution):
    j=guide_journey
    j.execute('insert into invoice_settings(tenant_id,payment_terms) values(%s,%s)',j.tenant,'Existing saved terms')
    q=dict(id='knowledge.payment-question',canonical='setting.invoice_settings.payment_terms',state='answered',
           answer='Within 14 days',evidence_revision='v1',source_review='review')
    monkeypatch.setattr(onboarding_state,'knowledge_candidates',lambda _: [deepcopy(q)])
    j.guide_action('retry_knowledge');j.answer('setting.invoice_settings.default_quote_valid_days',30)
    stop=next(s['id'] for s in guided_setup.registry().values() if 'invoice_settings/payment_terms' in s['catalogue'])
    j.move(stop);j.guide_action('resume')
    card=j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']
    terms=next(l for l in card['lines'] if l['fields']['key']=='payment_terms')
    other=next(l for l in card['lines'] if l['fields']['key']=='default_quote_valid_days')
    q.update(answer='Before work begins',evidence_revision='v2')
    def edit(line,value):
        return j.http.post('/concierge/setup-cards/invoice_settings/changes',json=dict(revision=card['revision'],changes=[
            dict(op='set',id=line['id'],fields={'value':value},sources={'value':dict(kind='owner_said',reference='Owner edited this value')})]))
    blocked=edit(other,45)
    assert blocked.status_code==422 and 'Resolve the changed Knowledge' in blocked.text
    assert j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']==card
    expected='Within 14 days'
    if resolution=='edit':
        expected='On completion'
        result=edit(terms,expected);assert result.status_code==200,result.text
    elif resolution=='earlier':
        j.guide_action('knowledge_keep_earlier',q['id'])
    else:
        result=j.http.post('/concierge/setup-cards/invoice_settings/changes',json=dict(revision=card['revision'],changes=[
            dict(op='remove',id=l['id']) for l in card['lines']]))
        assert result.status_code==200,result.text
        expected='Before work begins';j.guide_action('knowledge_use_updated',q['id'])
    assert not j.http.get('/app/setup/guide/state').json()['knowledge_conflicts']
    assert j.row('invoice_settings',j.tenant)['payment_terms']=='Existing saved terms'
    accept_current(j,'invoice_settings')
    assert j.row('invoice_settings',j.tenant)['payment_terms']==expected


def test_unavailable_knowledge_never_certifies_an_imported_answer(guide_journey,monkeypatch):
    from app import knowledge_review
    j=guide_journey
    q=dict(id='knowledge.payment-question',canonical='setting.invoice_settings.payment_terms',state='answered',
           answer='Within 14 days',evidence_revision='v1',source_review='review')
    monkeypatch.setattr(onboarding_state,'knowledge_candidates',lambda _: [deepcopy(q)])
    j.guide_action('retry_knowledge')
    def unavailable(tid):raise routes.HTTPException(503,'synthetic Knowledge failure')
    monkeypatch.setattr(knowledge_review,'load',unavailable)
    stop=next(s['id'] for s in guided_setup.registry().values() if 'invoice_settings/payment_terms' in s['catalogue'])
    j.move(stop);j.guide_action('resume')
    d=j.http.get('/app/setup/guide/state').json()
    assert d['guide']['knowledge_unavailable'] and d['knowledge_conflicts'][0]['candidate'] is None
    j.guide_action('knowledge_use_updated',q['id'],expected=400)
    assert not (j.row('tenant_config',j.tenant).get('setup_cards') or {}).get('invoice_settings')


@pytest.mark.parametrize('choice,with_diary', [('off', True), ('deferred', True), ('off', False)])
def test_whole_crm_choice_skips_once_and_settings_can_be_revisited(guide_journey, monkeypatch, choice, with_diary):
    j = guide_journey
    if not with_diary:
        monkeypatch.setattr(db, 'visible_modules', lambda *a, **kw: {'crm'})
    # Revisit the group choice through the real Back action.
    j.guide_action('back')
    assert j.state()['guide']['current'] == guided_setup.CRM_CHOICE
    previous = j.state()
    for operation in ('next', 'later', 'not_needed', 'review'):
        j.guide_action(operation, expected=400)
    page = '/app/setup/guide/crm-choice'
    form = dict(revision=previous['revision'], choice=choice)
    response = j.http.post(page, data=form, follow_redirects=False)
    assert response.status_code == 303, response.text
    saved = j.state()
    assert saved['guide']['decisions'][guided_setup.CRM_CHOICE] == choice
    assert saved['guide']['current'] == (guided_setup.DIARY_CHOICE if with_diary else 'orientation.money')
    for sid in ('records.relationships','records.information','records.progress'):
        assert saved['reviews'][sid]['state'] == choice
    assert saved['answers'] == previous['answers']
    assert j.row('tenant_config',j.tenant)['crm_quiet_days'] == 14
    assert j.http.post(page,data=form,follow_redirects=False).status_code == 409
    # Changing a capability in the grouped settings review keeps the current guide position.
    j.action('capability', dict(capability='record_information',decision='needed'))
    reopened = j.state()
    assert reopened['capabilities']['record_information'] == 'needed'
    assert reopened['guide']['decisions'][guided_setup.CRM_CHOICE] == 'needed'
    assert reopened['reviews']['records.relationships']['state'] == choice
    assert reopened['guide']['current'] == saved['guide']['current']


@pytest.mark.parametrize('choice', ['needed', 'off', 'deferred'])
def test_money_choice_precedes_configuration_and_can_skip_it(guide_journey, choice):
    j = guide_journey
    j.move(guided_setup.MONEY_CHOICE)
    first = j.http.get('/app/setup/guide/state').json()
    assert first['stop']['href'] == '/app/setup/charges'
    assert first['stop']['kind'] == 'relevance'
    j.guide_action('next', expected=400)
    form = dict(revision=first['revision'], choice=choice)
    response = j.http.post('/app/setup/guide/charges-choice', data=form, follow_redirects=False)
    assert response.status_code == 303, response.text
    saved = j.state()
    assert saved['guide']['decisions'][guided_setup.MONEY_CHOICE] == choice
    selection = saved['guide']['money_selection']
    assert selection['question'] == first['stop']['question']
    assert selection['answer'] == dict(first['stop']['options'])[choice]
    assert selection['next_stop'] == saved['guide']['current']
    if choice == 'needed':
        assert saved['guide']['current'] == guided_setup.MONEY_PREFERENCES
        response = j.http.post('/app/setup/guide/money-preferences', data=dict(revision=saved['revision'],
            authority='review', documents=['quotes','payments']), follow_redirects=False)
        assert response.status_code == 303
        assert j.state()['money_assistance']['mode'] == 'review'
        assert j.state()['money_assistance']['documents'] == ['payments','quotes']
    else:
        if choice == 'off':
            assert saved['money_assistance']['mode'] == 'off'
        else:
            assert 'money_assistance' not in saved
        assert all(saved['reviews'][sid]['state'] == choice for sid in
                   ('charges.responsibility', 'charges.terms', 'charges.methods'))
        assert j.http.get('/app/setup/guide/state').json()['stop']['kind'] == 'finished'
    assert j.http.post('/app/setup/guide/charges-choice', data=form, follow_redirects=False).status_code == 409


def test_charge_permission_can_be_changed_after_skipping(guide_journey):
    j = guide_journey
    j.move(guided_setup.MONEY_CHOICE)
    url = '/app/setup/charges/assistance'
    j.http.post('/app/setup/guide/charges-choice', data=dict(revision=j.state()['revision'], choice='off'))
    state = j.state()
    assert url in j.http.get('/app/setup/charges').text
    data = dict(revision=state['revision'], authority='track', documents=['invoices'])
    assert j.http.post(url, data=data, follow_redirects=False).status_code == 303
    assert j.state()['guide'] == state['guide']
    assert j.state()['money_assistance'] == dict(mode='track', documents=['invoices'])
    assert j.http.post(url, data=data, follow_redirects=False).status_code == 409


def test_typed_crm_choice_preserves_an_earlier_individual_decision(guide_journey):
    j = guide_journey
    j.action('capability', dict(capability='related_records', decision='off'))
    receipt = j.state()['reviews']['records.relationships']
    j.guide_action('back')
    assert turn(j, 'Decide later').json()['stop']['id'] == guided_setup.DIARY_CHOICE
    assert j.state()['reviews']['records.relationships'] == receipt
    j.guide_action('back')
    assert turn(j, 'Yes').json()['stop']['id'] == 'relevance.records.relationships'
    assert j.state()['reviews']['records.relationships'] == receipt
    assert 'records.information' not in j.state()['reviews']


def test_start_opens_records_then_asks_which_diaries_and_get_never_mutates(guide_journey):
    j=guide_journey
    before=j.state()
    for _ in range(2):
        d=j.http.get('/app/setup/guide/state').json()
        assert d['stop']['substep']=='records.relationships' and d['section']['group']=='Records and workflows'
        assert d['stop']['href'].split('#')[0]=='/app/diary/dependants'
    assert j.state()==before
    # Records first; Diary then asks which diaries before any setting, and the real diary comes last.
    ids=[s['id'] for s in guided_setup.steps({**onboarding_state.load(j.ctx),'state':j.state()})]
    assert ids.index('review.records.progress')<ids.index('diary.discover.diaries')<ids.index('diary.profile')<ids.index('orientation.diary')
    assert 'relevance.diary.activities' not in ids
    j.move('diary.discover.diaries')
    d=j.http.get('/app/setup/guide/state').json()
    assert d['stop']['id']=='diary.discover.diaries' and d['stop']['href']=='/app/diary/settings'
    assert d['discovery']['diaries']==[] and d['discovery']['limit']==8
    j.guide_action('next',expected=400)
    assert j.row('scheduling_config',j.tenant) is None


def test_notice_horizon_edit_next_accept_and_resume_real_sql(guide_journey,monkeypatch,tmp_path):
    j=guide_journey;j.move('diary_settings/min_notice_hours')
    metered=[]
    monkeypatch.setattr(usage,'record_anthropic',lambda *args,**kwargs:metered.append((args,kwargs)))
    seen=model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':24}),dict(fields={'key':'horizon_days','value':60})]))
    result=turn(j,'We need 24 hours notice and allow bookings 60 days ahead.').json()
    assert len(metered)==1 and metered[0][1]=={'operation':'concierge_help','module':'concierge'}
    assert metered[0][0][0]==j.tenant and metered[0][0][2].input_tokens==11 and metered[0][0][2].output_tokens==8
    assert j.row('scheduling_config',j.tenant) is None
    assert len(j.state()['answers'])==2 and len(result['pending']['ids'])==2
    assert 'Booking notice and horizon' not in str(seen[0]['messages'])
    assert 'CURRENT CATALOGUE' in str(seen[0]['system'])
    card=j.row('tenant_config',j.tenant)['setup_cards']['diary_settings']
    line=next(l for l in card['lines'] if l['fields']['key']=='horizon_days')
    response=j.http.post('/concierge/setup-cards/diary_settings/changes',json=dict(revision=card['revision'],changes=[
        dict(op='set',id=line['id'],fields={'value':45},sources={'value':{'kind':'owner_said','reference':'Owner edited the proposed control'}})]))
    assert response.status_code==200,response.text
    card=response.json()['card']
    answer=j.state()['answers'][onboarding_state.key_for('setting.diary_settings.horizon_days','organisation','organisation')]
    assert answer['value']==45 and answer['history'][-1]['value']==60
    assert answer['provenance']['reference']==line['id']
    assert j.row('scheduling_config',j.tenant) is None
    stop=j.state()['guide']['current'];j.guide_action('next',expected=400)
    assert j.state()['guide']['current']==stop and j.row('scheduling_config',j.tenant) is None
    ids=[l['id'] for l in card['lines'] if l['status']=='proposed']
    preview=j.http.post('/concierge/setup-cards/diary_settings/preview',json=dict(revision=card['revision'],ids=ids)).json()
    accepted=j.http.post('/concierge/setup-cards/diary_settings/accept',json=dict(revision=card['revision'],ids=ids,settings_version=preview['settings_version']))
    assert accepted.status_code==200,accepted.text
    saved=j.row('scheduling_config',j.tenant)
    assert saved['min_notice_hours']==24 and saved['horizon_days']==45
    assert j.state()['guide']['decisions'][stop]=='applied'
    after=j.state();assert j.http.get('/app/setup/guide/state').json()['guide']['current']==stop
    assert j.state()==after
    # Existing actual Help caller context now sees the corrected exact value.
    context=concierge_routes._tenant_context(j.ctx)
    assert next(a for a in context['onboarding_answers']['answers'] if a['question']=='setting.diary_settings.horizon_days')['value']==45
    (tmp_path/'diary-receipts.json').write_text(json.dumps(dict(state=after,settings=saved),indent=2),encoding='utf-8')
    assert len(metered)==1  # Edits, guide navigation and Accept emit no duplicate usage event.


def test_stale_saved_settings_need_explicit_new_difference(guide_journey,monkeypatch):
    j=guide_journey;j.move('diary_settings/min_notice_hours')
    model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':0}),dict(fields={'key':'horizon_days','value':60})]))
    turn(j,'No notice, and 60 days ahead.')
    card=j.row('tenant_config',j.tenant)['setup_cards']['diary_settings'];ids=[l['id'] for l in card['lines']]
    j.execute('insert into scheduling_config(tenant_id,min_notice_hours,horizon_days) values(%s,12,30)',j.tenant)
    preview=j.http.post('/concierge/setup-cards/diary_settings/preview',json=dict(revision=card['revision'],ids=ids)).json()
    refused=j.http.post('/concierge/setup-cards/diary_settings/accept',json=dict(revision=card['revision'],ids=ids,settings_version=preview['settings_version']))
    assert refused.status_code==409,refused.text
    assert j.row('scheduling_config',j.tenant)['min_notice_hours']==12
    j.guide_action('refresh_preview')
    accepted=j.http.post('/concierge/setup-cards/diary_settings/accept',json=dict(revision=card['revision'],ids=ids,settings_version=preview['settings_version']))
    assert accepted.status_code==200,accepted.text
    assert j.row('scheduling_config',j.tenant)['min_notice_hours']==0


def test_off_journey_finishes_without_settings_or_readiness(guide_journey):
    j=guide_journey
    for _ in range(40):
        d=j.http.get('/app/setup/guide/state').json();kind=d['stop']['kind']
        if kind=='finished':break
        if kind=='diaries':j.diary('choose',state='not_applicable')
        elif kind=='hours':j.diary('answer',state='not_applicable')
        elif kind=='profile':j.diary('confirm')
        else:j.guide_action('relevance','off') if kind=='relevance' else j.guide_action('next')
    assert kind=='finished'
    assert j.guide_action('finish').json()['stop']['href'] == '/app/'
    assert j.state()['guide']['status']=='finished'
    assert j.row('scheduling_config',j.tenant) is None and j.row('invoice_settings',j.tenant) is None
    assert all(r['state']=='off' for r in j.state()['reviews'].values())


def test_factual_answer_uses_actual_model_transport_schema_and_preserves_false(guide_journey,monkeypatch):
    j=guide_journey;j.move('question.records.relationships')
    seen=model(monkeypatch,[],facts=[dict(question='records.relationships',state='answered',value=False)])
    turn(j,'No, we do not track separate named subjects.')
    answer=next(a for a in j.state()['answers'].values() if a['question']=='records.relationships')
    assert answer['value'] is False
    assert 'guide_answers' in seen[0]['output_config']['format']['schema']['required']
    assert j.row('scheduling_config',j.tenant) is None


def test_malicious_scope_route_and_other_question_cannot_mutate(guide_journey,monkeypatch):
    j=guide_journey;j.move('diary_settings/min_notice_hours');before=j.state()
    j.guide_action('scope',scope_type='record_group',scope_id=j.other,expected=400)
    response=j.http.post('/app/setup/guide/action',json=dict(revision=before['revision'],stop='../other',operation='next',selector='body'))
    assert response.status_code==422
    model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'unregistered_selector','value':50})]))
    turn(j,'Please explain notice.',expected=422)
    assert j.state()==before and j.row('scheduling_config',j.tenant) is None


def test_later_area_answer_is_held_once_without_advancing_or_applying(guide_journey,monkeypatch):
    j=guide_journey;j.move('question.activity.purpose');stop=j.state()['guide']['current']
    model(monkeypatch,change('invoice_settings',0,[dict(fields={'key':'payment_terms','value':'Within seven days'})]))
    result=turn(j,'For later, our payment terms are within seven days.').json()
    assert 'Kept that suggestion' in result['reply'] and j.state()['guide']['current']==stop
    card=j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']
    assert len(card['lines'])==1 and card['lines'][0]['status']=='held'
    model(monkeypatch,change('invoice_settings',card['revision'],[dict(fields={'key':'payment_terms','value':'Within seven days'})]))
    turn(j,'Our payment terms are within seven days.')
    assert len(j.row('tenant_config',j.tenant)['setup_cards']['invoice_settings']['lines'])==1
    assert len(j.state()['answers'])==1 and j.row('invoice_settings',j.tenant) is None


def test_pending_blocks_review_and_pause_later_preserve_card(guide_journey,monkeypatch):
    j=guide_journey;j.move('diary_settings/min_notice_hours')
    model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':24})]))
    turn(j,'24 hours notice.')
    proposal=deepcopy(j.state()['guide']['pending'])
    j.guide_action('pause');assert j.state()['guide']['status']=='paused'
    j.guide_action('resume');assert j.state()['guide']['pending']==proposal
    j.guide_action('later');j.move('review.diary.time')
    j.guide_action('review',expected=400);j.guide_action('later')
    assert j.state()['reviews']['diary.time']['state']=='deferred'
    assert j.row('scheduling_config',j.tenant) is None


def accept_current(j,page,ids=None):
    card=j.row('tenant_config',j.tenant)['setup_cards'][page]
    ids=ids or [l['id'] for l in card['lines'] if l['status'] in ('proposed','held')]
    preview=j.http.post('/concierge/setup-cards/'+page+'/preview',json=dict(revision=card['revision'],ids=ids))
    assert preview.status_code==200,preview.text
    response=j.http.post('/concierge/setup-cards/'+page+'/accept',json=dict(revision=card['revision'],ids=ids,
        settings_version=preview.json()['settings_version']))
    assert response.status_code==200,response.text
    return response.json()['card']


@pytest.mark.parametrize('defer', [False, True])
def test_first_deposit_recovers_persisted_explanation_and_preserves_choices(guide_journey, monkeypatch, defer):
    j = guide_journey
    stop = 'invoice_settings/default_deposit_percent'
    j.move(stop)
    model(monkeypatch, change('invoice_settings', 0, [
        dict(fields=dict(key='default_deposit_percent', value=None)),
        dict(fields=dict(key='deposit_on_confirm', value=False))]))
    turn(j, 'We do not take a booking deposit. Leave the percentage blank and turn off deposits on confirmation.')
    card = j.row('tenant_config', j.tenant)['setup_cards']['invoice_settings']
    ids = [line['id'] for line in card['lines']]
    assert len(ids) == 2
    j.move('explain.' + stop)
    if defer:
        j.guide_action('later')
        current = j.http.get('/app/setup/guide/state').json()['stop']
        assert current.get('decision_id', current['id']) != stop
        assert j.row('invoice_settings', j.tenant) is None
        assert j.row('tenant_config', j.tenant)['setup_cards']['invoice_settings'] == card
        return
    body = dict(revision=card['revision'], ids=ids)
    api = '/concierge/setup-cards/invoice_settings'
    preview = j.http.post(api+'/preview', json=body)
    assert preview.status_code == 200, preview.text
    first = preview.json()['initial_invoice']
    body['settings_version'] = preview.json()['settings_version']
    assert j.http.post(api+'/accept', json=body).status_code == 422
    assert j.http.post(api+'/accept', json=body | {'initial_invoice': first | {'show_vat': True}}).status_code == 422
    assert j.row('invoice_settings', j.tenant) is None
    saved = j.http.post(api+'/accept', json=body | {'initial_invoice': first})
    assert saved.status_code == 200, saved.text
    assert saved.json()['card']['last_action']['initial_invoice'] == first
    row = j.row('invoice_settings', j.tenant)
    assert row['default_deposit_percent'] is None and row['extras']['deposit_on_confirm'] is False
    assert row['show_vat'] is False and row['payment_terms'] == ''
    j.guide_action('next')
    assert j.state()['guide']['current'] != 'explain.' + stop


def test_records_kind_and_first_detail_use_one_native_dependency_acceptance(guide_journey,monkeypatch,tmp_path):
    j=guide_journey;j.move('dependants/field')
    model(monkeypatch,change('dependants',0,[dict(name='group',fields={'label':'Item','plural':'Items','cardinality':'many'}),
        dict(name='field',fields={'kind':'Item','label':'Reference','type':'text','required':False,'durability':'once','gate':False,'hint':''})]))
    turn(j,'Track Items with an optional text Reference, remembered once. It never blocks a booking.')
    assert not j.row('scheduling_config',j.tenant)
    card=accept_current(j,'dependants')
    groups=j.query('select to_jsonb(g) from requirement_groups g where tenant_id=%s',j.tenant,all=True)
    assert len(groups)==1 and groups[0][0]['label']=='Item'
    assert groups[0][0]['fields'][0]['label']=='Reference'
    assert groups[0][0]['fields'][0]['required'] is False
    assert j.state()['guide']['decisions']['dependants/field']=='applied'
    (tmp_path/'records-receipts.json').write_text(json.dumps(dict(card=card,state=j.state(),groups=groups),indent=2),encoding='utf-8')


def test_records_kind_without_stated_plural_is_proposed_and_saved_with_derived_plural(guide_journey,monkeypatch):
    j=guide_journey;j.move('dependants/field')
    model(monkeypatch,change('dependants',0,[dict(name='group',fields={'label':'Property','cardinality':'many'}),
        dict(name='field',fields={'kind':'Property','label':'Address','type':'text','required':False,'durability':'once','gate':False,'hint':''})]))
    turn(j,'Call it Property. A landlord can have more than one. Keep the address for each.')
    accept_current(j,'dependants')
    groups=j.query('select to_jsonb(g) from requirement_groups g where tenant_id=%s',j.tenant,all=True)
    assert [(g[0]['label'],g[0]['label_plural'],g[0]['cardinality']) for g in groups]==[('Property','Properties','many')]


def sourced(page,revision,rows):
    """A proposal whose field values may be (value, source) pairs; others are owner_said."""
    def assignment(k,v):
        value,kind=v if isinstance(v,tuple) else (v,'owner_said')
        return dict(field=k,value=value,source=kind,reference='Not stated' if kind=='assumed' else 'Owner supplied this answer')
    return [dict(page=page,revision=revision,changes=[dict(op='append',id='',name=r['name'],held=None,
        fields=[assignment(k,v) for k,v in r['fields'].items()]) for r in rows])]


def test_records_kind_with_assumed_plural_uses_the_derived_plural_and_saves(guide_journey,monkeypatch):
    j=guide_journey;j.move('dependants/field')
    model(monkeypatch,sourced('dependants',0,[dict(name='group',fields={'label':'Property','plural':('Properties','assumed'),'cardinality':'many'}),
        dict(name='field',fields={'kind':'Property','label':'Address','type':'text'})]))
    result=turn(j,'Call it Property. A landlord can have more than one. Keep the address.').json()
    assert 'ready to review' in result['reply']
    accept_current(j,'dependants')
    groups=j.query('select to_jsonb(g) from requirement_groups g where tenant_id=%s',j.tenant,all=True)
    assert [(g[0]['label'],g[0]['label_plural']) for g in groups]==[('Property','Properties')]


def test_records_details_with_unasked_switches_are_proposed_with_usual_settings(guide_journey,monkeypatch):
    # The 24 Oct rig run: stated details, every gate tagged assumed, the whole proposal refused.
    j=guide_journey;j.move('dependants/field')
    details=[dict(name='field',fields={'kind':'Property','label':label,'type':'text','required':(False,'assumed'),
        'durability':'confirm','gate':(False,'assumed')}) for label in ('Address','Resident name','Access notes')]
    model(monkeypatch,sourced('dependants',0,[dict(name='group',fields={'label':'Property','cardinality':'many'})]+details))
    result=turn(j,'For each home we need the address, who lives there and any access notes.').json()
    assert 'ready to review' in result['reply'] and 'assumed' not in result['reply']
    card=j.row('tenant_config',j.tenant)['setup_cards']['dependants']
    gate=card['lines'][1]['sources']['gate']
    assert gate=={'kind':'inferred','reference':'Usual setting','evidence':[]}
    accept_current(j,'dependants')
    fields=j.query('select to_jsonb(g) from requirement_groups g where tenant_id=%s',j.tenant,all=True)[0][0]['fields']
    assert [(f['label'],f['gate'],f['required']) for f in fields]==[('Address',False,False),('Resident name',False,False),('Access notes',False,False)]


def test_stricter_assumed_booking_rule_is_reset_and_asked_in_plain_words(guide_journey,monkeypatch):
    j=guide_journey;j.move('booking_details/field')
    model(monkeypatch,sourced('booking_details',0,[dict(name='field',fields={'label':'Repair description',
        'required':(True,'assumed'),'services':([],'assumed'),'remember':('ask','assumed'),'hint':('Describe it','assumed')})]))
    result=turn(j,'We need to know what the repair is.').json()
    assert 'Would you refuse to go ahead without Repair description?' in result['reply']
    line=j.row('tenant_config',j.tenant)['setup_cards']['booking_details']['lines'][0]
    assert line['fields']=={'label':'Repair description','required':False,'services':[],'remember':'ask','hint':''}


def test_customer_field_gets_its_demanded_choices_as_usual_settings_and_saves(guide_journey,monkeypatch):
    j=guide_journey;j.move('crm_fields/contact_field')
    model(monkeypatch,sourced('crm_fields',0,[dict(name='contact_field',fields={'label':'Repair approval note',
        'field_type':'text','required':(False,'assumed'),'probe_behaviour':('passive','assumed')})]))
    turn(j,'A short note on who approves repairs, because it varies by agreement.')
    line=j.row('tenant_config',j.tenant)['setup_cards']['crm_fields']['lines'][0]
    assert line['fields']['durability']=='once' and line['fields']['staff_can_see'] is True
    assert line['sources']['probe_behaviour']['reference']=='Usual setting'


def test_followup_answer_from_saved_stages_is_ready_immediately(guide_journey, monkeypatch):
    j = guide_journey
    j.move('crm_settings/stage')
    model(monkeypatch, change('crm_settings', 0, [dict(name='stage', fields=dict(name='Reported'))]))
    turn(j, 'Track Reported.')
    accept_current(j, 'crm_settings')
    j.move('crm_settings/stage')
    revision = j.row('tenant_config', j.tenant)['setup_cards']['crm_settings']['revision']
    model(monkeypatch, change('crm_settings', revision, [dict(fields=dict(key='quiet_days', value=7))]))
    result = turn(j, 'Seven days.').json()
    assert result['stop']['id'] == 'crm_settings/quiet_days'
    card = j.row('tenant_config', j.tenant)['setup_cards']['crm_settings']
    assert card['lines'][-1]['status'] == 'proposed'
    assert j.row('tenant_config', j.tenant).get('crm_quiet_days') != 7
    accept_current(j, 'crm_settings')
    assert j.row('tenant_config', j.tenant)['crm_quiet_days'] == 7


def test_credit_rules_follow_prepaid_choice(guide_journey):
    j = guide_journey
    j.move('need.packages')
    context = onboarding_state.load(j.ctx)
    ids = lambda: [stop['id'] for stop in guided_setup.steps(context)]
    assert 'need.credit_cancellation' not in ids()
    j.guide_action('need', 'needed')
    context = onboarding_state.load(j.ctx)
    assert ids().index('need.packages') < ids().index('need.credit_cancellation')


@pytest.mark.parametrize('already_on_explanation',[False,True])
def test_saved_followup_days_advance_to_held_stages(guide_journey,monkeypatch,already_on_explanation):
    j=guide_journey
    j.move('crm_settings/quiet_days')
    model(monkeypatch,change('crm_settings',0,[dict(name='stage',fields=dict(name='Quote sent'))]))
    assert turn(j,'Track the Quote sent stage.').json()['stop']['id']=='crm_settings/quiet_days'
    model(monkeypatch,change('crm_settings',1,[dict(fields=dict(key='quiet_days',value=7))]))
    turn(j,'Flag a contact after seven days.')
    if already_on_explanation:
        j.move('explain.crm_settings/quiet_days')
    card=j.row('tenant_config',j.tenant)['setup_cards']['crm_settings']
    reminder=next(line for line in card['lines'] if line['name']=='setting')
    accept_current(j,'crm_settings',[reminder['id']])
    assert j.row('tenant_config',j.tenant)['crm_quiet_days']==7
    assert j.state()['guide']['current']=='crm_settings/stage'
    stage=next(line for line in j.row('tenant_config',j.tenant)['setup_cards']['crm_settings']['lines'] if line['name']=='stage')
    assert stage['status']=='held'
    j.guide_action('refresh_preview')
    accept_current(j,'crm_settings',[stage['id']])
    assert j.query('select name from crm_stages where tenant_id=%s',j.tenant,all=True)==[('Quote sent',)]
    assert j.row('tenant_config',j.tenant)['crm_quiet_days']==7


def test_complete_progress_opens_diary_and_records_review(guide_journey):
    j=guide_journey
    j.move('dependants/ladder')
    assert j.http.get('/app/setup/guide/state').json()['finish_progress']
    result=j.guide_action('finish_progress').json()
    assert result['stop']['id']==guided_setup.DIARY_CHOICE
    assert result['guide']['decisions']['dependants/ladder']=='reviewed_unchanged'
    assert j.state()['reviews']['records.progress']['state']=='reviewed'


def test_pending_stage_requires_review_before_diary(guide_journey,monkeypatch):
    j=guide_journey
    j.move('crm_settings/stage')
    model(monkeypatch,change('crm_settings',0,[dict(name='stage',fields=dict(name='Enquiry'))]))
    turn(j,'Track Enquiry.')
    j.move('dependants/ladder')
    assert not j.http.get('/app/setup/guide/state').json()['finish_progress']
    j.guide_action('finish_progress',expected=400)
    assert 'records.progress' not in j.state()['reviews']


def test_leave_as_it_is_turn_keeps_the_assistant_reply_without_an_error(guide_journey,monkeypatch):
    j=guide_journey;j.move('crm_settings/quiet_days')
    proposal=[dict(page='crm_settings',revision=0,changes=[],considered=[dict(key='crm_settings/quiet_days',state='left_unchanged')])]
    model(monkeypatch,proposal,reply='Keeping 14 days for now.')
    result=turn(j,'Leave it at 14 for now.').json()
    assert result['reply']=='Keeping 14 days for now.'
    card=j.row('tenant_config',j.tenant)['setup_cards']['crm_settings']
    assert card['lines']==[] and card['considered'][0]['key']=='crm_settings/quiet_days'


def test_two_pages_in_one_reply_keep_the_current_page_and_say_so(guide_journey,monkeypatch):
    j=guide_journey;j.move('dependants/field')
    proposal=sourced('crm_fields',0,[dict(name='contact_field',fields={'label':'Approval note','field_type':'text','required':False,
        'probe_behaviour':'passive','durability':'once','staff_can_see':True})])+sourced('dependants',0,[
        dict(name='group',fields={'label':'Property','cardinality':'many'}),dict(name='field',fields={'kind':'Property','label':'Address','type':'text'})])
    model(monkeypatch,proposal)
    result=turn(j,'Yes, that looks right.').json()
    assert 'ready to review' in result['reply'] and 'its own page' in result['reply']
    cards=j.row('tenant_config',j.tenant)['setup_cards']
    assert 'dependants' in cards and 'crm_fields' not in cards


def test_unusable_proposal_keeps_the_assistant_reply_ahead_of_the_reason(guide_journey,monkeypatch):
    j=guide_journey;j.move('dependants/field')
    model(monkeypatch,sourced('dependants',0,[dict(name='group',fields={'label':('Thing','assumed'),'cardinality':'many'})]),
          reply='Here is what I would set up.')
    result=turn(j,'We look after things.').json()
    assert result['reply'].startswith('Here is what I would set up.') and 'What do you call each one?' in result['reply']
    assert 'dependants' not in (j.row('tenant_config',j.tenant).get('setup_cards') or {})


def test_charges_explicit_required_batch_saves_empty_false_values_without_payment_enablement(guide_journey,monkeypatch,tmp_path):
    j=guide_journey
    stop=next(s for s in guided_setup.registry().values() if s['page']=='invoice_settings' and len(s['catalogue'])>3)
    j.move(stop['id'])
    choices={'show_vat':False,'vat_rate':0,'prices_include_vat':False,'show_business_details':False,
             'show_payment_terms':False,'payment_terms':'','default_quote_valid_days':30}
    model(monkeypatch,change('invoice_settings',0,[dict(fields={'key':k,'value':v}) for k,v in choices.items()]))
    turn(j,'No VAT, no business details or payment terms printed; terms empty, quotes valid 30 days. Prices exclude VAT.')
    assert j.row('invoice_settings',j.tenant) is None
    accept_current(j,'invoice_settings')
    saved=j.row('invoice_settings',j.tenant)
    assert saved['payment_terms']=='' and saved['show_payment_terms'] is False and saved['vat_rate']==0
    assert not saved.get('stripe_account_id') and not saved.get('bank_account_number')
    assert j.row('scheduling_config',j.tenant) is None
    (tmp_path/'charges-receipts.json').write_text(json.dumps(dict(state=j.state(),settings=saved),indent=2),encoding='utf-8')
    assert j.guide_action('next').json()['stop']['kind'] != 'explanation'


def test_guided_accept_continues_only_after_final_line_and_only_once(guide_journey, monkeypatch):
    j = guide_journey
    stop = 'diary_settings/min_notice_hours'
    j.move(stop)
    model(monkeypatch, change('diary_settings', 0, [
        dict(fields=dict(key='min_notice_hours', value=24)),
        dict(fields=dict(key='horizon_days', value=60))]))
    turn(j, 'Require 24 hours notice and allow bookings 60 days ahead.')
    api = '/concierge/setup-cards/diary_settings'

    def selection():
        card = j.row('tenant_config', j.tenant)['setup_cards']['diary_settings']
        line = next(line for line in card['lines'] if line['status'] == 'proposed')
        body = dict(revision=card['revision'], ids=[line['id']])
        preview = j.http.post(api+'/preview', json=body)
        assert preview.status_code == 200, preview.text
        return dict(body, settings_version=preview.json()['settings_version'], continue_from=stop)

    first = selection()
    assert j.http.post(api+'/accept', json=first | {'continue_from': 'invoice_settings/footer_note'}).status_code == 409
    assert j.row('scheduling_config', j.tenant) is None
    response = j.http.post(api+'/accept', json=first)
    assert response.status_code == 200 and 'next_href' not in response.json()
    assert j.state()['guide']['current'] == stop
    j.guide_action('refresh_preview')
    last = selection()
    saved = j.http.post(api+'/accept', json=last)
    assert saved.status_code == 200, saved.text
    following = j.http.get('/app/setup/guide/state').json()['stop']
    assert following.get('decision_id', following['id']) != stop
    assert saved.json()['next_href'] == following['href']
    assert j.http.post(api+'/accept', json=last).status_code == 409
    assert j.state()['guide']['current'] == following['id']


def test_partial_accept_then_leave_retains_saved_line_and_receipt(guide_journey,monkeypatch):
    j=guide_journey;j.move('diary_settings/min_notice_hours')
    model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':24}),dict(fields={'key':'horizon_days','value':60})]))
    turn(j,'24 hours and 60 days.')
    card=j.row('tenant_config',j.tenant)['setup_cards']['diary_settings']
    line=next(l for l in card['lines'] if l['fields']['key']=='min_notice_hours')
    card=accept_current(j,'diary_settings',[line['id']])
    remaining=next(l for l in card['lines'] if l['status']=='proposed')
    j.guide_action('next',expected=400)
    response=j.http.post('/concierge/setup-cards/diary_settings/changes',json=dict(revision=card['revision'],changes=[dict(op='remove',id=remaining['id'])]))
    assert response.status_code==200,response.text
    proposal=j.state()['proposals'][j.state()['guide']['pending']['diary_settings/min_notice_hours']['proposal']]
    assert proposal['status']=='partial' and set(proposal['line_receipts'].values())=={'applied','left'}
    assert j.row('scheduling_config',j.tenant)['min_notice_hours']==24
    assert j.guide_action('next').json()['stop']['kind'] != 'explanation'


def test_permission_and_view_as_are_enforced_for_guide_reads_and_writes(journey,monkeypatch):
    j=journey
    monkeypatch.setattr(routes,'require_manager',REAL_MANAGER)
    monkeypatch.setattr(db,'get_member',lambda *a,**kw:{'role':'accountant'})
    assert j.http.get('/app/setup/guide/state').status_code==403
    assert j.http.post('/app/setup/guide/action',json=dict(revision=0,stop='intro',operation='start')).status_code==403
    assert j.state()['revision']==0


def test_guide_migration_replay_rollback_preserves_history_and_service_only_grant(guide_journey,monkeypatch):
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    j=guide_journey;j.move('diary_settings/min_notice_hours')
    model(monkeypatch,change('diary_settings',0,[dict(fields={'key':'min_notice_hours','value':24})]))
    turn(j,'24 hours notice.')
    card=j.row('tenant_config',j.tenant)['setup_cards']['diary_settings'];line=card['lines'][0]
    edited=j.http.post('/concierge/setup-cards/diary_settings/changes',json=dict(revision=card['revision'],changes=[
        dict(op='set',id=line['id'],fields={'value':25},sources={'value':{'kind':'owner_said','reference':'Owner corrected notice'}})]))
    assert edited.status_code==200,edited.text
    accept_current(j,'diary_settings')
    before=j.state();cards=j.row('tenant_config',j.tenant)['setup_cards'];settings=j.row('scheduling_config',j.tenant)
    assert next(iter(before['answers'].values()))['history']
    signature="'save_onboarding_state(uuid,bigint,jsonb,jsonb)'"
    acl=j.query('select proacl from pg_proc where oid='+signature+'::regprocedure')[0]
    assert j.query('select has_function_privilege(\'anon\','+signature+',\'execute\')')[0] is False
    assert j.query('select has_function_privilege(\'service_role\','+signature+',\'execute\')')[0] is True
    j.execute((root/'db/migrations/20261023_guided_setup.rollback.sql').read_text())
    assert "'dependants'" not in j.query('select pg_get_functiondef('+signature+'::regprocedure)')[0]
    assert j.state()==before
    assert j.row('tenant_config',j.tenant)['setup_cards']==cards and j.row('scheduling_config',j.tenant)==settings
    assert j.query('select proacl from pg_proc where oid='+signature+'::regprocedure')[0]==acl
    assert j.query('select has_function_privilege(\'authenticated\','+signature+',\'execute\')')[0] is False
    j.execute((root/'db/migrations/20261023_guided_setup.sql').read_text())
    j.execute((root/'db/migrations/20261023_guided_setup.sql').read_text())
    assert "'dependants'" in j.query('select pg_get_functiondef('+signature+'::regprocedure)')[0]
    assert j.state()==before
    assert j.row('tenant_config',j.tenant)['setup_cards']==cards and j.row('scheduling_config',j.tenant)==settings
    assert j.query('select proacl from pg_proc where oid='+signature+'::regprocedure')[0]==acl


def test_next_past_absent_required_answer_cannot_mark_section_reviewed_or_finish(guide_journey):
    j=guide_journey;j.move('question.activity.purpose')
    j.guide_action('next')
    assert not j.state()['answers']
    j.move('review.diary.activities');j.guide_action('review',expected=400)
    assert 'diary.activities' not in j.state()['reviews']
    d=j.http.get('/app/setup/guide/state').json()
    assert d['stop']['substep']=='diary.time' and d['stop']['kind']!='review'
    assert 'diary.activities' not in j.state()['reviews']  # Reading an old position is inert.
    j.guide_action('revisit','question.activity.purpose')
    assert j.state()['guide']['current']=='question.activity.purpose'
    j.move('finished');j.guide_action('finish',expected=400)
    j.move('review.diary.activities');j.guide_action('later')
    assert j.state()['reviews']['diary.activities']['state']=='deferred'


@pytest.mark.parametrize('answered', [True, False])
def test_leaving_diary_activities_preserves_answers_and_skips_the_review(guide_journey, answered):
    j=guide_journey
    j.move('diary_settings/stay_mode')
    j.answer('activity.purpose','Site visits')
    if answered:
        j.answer('activity.authority','owner_arranges')
    before=deepcopy(j.state()['answers'])
    # The fixture has no discovery profile. Explicitly resolve discovery
    # decisions to isolate the two factual answers at this boundary.
    ctx=onboarding_state.load(j.ctx)
    state=deepcopy(ctx['state'])
    for stop in guided_setup.steps(ctx):
        if stop.get('substep')=='diary.activities' and stop['kind'] in guided_setup.DISCOVERY:
            state['guide']['decisions'][stop['id']]='not_applicable'
    onboarding_state.save(j.ctx,ctx['state'],state)
    result=j.guide_action('keep_current').json()
    assert result['stop']['substep']=='diary.time' and result['stop']['kind']!='review'
    assert j.state()['reviews']['diary.activities']['state']==('reviewed' if answered else 'deferred')
    assert j.state()['answers']==before and not j.row('scheduling_config',j.tenant)
    assert j.guide_action('back').json()['stop']['id']=='diary_settings/stay_mode'


def test_reopen_older_record_field_review_and_answer_missed_entity_questions(guide_journey):
    j=guide_journey
    context=onboarding_state.load(j.ctx)
    state=deepcopy(context['state'])
    state['capabilities'].update(record_information='needed',related_records='off')
    state['guide']['current']='relevance.records.progress'
    state['guide']['decisions'].update({'review.records.information':'reviewed','crm_fields/contact_field':'applied'})
    state['reviews']['records.information']=dict(state='reviewed',at=onboarding_state.stamp(),by=j.ctx.user_id)
    onboarding_state.save(j.ctx,context['state'],state)
    review=j.guide_action('reopen_record_fields').json()
    assert j.state()['reviews']['records.information']==state['reviews']['records.information']
    assert review['stop']['href']=='/app/crm/fields'
    assert {s['id'] for s in review['unresolved']}=={'need.company_fields','need.deal_fields'}
    j.guide_action('review',expected=400)
    j.guide_action('revisit','need.company_fields')
    j.guide_action('need','deferred')
    review=j.guide_action('need','off').json()
    assert review['field_review'] and not review['review_blocked']
    assert j.guide_action('review').json()['stop']['id']=='relevance.records.progress'
    assert j.state()['guide']['decisions']['crm_fields/contact_field']=='applied'


def test_expired_subscription_blocks_new_guide_reads_answers_and_positions(journey,monkeypatch):
    from app import auth,trial
    from app.config import settings
    j=journey
    monkeypatch.setattr(settings,'require_subscription_gate',True)
    monkeypatch.setattr(auth,'_subscription_tenant',lambda ctx:{'id':j.tenant,'subscription_status':'canceled'})
    monkeypatch.setattr(trial,'is_active',lambda row:False)
    for path in ('/app/setup/guide','/app/setup/guide/state'):
        r=j.http.get(path,follow_redirects=False)
        assert r.status_code==303 and r.headers['location']=='/billing/plans'
    for path in ('/action','/answer','/turn'):
        r=j.http.post('/app/setup/guide'+path,json={},follow_redirects=False)
        assert r.status_code==303 and r.headers['location']=='/billing/plans'
    assert j.state()['revision']==0


def test_confirmed_service_recap_creates_two_reviewable_lines(guide_journey, monkeypatch):
    from app import setup_context
    j = guide_journey
    j.move('diary_settings/service')
    packages = [('Half-day coverage', 240, 750), ('Full-day coverage', 480, 1200)]
    recap = 'Half-day coverage is four hours for £750. Full-day coverage is eight hours for £1,200. Both reserve the whole date. Shall I propose both?'
    monkeypatch.setattr(db, 'knowledge_source_texts', lambda *a, **k: [dict(source='Coverage', text=recap.split(' Shall')[0])])
    pack = routes._pack(j.ctx, onboarding_state.load(j.ctx))
    source = next(s['id'] for s in setup_context.model_view(pack, 'diary')['signals'] if s['kind'] == 'source_text')
    changes = change('diary_settings', 0, [
        dict(name='service', fields=dict(name=name, minutes=minutes, price=price, timing='day', days=[]))
        for name, minutes, price in packages])
    for row in changes[0]['changes']:
        for item in row['fields']:
            if item['field'] in ('price', 'minutes'):
                item.update(source='inferred', reference='Saved coverage note', evidence=[source])
            elif item['field'] == 'days':
                item.update(source='assumed', reference='No weekdays specified')
    model(monkeypatch, changes)
    result = turn(j, 'Yes', history=[dict(role='assistant', content=recap)]).json()
    assert 'ready to review' in result['reply']
    assert not j.row('scheduling_config', j.tenant)
    lines = j.row('tenant_config', j.tenant)['setup_cards']['diary_settings']['lines']
    assert len(lines) == 2 and all(l['status'] == 'proposed' and 'days' not in l['fields'] for l in lines)
    accept_current(j, 'diary_settings')
    saved = j.row('scheduling_config', j.tenant)['service_types']
    assert [(s['name'], s['minutes'], float(s['price']), s['timing']) for s in saved] == [
        (name, minutes, price, 'day') for name, minutes, price in packages]
    next_stop = j.guide_action('next').json()['stop']
    assert next_stop['id'] == 'diary_settings/stay_mode'
    assert next_stop['current_setting'] == 'Appointments'
    context = onboarding_state.load(j.ctx)
    context['cfg']['booking_mode'] = 'stay'
    assert guided_setup.describe(context)['stop']['current_setting'] == 'Arrival to departure'


def test_service_confirmation_asks_for_unstated_price(guide_journey, monkeypatch):
    j = guide_journey
    j.move('diary_settings/service')
    changes = change('diary_settings', 0, [dict(name='service', fields=dict(name='Visit', minutes=60, timing='time', price=40))])
    changes[0]['changes'][0]['fields'][-1].update(source='assumed', reference='Typical price')
    model(monkeypatch, changes, reply='Your service is ready.')
    result = turn(j, 'Yes', history=[dict(role='assistant', content='One hour for a Visit. Shall I propose it?')]).json()
    assert result['reply'] == 'What price should I show for Visit?'
    assert 'diary_settings' not in (j.row('tenant_config', j.tenant).get('setup_cards') or {})
    assert not j.row('scheduling_config', j.tenant)


def test_service_edits_keep_different_activity_answers_isolated(guide_journey,monkeypatch):
    j=guide_journey
    services=[dict(name='Visit A',minutes=30,price=10,timing='time'),dict(name='Visit B',minutes=60,price=20,timing='time')]
    j.execute('insert into scheduling_config(tenant_id,service_types) values(%s,%s)',j.tenant,json.dumps(services))
    j.action('activity',{'service_name':'Visit B'})
    b=next(iter(j.state()['scopes']))
    key=j.answer('service.price',20,scope_type='activity',scope_id=b)
    old=deepcopy(j.state()['answers'][key]);j.move('diary_settings/service')
    seen=model(monkeypatch,change('diary_settings',0,[dict(name='service',fields={'name':'Visit A','minutes':45,'price':15})]))
    response=turn(j,'Visit A takes 45 minutes and costs 15.')
    assert not response.json().get('fallback'),seen[-1].get('synthetic_error') if seen else 'Model not reached'
    a=next(k for k,s in j.state()['scopes'].items() if s['service_name']=='Visit A')
    assert a!=b and j.state()['answers'][key]==old
    assert j.state()['answers'][onboarding_state.key_for('service.duration','activity',a)]['value']==45
    assert str(j.state()['answers'][onboarding_state.key_for('service.price','activity',a)]['value'])=='15'
    accept_current(j,'diary_settings')
    saved=j.row('scheduling_config',j.tenant)['service_types']
    assert next(s for s in saved if s['name']=='Visit A')['minutes']==45
    assert next(s for s in saved if s['name']=='Visit B')['price']==20
    assert j.state()['answers'][key]==old


def test_model_failure_keeps_question_and_typed_false_fallback_needs_no_provider(guide_journey,monkeypatch):
    j=guide_journey;j.move('question.records.relationships');before=j.state()
    async def unavailable(**kwargs):raise RuntimeError('synthetic unavailable')
    monkeypatch.setattr(llm,'create',unavailable)
    response=turn(j,'No separate subjects.')
    assert response.json()['fallback'] is True and j.state()==before
    response=j.http.post('/app/setup/guide/answer',json=dict(revision=before['revision'],stop=before['guide']['current'],state='answered',value=False))
    assert response.status_code==200,response.text
    key=onboarding_state.key_for('records.relationships','organisation','organisation')
    assert j.state()['answers'][key]['value'] is False
    assert j.row('scheduling_config',j.tenant) is None


@pytest.mark.parametrize('stored_intro', [False, True])
def test_saved_voice_bookmark_enters_records_before_cards_load(guide_journey, monkeypatch, stored_intro):
    from app.auth import require_tenant, require_onboarded
    from app.main import app
    from app.security import require_csrf
    j = guide_journey
    seed_reviewed_voice(j)
    j.execute('alter table tenant_config add column if not exists voice_profile_source text')
    j.execute("update tenant_config set voice_profile_source='manual' where tenant_id=%s", j.tenant)
    seed_reviewed_voice(j)
    j.execute('alter table tenant_config add column if not exists voice_profile_source text')
    j.execute('update tenant_config set voice_profile_source=%s where tenant_id=%s', 'manual', j.tenant)
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    if stored_intro:
        state['guide'] = guided_setup.neutral()
    else:
        state.pop('guide')
    onboarding_state.save(j.ctx, context['state'], state)
    app.dependency_overrides.pop(require_onboarded)
    app.dependency_overrides.pop(require_csrf)
    app.dependency_overrides[require_tenant] = lambda: j.ctx
    monkeypatch.setattr(db, 'is_onboarded', lambda *a, **kw: False)

    entry = 'https://testserver/app/setup/guide'
    first = j.http.get(entry, follow_redirects=False)
    assert first.status_code == 200 and 'requestSubmit()' in first.text
    assert 'Start guided setup' not in first.text and 'setup_cards.js' not in first.text
    assert j.http.post(entry, follow_redirects=False).status_code == 403
    token = j.http.cookies.get('bl_csrf')
    before = j.state()['revision']
    result = j.http.post(entry, data={'csrf_token':token}, follow_redirects=False)
    assert result.status_code == 303 and result.headers['location'] == '/app/setup/records', result.text
    assert j.state()['guide']['final_knowledge'] and j.state()['revision'] == before + 1
    assert j.http.get(entry, follow_redirects=False).headers['location'] == result.headers['location']
    assert j.http.post(entry, data={'csrf_token':token}, follow_redirects=False).headers['location'] == result.headers['location']
    assert j.state()['revision'] == before + 1
    cards = j.http.get('/concierge/setup-cards', follow_redirects=False)
    assert cards.status_code == 200 and isinstance(cards.json(), dict)


def test_voice_handoff_starts_records_once_and_resumes_current_question(journey,monkeypatch):
    from app import onboarding
    from app.auth import require_tenant
    from app.main import app
    j=journey;ctx=TenantCtx(j.tenant,j.rpc,'owner')
    app.dependency_overrides[require_tenant]=lambda:ctx
    monkeypatch.setattr(routes,'require_manager',lambda ctx:None)
    onboarded=[]
    monkeypatch.setattr(db,'set_onboarded',lambda *a,**k:onboarded.append(True))
    monkeypatch.setattr(db,'upsert_tenant_config',lambda *a,**k:None)
    monkeypatch.setattr(db,'active_modules',lambda *a,**k:{'scheduling','crm'})
    from app import knowledge_review
    monkeypatch.setattr(knowledge_review,'load',lambda tid:dict(sources=[dict(source='Reviewed facts',content='Confirmed business facts.',mailbox_id=None)],reviews=[],version='saved-facts'))
    before=j.state()
    refused=j.http.post('/onboarding/knowledge/text',data={'content':'','then':'continue'},follow_redirects=False)
    assert refused.status_code==422 and 'Complete Voice' in refused.text
    assert not onboarded and j.state()==before and not j.state().get('guide')
    seed_reviewed_voice(j)
    monkeypatch.setattr(db, 'is_onboarded', lambda *a, **kw: False)
    assert onboarding._prepare_guided_setup(ctx) == '/app/setup/records'
    assert not onboarded and j.state()['guide']['final_knowledge']
    assert j.state()['guide']['current']==guided_setup.CRM_CHOICE
    after=j.state();assert onboarding._prepare_guided_setup(ctx)=='/app/setup/records'
    assert j.state()==after

@pytest.mark.parametrize('assistant', [False, True])
def test_last_settings_review_opens_knowledge_only_after_review(guide_journey, assistant):
    from app import onboarding_contract
    j = guide_journey
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    state['guide'].update(final_knowledge=True, current='finished')
    onboarding_state.save(j.ctx, context['state'], state)

    def finish():
        if assistant:
            return j.http.post('/app/setup/guide/action', json={'stop':'finished', 'operation':'finish',
                                'revision':j.state()['revision']})
        return j.http.post('/app/setup/guide/knowledge', data={'revision':j.state()['revision']},
                           follow_redirects=False)

    assert finish().status_code in (400, 409)
    assert j.state()['guide']['status'] != 'finished'
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    for group in onboarding_contract.group_steps(context['modules'], state=state):
        for section in group['substeps']:
            state['reviews'][section['id']] = {'state':'deferred', 'by':'owner', 'at':onboarding_state.stamp()}
    onboarding_state.save(j.ctx, context['state'], state)
    result = finish()
    if assistant:
        assert result.status_code == 200 and result.json()['stop']['href'] == '/onboarding/knowledge'
    else:
        assert result.status_code == 303 and result.headers['location'] == '/onboarding/knowledge'
    assert j.state()['guide']['status'] == 'finished'


def test_configured_charges_finish_on_last_section_action(guide_journey):
    j = guide_journey
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    last_review = 'review.charges.methods'
    state['guide'].update(final_knowledge=True, current=last_review, manual_review=last_review)
    state['guide']['decisions'][guided_setup.MONEY_CHOICE] = 'needed'
    state['money_assistance'] = dict(mode='track', documents=['payments'])
    for group in guided_setup.contract.group_steps(context['modules'], state=state):
        for section in group['substeps']:
            if section['id'] != 'charges.methods':
                state['reviews'][section['id']] = dict(state='deferred')
    onboarding_state.save(j.ctx, context['state'], state)
    result = j.guide_action('later').json()
    assert result['guide']['status'] == 'finished'
    assert result['stop']['href'] == '/onboarding/knowledge'
    assert j.state()['money_assistance'] == dict(mode='track', documents=['payments'])


def test_old_charges_completion_link_resumes_without_an_extra_write(guide_journey):
    from app import onboarding
    j = guide_journey
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    state['guide'].update(final_knowledge=True, current='finished')
    state['guide']['decisions'][guided_setup.MONEY_CHOICE] = 'deferred'
    for group in guided_setup.contract.group_steps(context['modules'], state=state):
        for section in group['substeps']:
            state['reviews'][section['id']] = dict(state='deferred')
    onboarding_state.save(j.ctx, context['state'], state)
    before = j.state()
    response = j.http.get('/app/setup/charges/complete', follow_redirects=False)
    assert response.status_code == 303 and response.headers['location'] == '/onboarding/knowledge'
    assert onboarding._before_knowledge(j.ctx, {'onboarding_state': before}) is None
    assert j.state() == before


def test_guided_stream_scrolls_without_scrollbar_chrome():
    css=(__import__('pathlib').Path(__file__).resolve().parents[1]/'src/app/static/guided_setup.css').read_text(encoding='utf-8')
    stream=css.split('.guided-stream{')[1].split('}')[0]
    assert 'overflow-y:auto' in stream and 'scrollbar-width:none' in stream
    assert '.guided-stream::-webkit-scrollbar{display:none}' in css


def test_records_question_follows_its_context_and_actions_stay_above_the_composer():
    js=(__import__('pathlib').Path(__file__).resolve().parents[1]/'src/app/static/guided_setup.js').read_text(encoding='utf-8')
    css=(__import__('pathlib').Path(__file__).resolve().parents[1]/'src/app/static/guided_setup.css').read_text(encoding='utf-8')
    assert "parent.insertBefore(navigation,parent.querySelector('#bc-form'))" in js
    assert "stream.appendChild(navigation)" not in js
    assert "var choiceQuestion=stop.kind==='relevance'||stop.kind==='need'" in js
    assert "if(secondary.childElementCount)pinned.push(more)" in js
    assert 'Pause setup' not in js and "e.key==='Escape'" not in js
    nav=css.split('.guided-navigation{')[1].split('}')[0]
    assert 'flex:none' in nav and 'overflow-y:auto' in nav and 'scrollbar-width:none' in nav


def test_empty_guide_section_draws_nothing_above_the_chat():
    css=(__import__('pathlib').Path(__file__).resolve().parents[1]/'src/app/static/guided_setup.css').read_text(encoding='utf-8')
    assert '.guided-question:empty{display:none}' in css


def draft(j,expected=200):
    response=j.http.post('/app/setup/guide/draft',json=dict(revision=j.state()['revision'],stop=j.state()['guide']['current'],operation='draft'))
    assert response.status_code==expected,response.text
    return response.json()


def test_records_page_gets_one_draft_from_business_facts_as_an_ordinary_card(guide_journey,monkeypatch):
    j=guide_journey;j.move('dependants/field')
    assert j.http.get('/app/setup/guide/state').json()['draft'] is True
    proposal=sourced('dependants',0,[dict(name='group',fields={'label':('Property','owner_site'),'cardinality':('many','owner_site')}),
        dict(name='field',fields={'kind':('Property','owner_site'),'label':('Address','owner_site'),'type':('text','assumed'),
            'required':(False,'assumed'),'durability':('once','assumed'),'gate':(False,'assumed')})])
    seen=model(monkeypatch,proposal,reply='I drafted a Property record from your website.')
    result=draft(j)
    assert result['reply']=='I drafted a Property record from your website.' and result['draft'] is False
    card=j.row('tenant_config',j.tenant)['setup_cards']['dependants']
    assert [l['status'] for l in card['lines']]==['proposed','proposed']
    assert card['lines'][1]['reasons']['usual']==['Format','Must be filled in','How long it stays true','Stops a booking when it has run out']
    assert j.state()['guide']['drafts']['dependants']
    calls=len([s for s in seen if 'system' in s])
    again=draft(j)
    assert again['reply']=='' and len([s for s in seen if 'system' in s])==calls


def test_failed_draft_is_marked_once_and_leaves_the_question_usable(guide_journey,monkeypatch):
    j=guide_journey;j.move('booking_details/field')
    async def broken(**kwargs):
        raise RuntimeError('provider down')
    monkeypatch.setattr(llm,'create',broken)
    monkeypatch.setattr(concierge,'client',lambda:None)
    result=draft(j)
    assert result['fallback'] is True and result['draft'] is False
    assert 'booking_details' not in (j.row('tenant_config',j.tenant).get('setup_cards') or {})
    assert j.state()['guide']['current']=='booking_details/field'


def test_any_move_onto_the_diaries_question_reads_its_context_first(guide_journey):
    # On the 24 Oct rig run the owner reached "Your diaries" by Decide later on the
    # last Records question; the diary context was never read and no suggestions came.
    j=guide_journey;j.move('relevance.records.progress')
    state=j.state();state['capabilities'].pop('lifecycle',None);state['guide'].pop('diary',None)
    onboarding_state.save(j.ctx,j.state(),state)
    j.guide_action('relevance','deferred')
    assert j.state()['guide']['current']==guided_setup.DIARY_CHOICE
    j.guide_action('relevance','needed')
    assert j.state()['guide']['current']==guided_setup.DIARIES_STOP
    assert 'context_revision' in j.state()['guide']['diary']


def test_knowledge_entry_and_stale_submit_resume_without_raw_errors(guide_journey):
    j = guide_journey
    j.move('dependants/group')
    before = j.state()
    opened = j.http.get('/app/setup/guide/knowledge', follow_redirects=False)
    assert opened.status_code == 303
    assert opened.headers['location'] == '/onboarding/knowledge'
    stale = j.http.post('/app/setup/guide/knowledge', data={'revision': before['revision'] - 1},
                        follow_redirects=False)
    assert stale.status_code == 303
    assert stale.headers['location'].startswith('/app/')
    assert j.state() == before
