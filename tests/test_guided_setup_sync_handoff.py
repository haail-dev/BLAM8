"""The completed guide and its durable workspace agree on the Knowledge handoff."""
from copy import deepcopy
from uuid import uuid4

import pytest

from app import onboarding_state, onboarding_contract
from tests.test_guided_setup import cluster, database, journey, guide_journey
from tests.test_setup_save_recovery import synced_journey


@pytest.mark.parametrize('checkpoint', ['/app/setup/charges', '/app/setup/diary'])
@pytest.mark.parametrize('reviewed', [False, True])
def test_final_guide_handoff_checkpoints_knowledge_once(synced_journey, monkeypatch, checkpoint, reviewed):
    from app.auth import require_tenant, require_onboarded
    from app.main import app
    j = synced_journey
    monkeypatch.setitem(app.dependency_overrides, require_tenant, app.dependency_overrides[require_onboarded])
    context = onboarding_state.load(j.ctx)
    state = deepcopy(context['state'])
    state['guide'].update(final_knowledge=True, current='finished')
    if reviewed:
        for group in onboarding_contract.group_steps(context['modules'], state=state):
            for section in group['substeps']:
                state['reviews'][section['id']] = dict(state='deferred', by='owner', at=onboarding_state.stamp())
    onboarding_state.save(j.ctx, context['state'], state)
    initial = j.http.get('/device-sync/flow').json()
    checkpointed = j.http.post('/device-sync/flow', json=dict(operation=str(uuid4()), revision=initial['revision'],
        patch=dict(path=checkpoint, form={'old':dict(action=checkpoint,version='',values={'note':['kept until saved']})}, messages=[])))
    assert checkpointed.status_code == 200, checkpointed.text
    workspace = checkpointed.json()
    before = j.state()
    headers = j.headers()
    body = dict(stop='finished', operation='finish', revision=before['revision'])
    response = j.http.post('/app/setup/guide/action', json=body, headers=headers)
    assert response.status_code == (200 if reviewed else 400), response.text
    after = j.http.get('/device-sync/flow').json()
    assert after['revision'] == workspace['revision'] + 1
    if reviewed:
        assert response.json()['stop']['href'] == '/onboarding/knowledge'
        assert after['payload']['path'] == '/onboarding/knowledge'
        assert after['payload']['complete'] is False
        assert after['payload']['form'] == {}
        assert j.state()['guide']['status'] == 'finished'
    else:
        assert after['payload'] == workspace['payload']
        assert j.state() == before
    saved = j.row('tenant_config', j.tenant)
    assert j.http.post('/app/setup/guide/action', json=body, headers=headers).content == response.content
    assert j.http.get('/device-sync/flow').json() == after
    assert j.row('tenant_config', j.tenant) == saved
    assert j.query('select count(*) from requirement_groups where tenant_id=%s', j.tenant) == (0,)
