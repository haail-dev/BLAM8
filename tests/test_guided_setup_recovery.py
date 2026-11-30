"""Recovered setup keeps its proposal, owner intent and ordinary write safeguards."""
from copy import deepcopy
from uuid import uuid4

import pytest

from app import setup_draft, setup_card_store, device_sync
from tests.test_guided_setup import cluster, database, journey, guide_journey, model, change, turn, draft, accept_current
from tests.test_setup_save_recovery import synced_journey, seed_cleared_card


def groups(revision):
    return change('dependants', revision, [dict(name='group', fields=dict(label=name, cardinality='many'))
                                          for name in ('Site', 'Resident', 'Contractor')])


def test_recovered_group_only_card_accepts_without_inventing_fields(synced_journey, monkeypatch):
    j = synced_journey
    j.move('dependants/group')
    seed_cleared_card(j, revisions=4)
    calls = model(monkeypatch, groups(4))
    turn(j, 'Keep many Sites, Residents and Contractors per customer.')
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    assert card['revision'] == 5
    # Loading the old card must recompute previews rather than trust its old
    # minimum-field diagnostics. No write or fresh model request is needed.
    j.execute("update tenant_config set setup_cards=jsonb_set(setup_cards,'{dependants,lines,0,problems}',%s::jsonb) where tenant_id=%s",
              '["Each subject kind needs between one and ten details."]', j.tenant)
    read = j.http.get('/concierge/setup-cards').json()
    assert not read['views']['dependants']['all'].get('error')
    before = j.state()
    body = dict(revision=card['revision'], ids=[l['id'] for l in card['lines']],
                settings_version=read['views']['dependants']['all']['settings_version'],
                continue_from=before['guide']['current'])
    headers = j.headers()
    accepted = j.http.post('/concierge/setup-cards/dependants/accept', json=body, headers=headers)
    assert accepted.status_code == 200, accepted.text
    assert j.http.post('/concierge/setup-cards/dependants/accept', json=body, headers=headers).content == accepted.content
    rows = j.query('select label,cardinality,fields from requirement_groups where tenant_id=%s order by label', j.tenant, all=True)
    assert rows == [('Contractor','many',[]), ('Resident','many',[]), ('Site','many',[])]
    assert len(calls) == 1
    state = j.http.get('/app/setup/guide/state').json()
    assert state['stop']['id'] != 'dependants/group' and not state['pending']
    assert accepted.json()['next_href'] == state['stop']['href']
    assert j.state()['guide']['decisions']['dependants/group'] == 'applied'


@pytest.mark.parametrize('committed', [False, True])
@pytest.mark.parametrize('history', [0, 4])
def test_failed_save_reload_never_generates_another_automatic_draft(synced_journey, monkeypatch, committed, history):
    from app.auth import require_tenant, require_onboarded
    from app.main import app
    j = synced_journey
    monkeypatch.setitem(app.dependency_overrides, require_tenant, app.dependency_overrides[require_onboarded])
    j.move('dependants/group')
    if history:
        seed_cleared_card(j, revisions=history)
    question = 'Keep many Sites per customer.'
    workspace = j.http.get('/device-sync/flow').json()
    saved = j.http.post('/device-sync/flow', json=dict(operation=str(uuid4()), revision=workspace['revision'],
        patch=dict(path='/app/diary/dependants', messages=[dict(role='user',content=question,guide_stop='dependants/group')])))
    assert saved.status_code == 200, saved.text
    calls = model(monkeypatch, groups(history))
    original = j.rpc.execute
    writes = []
    def uncertain(name, args):
        if name == 'save_onboarding_state':
            writes.append(deepcopy(args))
            if committed:
                original(name, args)
            raise TimeoutError('Response lost')
        return original(name, args)
    with monkeypatch.context() as lost:
        lost.setattr(j.rpc, 'execute', uncertain)
        body = dict(revision=j.state()['revision'], stop='dependants/group', question=question,
                    path='/app/diary/dependants', history=[])
        headers = j.headers()
        first = j.http.post('/app/setup/guide/turn', json=body, headers=headers)
        assert first.status_code == (200 if committed else 503), first.text
        assert j.http.post('/app/setup/guide/turn', json=body, headers=headers).content == first.content
    before = j.row('tenant_config', j.tenant)
    for _ in range(2):
        j.http.get('/app/setup/guide/state').raise_for_status()
        assert draft(j)['reply'] == ''
    assert j.row('tenant_config', j.tenant) == before
    assert len(calls) == len(writes) == 1
    assert j.query('select count(*) from requirement_groups where tenant_id=%s', j.tenant) == (0,)
    assert j.query("select count(*) from setup_card_revisions where tenant_id=%s and page='dependants'", j.tenant) == (history + int(committed),)


def test_history_anchor_suppresses_draft_but_not_independent_later_question(guide_journey):
    j = guide_journey
    j.move('dependants/group')
    seed_cleared_card(j, revisions=4)
    state = j.http.get('/app/setup/guide/state').json()
    assert not state['draft']
    before = j.row('tenant_config', j.tenant)
    assert draft(j)['reply'] == ''
    assert j.row('tenant_config', j.tenant) == before
    context = dict(guide=dict(decisions={'dependants/group':'applied'}))
    stop = dict(id='dependants/field', kind='decision', page='dependants', catalogue=['dependants/field'])
    cards = setup_card_store.load_all(j.tenant, client=j.rpc)
    assert setup_draft.draftable(context, stop, cards)
    assert not setup_draft.has_owner_turn([dict(role='user', content='Sites', guide_stop='dependants/group')], context, stop)
    context['answers'] = {'a':dict(question='setting.dependants.field', state='answered')}
    assert not setup_draft.draftable(context, stop, cards)


def test_unavailable_saved_conversation_fails_before_paid_draft(synced_journey, monkeypatch):
    j = synced_journey
    j.move('dependants/group')
    calls = model(monkeypatch, groups(0))
    def unavailable(*args):
        raise TimeoutError('Unavailable')
    monkeypatch.setattr(device_sync, 'read', unavailable)
    before = j.row('tenant_config', j.tenant)
    draft(j, expected=503)
    assert calls == [] and j.row('tenant_config', j.tenant) == before
