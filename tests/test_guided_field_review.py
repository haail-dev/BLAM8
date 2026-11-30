"""Current record field review uses real cards, SQL CAS and synthetic model transport."""
from copy import deepcopy
import json
from uuid import uuid4
from types import SimpleNamespace

import pytest
from app import onboarding_state, setup_cards, guided_setup_routes, record_field_picker
from tests.test_guided_setup import cluster, database, journey, guide_journey, model, change, turn
from tests.test_setup_save_recovery import synced_journey

STOP = record_field_picker.STOP


def seed_fields(j):
    from tests.test_setup_forms_database import FORWARD
    j.execute('alter table requirement_instances add column if not exists data jsonb, add column if not exists archived_at timestamptz')
    j.execute(FORWARD.read_text(encoding='utf-8'))
    original_rpc = j.rpc.rpc
    j.rpc.rpc = lambda name, args: (SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
                                   if name == 'setup_form_snapshot' else original_rpc(name, args))
    j.execute('insert into scheduling_config(tenant_id,booking_mode,intake_fields) values(%s,%s,%s::jsonb)',
              j.tenant, 'appointment', json.dumps([dict(label='Existing booking answer', required=True)]))
    identities = {}
    for index, label in enumerate(('Site', 'Occupant', 'Supplier')):
        identity = identities[label] = str(uuid4())
        fields = [dict(key='property_address', label='Property address', type='text', required=False)] if index == 0 else []
        j.execute('insert into requirement_groups(id,tenant_id,label,cardinality,display_order,fields) values(%s,%s,%s,%s,%s,%s::jsonb)',
                  identity, j.tenant, label, 'many', index, json.dumps(fields))
    j.move(STOP)
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    state['guide']['field_picker_round'] = {identities['Site']: 'needed'}
    onboarding_state.save(j.ctx, context['state'], state)
    return identities


def proposed_fields(kind='Occupant'):
    return change('dependants', 0, [dict(name='field', fields=dict(kind=kind, label=label,
        type='text', durability='once', required=False, gate=False, hint=''))
        for label in ('Phone number', 'Access instructions')])


def historic_proposal(j, monkeypatch):
    # Preserve the old persisted diagnostic and held status, not a manufactured
    # ready card. Only the old refresh input is simulated; writers stay real.
    with monkeypatch.context() as old:
        refresh = setup_cards.refresh
        old.setattr(setup_cards, 'refresh', lambda card, saved=None: refresh(card))
        calls = model(old, proposed_fields())
        turn(j, 'Keep optional phone and access details supplied by the occupant.')
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    assert all(line['status'] == 'held' and 'verified saved settings' in line['problems'][0] for line in card['lines'])
    return calls


def accept_body(j, ids=None):
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    ids = ids or [line['id'] for line in card['lines'] if line['status'] in ('held', 'proposed')]
    preview = j.http.post('/concierge/setup-cards/dependants/preview', json=dict(revision=card['revision'], ids=ids))
    assert preview.status_code == 200, preview.text
    return dict(revision=card['revision'], ids=ids, settings_version=preview.json()['settings_version'], continue_from=STOP)


def groups(j):
    return j.query('select id,label,fields from requirement_groups where tenant_id=%s order by display_order', j.tenant, all=True)


@pytest.mark.parametrize('clarify,choice', [(False,'unanswered'),(True,'unanswered'),(False,'needed')])
def test_field_chat_attaches_review_and_accepts_once(guide_journey, monkeypatch, clarify, choice):
    j = guide_journey
    ids = seed_fields(j)
    before = groups(j)
    schedule = j.row('scheduling_config', j.tenant)
    if clarify:
        questions = model(monkeypatch, [], reply='Should these be optional record details?')
        clarification = turn(j, 'Keep their phone number and access instructions.').json()
        assert clarification['field_picker']['label'] == 'Occupant'
        assert len(questions) == 1
    calls = model(monkeypatch, proposed_fields(), guide_choice=choice)
    answer = turn(j, 'Keep both as optional record details; booking requirements are separate.').json()
    assert answer['stop']['id'] == STOP and not answer['guide_advanced']
    assert answer['field_picker']['label'] == 'Occupant'
    assert len(answer['field_picker']['review']['ids']) == 2
    assert answer['pending']['page'] == 'dependants'
    assert groups(j) == before
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    assert all(not line['problems'] for line in card['lines'])
    revision = j.state()['revision']
    request = accept_body(j)
    accepted = j.http.post('/concierge/setup-cards/dependants/accept', json=request)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()['next_href'] == '/app/crm/fields'
    after = groups(j)
    assert after[0] == before[0] and after[2] == before[2]
    assert after[1][:2] == before[1][:2]
    assert [field['label'] for field in after[1][2]] == ['Phone number', 'Access instructions']
    assert all(not field['required'] and not field['gate'] for field in after[1][2])
    unchanged = ('booking_mode', 'intake_fields', 'intake_configured_at', 'booking_setting_review',
                 'service_types', 'resource_types')
    assert {key: j.row('scheduling_config', j.tenant).get(key) for key in unchanged} == {key: schedule.get(key) for key in unchanged}
    assert j.state()['revision'] == revision + 1
    assert j.state()['guide']['field_picker_round'][ids['Occupant']] == 'needed'
    for _ in range(2):
        restored = j.http.get('/app/setup/guide/state').json()
        assert restored['field_picker']['label'] == 'Supplier'
    assert j.http.post('/concierge/setup-cards/dependants/accept', json=request).status_code == 409
    assert groups(j) == after and len(calls) == 1


