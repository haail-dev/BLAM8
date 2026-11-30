"""The released ACL correction works with named-role default EXECUTE grants."""
from pathlib import Path

import pytest

from tests.test_guided_setup import cluster, database, journey, guide_journey
from tests.test_setup_save_recovery import seed_cleared_card

ROOT = Path(__file__).resolve().parents[1]
RECOVERY = ROOT / 'db/migrations/20261130_setup_save_recovery.sql'
PERMISSIONS = ROOT / 'db/migrations/20261130_setup_save_recovery_permissions.sql'


@pytest.mark.parametrize('direct_defaults', [False, True])
def test_permissions_repair_default_grants_without_changing_data_or_global_defaults(guide_journey, direct_defaults):
    j = guide_journey
    seed_cleared_card(j, revisions=4)
    with j.rpc.driver.connect(j.rpc.dsn, autocommit=True) as conn:
        # Fresh function creation inherits defaults; CREATE OR REPLACE alone
        # would keep old ACLs and fail to reproduce the deployment discrepancy.
        conn.execute('alter default privileges in schema public revoke execute on functions from anon, authenticated')
        if direct_defaults:
            conn.execute('alter default privileges in schema public grant execute on functions to anon, authenticated')
        conn.execute('drop function read_setup_cards(uuid)')
        conn.execute('drop function read_onboarding_operation(uuid,bigint,text)')
        conn.execute(RECOVERY.read_text(encoding='utf-8'))
        def can(role, function):
            return conn.execute('select has_function_privilege(%s,%s,\'EXECUTE\')', (role, function)).fetchone()[0]
        receipt = 'public.read_onboarding_operation(uuid,bigint,text)'
        cards = 'public.read_setup_cards(uuid)'
        assert can('anon', receipt) == direct_defaults
        assert can('authenticated', receipt) == direct_defaults
        assert can('anon', cards) == direct_defaults
        defaults = conn.execute('select * from pg_default_acl order by oid').fetchall()
        def contents():
            return [conn.execute('select to_jsonb(t) from '+table+' t order by to_jsonb(t)::text').fetchall()
                    for table in ('tenant_config', 'setup_card_revisions', 'onboarding_revisions', 'requirement_groups')]
        before = contents()
        definitions = conn.execute("select pg_get_functiondef(oid) from pg_proc where oid in (%s::regprocedure,%s::regprocedure) order by oid", (receipt,cards)).fetchall()
        for migration in (PERMISSIONS, PERMISSIONS, RECOVERY, PERMISSIONS):
            conn.execute(migration.read_text(encoding='utf-8'))
            assert [can(role, receipt) for role in ('anon','authenticated','service_role')] == [False,False,True]
            assert [can(role, cards) for role in ('anon','authenticated','service_role')] == [False,True,True]
            assert conn.execute('select * from pg_default_acl order by oid').fetchall() == defaults
            assert contents() == before
            assert conn.execute("select pg_get_functiondef(oid) from pg_proc where oid in (%s::regprocedure,%s::regprocedure) order by oid", (receipt,cards)).fetchall() == definitions
            assert conn.execute("select bool_and(not prosecdef) from pg_proc where oid in (%s::regprocedure,%s::regprocedure)", (receipt,cards)).fetchone() == (True,)

        # Exercise actual role calls, not only the catalogue privilege flags.
        for role, query in [('anon','select read_setup_cards(%s)'),
                            ('anon','select read_onboarding_operation(%s,0,\'unrelated\')'),
                            ('authenticated','select read_onboarding_operation(%s,0,\'unrelated\')')]:
            conn.execute('begin')
            try:
                conn.execute('set local role '+role)
                with pytest.raises(j.rpc.driver.errors.InsufficientPrivilege):
                    conn.execute(query, (j.tenant,))
            finally:
                conn.execute('rollback')
        state = j.state()
        conn.execute('begin')
        try:
            # The minimal test schema needs the application's tenant RLS policy.
            conn.execute('alter table tenant_config enable row level security')
            conn.execute('create policy permission_test_read on tenant_config for select using (tenant_id in (select auth_tenant_ids()))')
            conn.execute('grant select on tenant_config,setup_card_revisions to authenticated')
            conn.execute("select set_config('test.tenant',%s,true)", (j.other,))
            conn.execute('set local role authenticated')
            assert conn.execute('select read_setup_cards(%s)', (j.tenant,)).fetchone() == ({},)
            conn.execute("select set_config('test.tenant',%s,true)", (j.tenant,))
            assert conn.execute('select read_setup_cards(%s)', (j.tenant,)).fetchone()[0]['dependants']['revision'] == 4
            conn.execute('set local role service_role')
            assert conn.execute('select read_onboarding_operation(%s,%s,%s)', (j.tenant,state['revision'],state['last_action']['id'])).fetchone() == (state,)
            assert conn.execute('select read_onboarding_operation(%s,%s,%s)', (j.tenant,state['revision'],'unrelated')).fetchone() == (None,)
        finally:
            conn.execute('rollback')
