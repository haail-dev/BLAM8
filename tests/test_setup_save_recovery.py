"""Recovery uses real immutable receipts and SQL locks, never another model probe."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException
from app import onboarding_state, setup_cards, setup_card_store
from tests.test_guided_setup import (
    cluster, database, journey, guide_journey, model, change, turn, accept_current,
)

ROOT = Path(__file__).resolve().parents[1]
FORWARD = ROOT / 'db/migrations/20261130_setup_save_recovery.sql'
ROLLBACK = ROOT / 'db/migrations/20261130_setup_save_recovery.rollback.sql'


@pytest.fixture
def synced_journey(guide_journey, monkeypatch):
    from fastapi import Request, Response
    from app import db, device_sync as sync
    from app.auth import TenantCtx, require_onboarded
    from app.main import app
    from tests.test_device_sync import Store
    j = guide_journey
    j.execute((ROOT / 'db/migrations/20261020_device_sync.sql').read_text())
    user = str(uuid4())
    ctx = TenantCtx(j.tenant, None, user)
    async def auth(request: Request, response: Response):
        return ctx
    async def csrf(request: Request):
        return None
    class Combined(Store):
        def rpc(self, name, args):
            if name in ('save_onboarding_state', 'change_setup_card', 'read_setup_cards', 'read_onboarding_operation'):
                return j.rpc.rpc(name, args)
            return super().rpc(name, args)
    monkeypatch.setattr(db, 'db', lambda: Combined(((j.rpc.driver, j.rpc.dsn), j.tenant, user)))
    monkeypatch.setattr(sync, 'require_tenant', auth)
    monkeypatch.setattr(sync, 'require_csrf_header', csrf)
    monkeypatch.setattr(sync.settings, 'device_sync_enabled', True)
    app.dependency_overrides[require_onboarded] = auth
    def headers():
        state = sync.read(ctx, 'flow')
        return {'X-Blam8-Operation': str(uuid4()), 'X-Blam8-Revision': str(state['revision']),
                'X-Blam8-Channel': 'flow'}
    j.headers = headers
    return j


def seed_cleared_card(j, revisions=1):
    patch = dict(op='append', name='group', fields=dict(label='Previous item', cardinality='many'),
                 sources={k: dict(kind='owner_said', reference='Synthetic prior run')
                          for k in ('label', 'cardinality')})
    old = setup_cards.change('dependants', None, 0, 'old-turn', [patch])
    setup_card_store.save(j.tenant, 'dependants', 0, old, client=j.rpc)
    previous = old
    for revision in range(1, revisions):
        previous = setup_cards.change('dependants', previous, revision, 'old-turn', [
            {**patch, 'fields': dict(label=f'Previous item {revision + 1}', cardinality='many')}])
        setup_card_store.save(j.tenant, 'dependants', revision, previous, client=j.rpc)
    j.execute("update tenant_config set setup_cards='{}' where tenant_id=%s", j.tenant)
    return old


def test_cleared_cards_resume_above_history_without_reviving_old_proposals(guide_journey, monkeypatch):
    j = guide_journey
    j.move('dependants/field')
    old = seed_cleared_card(j, revisions=4)
    before = j.row('tenant_config', j.tenant)
    anchor = setup_card_store.load(j.tenant, 'dependants', client=j.rpc)
    assert anchor['revision'] == 4 and anchor['lines'] == [] and anchor['status'] == 'left'
    assert j.row('tenant_config', j.tenant) == before  # reading recovery metadata writes nothing
    calls = model(monkeypatch, change('dependants', 4, [
        dict(name='group', fields=dict(label='Asset', cardinality='many')),
        dict(name='field', fields=dict(kind='Asset', label='Reference', type='text',
                                     required=False, durability='once', gate=False, hint='')),
    ]))
    turn(j, 'Each customer can have many Assets, each with an optional text Reference kept once.')
    proposal = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    assert proposal['revision'] == 5 and proposal['id'] != old['id']
    accepted = accept_current(j, 'dependants')
    assert accepted['revision'] == 6
    assert j.query('select count(*) from requirement_groups where tenant_id=%s', j.tenant) == (1,)
    assert j.query("select card from setup_card_revisions where tenant_id=%s and page='dependants' and revision=1",
                   j.tenant)[0] == old
    assert len(calls) == 1


def test_history_revision_is_checked_atomically_for_competing_new_cards(guide_journey):
    j = guide_journey
    old = seed_cleared_card(j)
    anchor = setup_card_store.load(j.tenant, 'dependants', client=j.rpc)
    patch = dict(op='append', name='group', fields=dict(label='Asset', cardinality='many'),
                 sources={k: dict(kind='owner_said', reference='Synthetic answer') for k in ('label', 'cardinality')})
    candidates = [setup_cards.change('dependants', anchor, 1, str(uuid4()), [patch]) for _ in range(2)]
    def save(card):
        try:
            setup_card_store.save(j.tenant, 'dependants', 1, card, client=j.rpc)
            return 'saved'
        except setup_cards.Stale:
            return 'stale'
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, candidates)) == ['saved', 'stale']
    assert j.query("select count(*) from setup_card_revisions where tenant_id=%s and page='dependants'", j.tenant) == (2,)
    assert j.query("select card from setup_card_revisions where tenant_id=%s and page='dependants' and revision=1",
                   j.tenant)[0] == old
    assert setup_card_store.load_all(j.other, client=j.rpc) == {}


def test_recovery_reads_preserve_tenant_isolation_and_private_operation_receipts(guide_journey):
    j = guide_journey
    seed_cleared_card(j)
    assert setup_card_store.load_all(str(uuid4()), client=j.rpc) == {}
    with j.rpc.driver.connect(j.rpc.dsn, autocommit=True) as conn:
        for role in ('anon', 'authenticated'):
            assert not conn.execute("select has_function_privilege(%s,'read_onboarding_operation(uuid,bigint,text)','EXECUTE')",
                                    (role,)).fetchone()[0]
        assert conn.execute("select has_function_privilege('service_role','read_onboarding_operation(uuid,bigint,text)','EXECUTE')").fetchone()[0]
        # Supply the tenant-config RLS policy omitted by this minimal fixture.
        conn.execute('begin')
        try:
            conn.execute('alter table tenant_config enable row level security')
            conn.execute('create policy recovery_test_read on tenant_config for select using (tenant_id in (select auth_tenant_ids()))')
            conn.execute('grant select on tenant_config,setup_card_revisions to authenticated')
            conn.execute("select set_config('test.tenant',%s,true)", (j.other,))
            conn.execute('set local role authenticated')
            assert conn.execute('select read_setup_cards(%s)', (j.tenant,)).fetchone()[0] == {}
            conn.execute("select set_config('test.tenant',%s,true)", (j.tenant,))
            assert conn.execute('select read_setup_cards(%s)', (j.tenant,)).fetchone()[0]['dependants']['revision'] == 1
        finally:
            conn.execute('rollback')


@pytest.mark.parametrize('committed', [False, True])
def test_uncertain_save_checks_the_original_receipt_without_retry(guide_journey, monkeypatch, committed):
    j = guide_journey
    before = j.state()
    after = deepcopy(before)
    after['last_action'] = dict(id=str(uuid4()), operation='guide', by='owner')
    original = j.rpc.execute
    writes = []
    def interrupted(name, args):
        if name == 'save_onboarding_state':
            writes.append(deepcopy(args))
            if committed:
                original(name, args)
            raise TimeoutError('Synthetic lost response')
        return original(name, args)
    monkeypatch.setattr(j.rpc, 'execute', interrupted)
    if committed:
        assert onboarding_state.save(j.ctx, before, after) == after
        assert j.state() == after
    else:
        with pytest.raises(HTTPException) as error:
            onboarding_state.save(j.ctx, before, after)
        assert error.value.status_code == 503
        assert j.state() == before
    assert len(writes) == 1


def test_unrelated_later_receipt_cannot_confirm_failed_operation(guide_journey, monkeypatch):
    j = guide_journey
    before = j.state()
    requested = deepcopy(before)
    requested['last_action'] = dict(id=str(uuid4()), operation='guide')
    unrelated = deepcopy(before)
    unrelated['last_action'] = dict(id=str(uuid4()), operation='guide')
    onboarding_state.save(j.ctx, before, unrelated)
    with pytest.raises(HTTPException) as error:
        onboarding_state.save(j.ctx, before, requested)
    assert error.value.status_code == 409
    assert j.state() == unrelated


def test_original_committed_receipt_survives_a_later_unrelated_save(guide_journey):
    j = guide_journey
    before = j.state()
    original = deepcopy(before)
    original['last_action'] = dict(id=str(uuid4()), operation='guide')
    onboarding_state.save(j.ctx, before, original)
    later = deepcopy(original)
    later['last_action'] = dict(id=str(uuid4()), operation='guide')
    onboarding_state.save(j.ctx, original, later)
    assert onboarding_state._confirmed_operation(j.ctx, original)
    assert j.state() == later
    mismatched = deepcopy(original)
    mismatched['last_action']['id'] = later['last_action']['id']
    assert not onboarding_state._confirmed_operation(j.ctx, mismatched)


def test_recovery_migration_replay_and_rollback_preserve_history(guide_journey):
    j = guide_journey
    old = seed_cleared_card(j)
    def history():
        return j.query('select jsonb_agg(to_jsonb(r) order by page,revision) from setup_card_revisions r where tenant_id=%s',
                       j.tenant)[0]
    original = history()
    j.execute(FORWARD.read_text())
    j.execute(ROLLBACK.read_text())
    j.execute(ROLLBACK.read_text())
    j.execute(FORWARD.read_text())
    assert history() == original
    assert j.row('tenant_config', j.tenant)['setup_cards'] == {}
    assert setup_card_store.load(j.tenant, 'dependants', client=j.rpc)['revision'] == old['revision']


@pytest.mark.parametrize('committed', [False, True])
def test_uncertain_turn_replay_never_runs_the_model_or_card_write_twice(synced_journey, monkeypatch, committed):
    j = synced_journey
    j.move('dependants/field')
    seed_cleared_card(j)
    calls = model(monkeypatch, change('dependants', 1, [
        dict(name='group', fields=dict(label='Asset', cardinality='many')),
        dict(name='field', fields=dict(kind='Asset', label='Reference', type='text',
                                     required=False, durability='once', gate=False, hint='')),
    ]))
    description = j.http.get('/app/setup/guide/state').json()
    body = dict(revision=j.state()['revision'], stop=j.state()['guide']['current'],
                question='Keep many Assets with an optional Reference.', path=description['stop']['href'].split('#')[0], history=[])
    before = j.state()
    original = j.rpc.execute
    writes = []
    def interrupted(name, args):
        if name == 'save_onboarding_state':
            writes.append(deepcopy(args))
            if committed:
                original(name, args)
            raise TimeoutError('Synthetic lost database response')
        return original(name, args)
    monkeypatch.setattr(j.rpc, 'execute', interrupted)
    headers = j.headers()
    first = j.http.post('/app/setup/guide/turn', json=body, headers=headers)
    assert first.status_code == (200 if committed else 503), first.text
    # The transport loses first; resubmitting the exact operation reads its receipt.
    replay = j.http.post('/app/setup/guide/turn', json=body, headers=headers)
    assert replay.status_code == first.status_code and replay.content == first.content
    assert len(calls) == len(writes) == 1
    assert j.query('select count(*) from requirement_groups where tenant_id=%s', j.tenant) == (0,)
    assert j.query('select count(*) from setup_card_revisions where tenant_id=%s', j.tenant) == (2 if committed else 1,)
    if not committed:
        assert j.state() == before
    # A reused operation with different content must never enter the handler.
    wrong = j.http.post('/app/setup/guide/turn', json={**body, 'question': 'Different answer'}, headers=headers)
    assert wrong.status_code == 409 and len(calls) == 1


@pytest.mark.parametrize('committed', [False, True])
def test_uncertain_acceptance_replay_preserves_settings_and_next_readiness(synced_journey, monkeypatch, committed):
    j = synced_journey
    j.move('dependants/field')
    calls = model(monkeypatch, change('dependants', 0, [
        dict(name='group', fields=dict(label='Asset', cardinality='many')),
        dict(name='field', fields=dict(kind='Asset', label='Reference', type='text',
                                     required=False, durability='once', gate=False, hint='')),
    ]))
    turn(j, 'Keep many Assets with an optional Reference.')
    card = j.row('tenant_config', j.tenant)['setup_cards']['dependants']
    ids = [line['id'] for line in card['lines']]
    preview = j.http.post('/concierge/setup-cards/dependants/preview', json=dict(revision=card['revision'], ids=ids))
    assert preview.status_code == 200, preview.text
    body = dict(revision=card['revision'], ids=ids, settings_version=preview.json()['settings_version'],
                continue_from=j.state()['guide']['current'])
    before = j.state()
    original = j.rpc.execute
    writes = []
    def interrupted(name, args):
        if name == 'save_onboarding_state':
            writes.append(deepcopy(args))
            if committed:
                original(name, args)
            raise TimeoutError('Synthetic lost database response')
        return original(name, args)
    monkeypatch.setattr(j.rpc, 'execute', interrupted)
    headers = j.headers()
    first = j.http.post('/concierge/setup-cards/dependants/accept', json=body, headers=headers)
    assert first.status_code == (200 if committed else 503), first.text
    replay = j.http.post('/concierge/setup-cards/dependants/accept', json=body, headers=headers)
    assert replay.status_code == first.status_code and replay.content == first.content
    assert len(calls) == len(writes) == 1
    assert j.query('select count(*) from requirement_groups where tenant_id=%s', j.tenant) == (1 if committed else 0,)
    assert j.query('select count(*) from setup_card_revisions where tenant_id=%s', j.tenant) == (2 if committed else 1,)
    state = j.http.get('/app/setup/guide/state').json()
    if committed:
        assert state['stop']['id'] != before['guide']['current']
        assert first.json()['next_href'] == state['stop']['href']
        assert not state['pending']
    else:
        assert j.state() == before and state['pending']
