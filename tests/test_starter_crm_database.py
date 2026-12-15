"""Exercise the release SQL against a disposable PostgreSQL cluster."""
from pathlib import Path

import pytest

from tests.test_booking_capacity_database import cluster


DB = Path(__file__).resolve().parents[1] / "db"


def test_crm_rollout_and_downgrade(cluster):
    driver, dsn = cluster
    migration = (DB / "migrations/20261210_starter_crm.sql").read_text(encoding="utf-8")
    rollback = (DB / "migrations/20261210_starter_crm_rollback.sql").read_text(encoding="utf-8")
    schema = (DB / "schema.sql").read_text(encoding="utf-8")
    policies = migration[migration.index("-- Sequence access"):migration.index("-- Match the running")].strip()
    assert policies in schema
    with driver.connect(dsn, autocommit=True) as conn:
        run = conn.execute
        run("""
            create table tenants (
              id int primary key, plan text, subscription_status text, comp_access text,
              comp_until timestamptz, trial_status text default 'active', trial_grace_until timestamptz,
              trial_start_at timestamptz, created_at timestamptz default now(), trial_emails_used int default 0
            );
            create table subscriptions (tenant_id int, module text, status text);
            create table crm_sequences (tenant_id int);
            create table crm_sequence_steps (tenant_id int);
            create table crm_sequence_enrollments (
              tenant_id int, status text, exit_reason text, exited_at timestamptz
            );
            insert into tenants(id,plan,subscription_status) values
              (1,'email','active'), (2,'starter','active'), (3,'concierge','trialing'),
              (4,'pilot','none'), (5,'email','canceled'), (6,'pilot','none'), (7,'email','active');
            update tenants set created_at=now()-interval '60 days' where id=6;
            insert into subscriptions values (1,'crm','paused'), (2,'crm','active'),
              (3,'crm','active'), (4,'crm','active'), (6,'crm','active'), (1,'scheduling','active');
            insert into crm_sequences values (1),(2);
            insert into crm_sequence_steps values (1),(2);
            insert into crm_sequence_enrollments(tenant_id,status) values
              (1,'active'), (2,'active'), (2,'completed');
            create role crm_member;
            grant usage on schema public to crm_member;
        """)
        tables = ("subscriptions", "crm_sequences", "crm_sequence_steps", "crm_sequence_enrollments")
        for table in tables:
            run(f"alter table {table} enable row level security")
            run(f"create policy member on {table} using (tenant_id=current_setting('test.tenant')::int)")
            run(f"grant select,insert,update,delete on {table} to crm_member")
        run(migration)
        run(migration)
        assert run("select tenant_id,module from subscriptions where status='active' order by 1,2").fetchall() == [
            (1, "crm"), (1, "scheduling"), (2, "crm"), (2, "crm_sequences"),
            (3, "crm"), (3, "crm_sequences"), (4, "crm"), (4, "crm_sequences"), (6, "crm"), (7, "crm"),
        ]
        run("set role crm_member")
        run("set test.tenant='1'")
        for table in tables[1:]:
            assert run(f"select tenant_id from {table}").fetchall() == []
            with pytest.raises(driver.errors.InsufficientPrivilege):
                run(f"insert into {table}(tenant_id) values (1)")
        with pytest.raises(driver.errors.InsufficientPrivilege):
            run("insert into subscriptions values (1,'crm_sequences','active')")
        with pytest.raises(driver.errors.InsufficientPrivilege):
            run("update subscriptions set module='crm_sequences' where module='crm'")
        run("set test.tenant='2'")
        assert run("select tenant_id from crm_sequences").fetchall() == [(2,)]
        run("insert into crm_sequence_steps values (2)")
        run("reset role")
        for status in ("paused", "active"):
            run("update subscriptions set status=%s where tenant_id=2 and module='crm_sequences'", (status,))
        assert run("select tenant_id,status,exit_reason from crm_sequence_enrollments order by 1,2").fetchall() == [
            (1, "exited", "module_off"), (2, "completed", None), (2, "exited", "module_off"),
        ]
        run(rollback)
        assert run("select count(*) from pg_policies where policyname like 'sequence_%'").fetchone() == (0,)