def test_old_held_review_recovers_without_write_and_exact_operation_replays(synced_journey, monkeypatch):
    j = synced_journey
    seed_fields(j)
    calls = historic_proposal(j, monkeypatch)
    before = j.row('tenant_config', j.tenant)
    for _ in range(2):
        state = j.http.get('/app/setup/guide/state').json()
        assert state['field_picker']['review']['card_id'] == before['setup_cards']['dependants']['id']
        assert state['pending']['revision'] == before['setup_cards']['dependants']['revision']
        assert j.http.get('/concierge/setup-cards').json()['views']['dependants']['all'].get('error') is None
    assert j.row('tenant_config', j.tenant) == before
    current = state['field_picker']
    assert j.http.post('/app/setup/guide/field-options', json=dict(revision=state['revision'], group=current['group'],
        version=current['version'])).status_code == 409
    request, headers = accept_body(j), j.headers()
    response = j.http.post('/concierge/setup-cards/dependants/accept', json=request, headers=headers)
    assert response.status_code == 200, response.text
    saved = j.state(), groups(j), j.row('tenant_config', j.tenant)['setup_cards']
    replay = j.http.post('/concierge/setup-cards/dependants/accept', json=request, headers=headers)
    assert replay.status_code == 200 and replay.json() == response.json()
    assert (j.state(), groups(j), j.row('tenant_config', j.tenant)['setup_cards']) == saved
    assert len(calls) == 1
    assert j.http.get('/app/setup/guide/state').json()['field_picker']['label'] == 'Supplier'


def test_edit_and_defer_retains_proposal_without_accepting(guide_journey, monkeypatch):
    from app import db
    monkeypatch.setattr(db, 'get_member', lambda *a, **kw: {'role': 'owner'})
    j = guide_journey
    identities = seed_fields(j)
    calls = historic_proposal(j, monkeypatch)
    before = groups(j)
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    edited = j.http.post('/concierge/setup-cards/dependants/changes', json=dict(revision=card['revision'],
        changes=[dict(op='set', id=card['lines'][0]['id'], fields=dict(label='Contact phone'),
            sources=dict(label=dict(kind='owner_said', reference='Owner edited the proposed label')))]))
    assert edited.status_code == 200, edited.text
    state = j.http.get('/app/setup/guide/state').json()
    assert state['field_picker']['review']['ids'] == [line['id'] for line in card['lines']]
    current = state['field_picker']
    from app import setup_forms
    body = dict(revision=state['revision'], group=current['group'], version=current['version'],
                settings_snapshot=json.dumps(setup_forms.load(j.ctx, 'crm_fields')), choice='off', fields={})
    assert j.http.post('/app/setup/guide/record-fields', json=body).status_code == 409
    body['choice'] = 'deferred'
    response = j.http.post('/app/setup/guide/record-fields', json=body)
    assert response.status_code == 200, response.text
    assert j.state()['guide']['field_picker_round'][identities['Occupant']] == 'deferred'
    assert groups(j) == before and len(calls) == 1
    assert j.http.get('/app/setup/guide/state').json()['field_picker']['label'] == 'Supplier'
    assert all(line['status'] == 'held' for line in j.row('tenant_config', j.tenant)['setup_cards']['dependants']['lines'])


def test_missing_group_cannot_be_accepted(guide_journey, monkeypatch):
    j = guide_journey
    seed_fields(j)
    model(monkeypatch, proposed_fields('Unsaved kind'))
    turn(j, 'Keep optional details on that kind.')
    state = j.http.get('/app/setup/guide/state').json()
    assert 'review' not in state['field_picker']
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    preview = j.http.post('/concierge/setup-cards/dependants/preview', json=dict(revision=card['revision'],
        ids=[line['id'] for line in card['lines']]))
    assert preview.status_code == 422
    assert all(not row[2] for row in groups(j)[1:])


def test_changed_settings_require_explicit_review_without_model(guide_journey, monkeypatch):
    j = guide_journey
    identities = seed_fields(j)
    calls = historic_proposal(j, monkeypatch)
    request = accept_body(j)
    j.execute('update requirement_groups set label_plural=%s where id=%s', 'Saved occupants', identities['Occupant'])
    assert j.http.post('/concierge/setup-cards/dependants/accept', json=request).status_code == 409
    # Even a new preview cannot silently replace the linked proposal's snapshot.
    assert j.http.post('/concierge/setup-cards/dependants/accept', json=accept_body(j)).status_code == 409
    j.guide_action('refresh_preview')
    assert j.http.post('/concierge/setup-cards/dependants/accept', json=accept_body(j)).status_code == 200
    assert len(calls) == 1
    assert j.query('select label_plural from requirement_groups where id=%s', identities['Occupant']) == ('Saved occupants',)


def test_last_record_acceptance_completes_round_in_one_commit(guide_journey, monkeypatch):
    j = guide_journey
    identities = seed_fields(j)
    j.execute('delete from requirement_groups where id=%s', identities['Supplier'])
    calls = historic_proposal(j, monkeypatch)
    before = j.state()['revision']
    response = j.http.post('/concierge/setup-cards/dependants/accept', json=accept_body(j))
    assert response.status_code == 200, response.text
    assert response.json()['next_href'] == '/app/crm/settings'
    restored = j.http.get('/app/setup/guide/state').json()
    assert restored['stop']['id'] == 'relevance.records.progress'
    assert j.state()['revision'] == before + 1 and len(calls) == 1
    assert 'field_picker_round' not in j.state()['guide']
    assert j.state()['reviews']['records.information']['state'] == 'reviewed'
