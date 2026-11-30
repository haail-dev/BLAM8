"""Unchanged field suggestions reuse durable results; no provider or live tenant."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app import db, llm, concierge, usage, setup_draft
from tests.test_guided_setup import cluster, database, journey, guide_journey

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'db/migrations/20261130172502_setup_field_suggestions.sql'
PATH = '/app/setup/guide/field-options'


@pytest.fixture
def fields(guide_journey, monkeypatch):
    from tests.test_setup_forms_database import FORWARD
    j = guide_journey
    j.execute(FORWARD.read_text())
    original = j.rpc.rpc
    monkeypatch.setattr(j.rpc, 'rpc', lambda name, args: SimpleNamespace(execute=lambda: j.rpc.execute(name, args))
                        if name == 'setup_form_snapshot' else original(name, args))
    j.move('relevance.records.information')
    j.execute('alter table tenant_config add column if not exists business_brief text')
    j.execute('update tenant_config set business_brief=%s where tenant_id=%s',
              'We service equipment and track its serial number.', j.tenant)
    j.body = dict(revision=j.state()['revision'], group='', version='')
    j.calls = []
    j.generated = [dict(scope='contact', label='Reference', signal_id='business:business_brief')]
    async def create(**kwargs):
        j.calls.append(kwargs)
        if hasattr(j, 'entered'):
            j.entered.set()
            await asyncio.to_thread(j.release.wait, 10)
        if hasattr(j, 'failure'):
            raise RuntimeError('synthetic provider failure')
        return SimpleNamespace(model='stub', usage={}, content=[
            SimpleNamespace(type='text', text=json.dumps(dict(options=j.generated)))])
    monkeypatch.setattr(llm, 'create', create)
    monkeypatch.setattr(concierge, 'client', lambda: None)
    monkeypatch.setattr(usage, 'record_anthropic', lambda *a, **k: None)
    return j


def test_route_reuses_success_without_answer_or_settings_writes_and_checks_revision(fields):
    j = fields
    before = deepcopy(j.state())
    first = j.http.post(PATH, json=j.body)
    second = j.http.post(PATH, json=j.body)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == {'options': {
        'contact': [{'label': 'Reference', 'origin': 'inferred'}], 'company': [], 'deal': []}}
    assert len(j.calls) == 1
    assert j.state() == before
    assert j.query('select count(*) from crm_field_definitions where tenant_id=%s', j.tenant) == (0,)
    assert j.http.post(PATH, json={**j.body, 'revision': 0}).status_code == 409
    assert j.http.post(PATH, json={**j.body, 'group': 'another-question'}).status_code == 409
    assert len(j.calls) == 1


def test_concurrent_distinct_requests_claim_once_and_later_reuse(fields):
    j = fields
    j.entered, j.release = Event(), Event()
    with ThreadPoolExecutor(2) as pool:
        original = pool.submit(j.http.post, PATH, json=j.body)
        try:
            assert j.entered.wait(10)
            competing = j.http.post(PATH, json=j.body)
            assert competing.status_code == 503
            assert len(j.calls) == 1
        finally:
            j.release.set()
        first = original.result(timeout=10)
    assert first.status_code == 200
    assert j.http.post(PATH, json=j.body).json() == first.json()
    assert len(j.calls) == 1


def test_changed_evidence_generates_fresh_but_ui_revision_does_not(fields):
    j = fields
    assert j.http.post(PATH, json=j.body).status_code == 200
    j.execute('update tenant_config set business_brief=%s where tenant_id=%s',
              'We service equipment and keep the customer service reference.', j.tenant)
    assert j.http.post(PATH, json=j.body).status_code == 200
    assert len(j.calls) == 2
    j.move('relevance.records.information')
    j.body['revision'] = j.state()['revision']
    assert j.http.post(PATH, json=j.body).status_code == 200
    assert len(j.calls) == 2


def test_successful_empty_options_are_reused(fields):
    j = fields
    j.generated = []
    j.execute("insert into crm_field_definitions(tenant_id,entity,key,label,field_type) values(%s,'contact','phone','Phone','text')", j.tenant)
    first = j.http.post(PATH, json=j.body)
    assert first.status_code == 200
    assert first.json() == {'options': {'contact': [], 'company': [], 'deal': []}}
    assert j.http.post(PATH, json=j.body).json() == first.json()
    assert len(j.calls) == 1


@pytest.mark.parametrize('failure', ['provider', 'malformed'])
def test_failures_stay_unavailable_and_never_become_cached_empty_success(fields, failure):
    j = fields
    if failure == 'provider':
        j.failure = True
    else:
        j.generated = [{'bad': 'shape'}]
    for _ in range(2):
        response = j.http.post(PATH, json=j.body)
        assert response.status_code == 503
        assert 'unavailable' in response.json()['detail']
    assert len(j.calls) == 1
    assert j.query('select status,result from setup_field_suggestions where tenant_id=%s', j.tenant) == ('failed', None)


def test_storage_tenant_question_isolation_and_concurrent_database_claims(guide_journey):
    j = guide_journey
    def claim(tenant, question, token):
        return j.rpc.execute('claim_setup_field_options', dict(
            p_tenant=tenant,p_question=question,p_input_hash='a'*64,p_claim=token)).data
    tokens = [str(uuid4()), str(uuid4())]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda token: claim(j.tenant, 'question', token), tokens))
    assert sum(result['owned'] for result in results) == 1
    winner = next(result['claim_id'] for result in results if result['owned'])
    with pytest.raises(Exception):
        j.rpc.execute('finish_setup_field_options', dict(p_tenant=j.tenant,p_question='question',
            p_input_hash='a'*64,p_claim=str(uuid4()),p_result={'contact': []}))
    j.rpc.execute('finish_setup_field_options', dict(p_tenant=j.tenant,p_question='question',
        p_input_hash='a'*64,p_claim=winner,p_result={'contact': []}))
    assert claim(j.tenant, 'question', str(uuid4()))['result'] == {'contact': []}
    assert claim(j.other, 'question', str(uuid4()))['owned']
    assert claim(j.tenant, 'other-question', str(uuid4()))['owned']


@pytest.mark.parametrize('committed', [False, True])
def test_uncertain_result_save_checks_same_claim_without_model_retry(fields, monkeypatch, committed):
    j = fields
    original = j.rpc.execute
    def uncertain(name, args):
        if name == 'finish_setup_field_options':
            if committed:
                original(name, args)
            raise RuntimeError('lost result response')
        return original(name, args)
    monkeypatch.setattr(j.rpc, 'execute', uncertain)
    first = j.http.post(PATH, json=j.body)
    second = j.http.post(PATH, json=j.body)
    assert first.status_code == second.status_code == (200 if committed else 503)
    assert len(j.calls) == 1


def test_identity_tracks_relevant_inputs_and_question_but_ignores_bookkeeping():
    pack = dict(signals=[dict(id='business:business_brief', kind='business', trust='owner_submitted', text='Owner facts')],
                gaps=[],date_sources=[],evidence_revision='one')
    current = dict(group='one', label='Equipment')
    key = setup_draft.field_options_identity(pack, current, {})
    assert setup_draft.field_options_identity({**pack,'evidence_revision':'two'}, current,{}) == key
    for changed_pack, changed_current, changed_existing in [
        ({**pack,'signals':[dict(pack['signals'][0], text='Changed facts')]}, current, {}),
        (pack, {**current,'group':'two'}, {}),
        (pack, {**current,'label':'Asset'}, {}),
        (pack, current, {'contact':['Reference']}),
    ]:
        assert setup_draft.field_options_identity(changed_pack, changed_current, changed_existing) != key


def test_original_sync_receipt_replay_and_new_operation_reuse_keep_revision_guards(fields, monkeypatch):
    from fastapi import Request, Response
    from app import device_sync as sync
    from app.auth import TenantCtx, require_onboarded
    from app.main import app
    from tests.test_device_sync import Store
    j = fields
    j.execute((ROOT/'db/migrations/20261020_device_sync.sql').read_text())
    user = str(uuid4())
    ctx = TenantCtx(j.tenant, j.rpc, user)
    async def auth(request: Request, response: Response):
        return ctx
    monkeypatch.setitem(app.dependency_overrides, require_onboarded, auth)
    monkeypatch.setattr(sync, 'require_tenant', auth)
    monkeypatch.setattr(sync.settings, 'device_sync_enabled', True)
    class Combined(Store):
        def rpc(self, name, args):
            if name.startswith(('claim_device_', 'finish_device_')):
                return super().rpc(name, args)
            return j.rpc.rpc(name, args)
    monkeypatch.setattr(db, 'db', lambda: Combined(((j.rpc.driver,j.rpc.dsn),j.tenant,user)))
    token = j.http.cookies.get('bl_csrf')
    assert token
    headers = {'X-Blam8-Operation':str(uuid4()),'X-Blam8-Revision':'0','X-Blam8-Channel':'flow',
               'X-CSRF-Token':token,'Cookie':'bl_csrf='+token}
    first = j.http.post(PATH, json=j.body, headers=headers)
    assert first.status_code == 200, first.text
    original_revision = first.headers['x-blam8-revision']
    replay = j.http.post(PATH, json=j.body, headers=headers)
    assert replay.content == first.content
    assert replay.headers['x-blam8-revision'] == original_revision
    assert j.http.post(PATH, json=j.body, headers={**headers,'X-Blam8-Operation':str(uuid4())}).status_code == 409
    restored = j.http.post(PATH,json=j.body,headers={
        **headers,'X-Blam8-Operation':str(uuid4()),'X-Blam8-Revision':original_revision})
    assert restored.status_code == 200 and restored.json() == first.json()
    assert len(j.calls) == 1
    assert j.query('select count(*) from setup_field_suggestions where tenant_id=%s', j.tenant) == (1,)


def test_unavailable_claim_never_contacts_model(fields, monkeypatch):
    j = fields
    original = j.rpc.execute
    def unavailable(name, args):
        if name == 'claim_setup_field_options':
            raise RuntimeError('synthetic unavailable storage')
        return original(name, args)
    monkeypatch.setattr(j.rpc, 'execute', unavailable)
    assert j.http.post(PATH, json=j.body).status_code == 503
    assert j.calls == []


def test_migration_privileges_replay_and_rollback(guide_journey):
    j = guide_journey
    with j.rpc.driver.connect(j.rpc.dsn, autocommit=True) as conn:
        before = j.state()
        conn.execute('alter default privileges in schema public grant execute on functions to anon,authenticated')
        conn.execute(MIGRATION.with_suffix('.rollback.sql').read_text())
        for _ in range(2):
            conn.execute(MIGRATION.read_text())
        for name, signature in [('claim_setup_field_options','uuid,text,text,uuid'),
                                ('finish_setup_field_options','uuid,text,text,uuid,jsonb')]:
            function = 'public.'+name+'('+signature+')'
            assert [conn.execute("select has_function_privilege(%s,%s,'execute')",(role,function)).fetchone()[0]
                    for role in ('anon','authenticated','service_role')] == [False,False,True]
            assert conn.execute('select prosecdef from pg_proc where oid=%s::regprocedure',(function,)).fetchone() == (False,)
        assert conn.execute("select relrowsecurity from pg_class where oid='setup_field_suggestions'::regclass").fetchone() == (True,)
        for role in ('anon','authenticated'):
            conn.execute('begin')
            try:
                conn.execute('set local role '+role)
                with pytest.raises(j.rpc.driver.errors.InsufficientPrivilege):
                    conn.execute('select * from setup_field_suggestions')
            finally:
                conn.execute('rollback')
        conn.execute("set role service_role")
        assert conn.execute("select claim_setup_field_options(%s,'role-test',%s,%s)",(j.tenant,'c'*64,str(uuid4()))).fetchone()[0]['owned']
        conn.execute('reset role')
        conn.execute(MIGRATION.with_suffix('.rollback.sql').read_text())
        assert conn.execute("select to_regclass('public.setup_field_suggestions')").fetchone() == (None,)
        assert j.state() == before
        conn.execute(MIGRATION.read_text())
        conn.execute('alter default privileges in schema public revoke execute on functions from anon,authenticated')
