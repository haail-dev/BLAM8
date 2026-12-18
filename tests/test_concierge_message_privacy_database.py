"""A private notification must stay private even on a direct database read."""
from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_booking_capacity_database import cluster  # noqa: F401


def test_private_notification(cluster):
    driver, dsn = cluster
    root = Path(__file__).resolve().parents[1] / "db"
    schema = (root / "schema.sql").read_text(encoding="utf-8")
    migration = root / "migrations" / "20261218_concierge_personal_messages"
    tenant, owner, colleague, outsider, other, booking = [uuid4() for _ in range(6)]
    with driver.connect(dsn, autocommit=True) as c:
        c.execute("""
            create role anon;
            create role authenticated;
            create role service_role bypassrls;
            create table tenants(id uuid primary key);
            create schema auth;
            create function auth.uid() returns uuid language sql stable
              as $$select current_setting('test.member')::uuid$$;
            grant usage on schema auth to authenticated;
            create table tenant_members(tenant_id uuid, user_id uuid, active boolean);
        """)
        start = schema.index("create or replace function auth_tenant_ids()")
        c.execute(schema[start:schema.index("-- A user can see their own membership rows", start)])
        start = schema.index("create table if not exists concierge_messages (")
        policy = schema.index('create policy "tenant isolation - concierge_messages"', start)
        c.execute(schema[start:schema.index(";", policy) + 1])
        c.execute("grant select,insert,update,delete on concierge_messages to authenticated")
        c.execute("insert into tenants values (%s),(%s)", (tenant, other))
        c.execute("insert into tenant_members values (%s,%s,true),(%s,%s,true),(%s,%s,true)",
                  (tenant, owner, tenant, colleague, other, outsider))
        c.execute("insert into bookings(id,tenant_id,booking_date,status) values(%s,%s,current_date+5,'confirmed')",
                  (booking, tenant))
        c.execute((root / "migrations/20261218_concierge_responsibilities.sql").read_text(encoding="utf-8"))
        c.execute("insert into concierge_responsibilities(tenant_id,user_id,booking_id,mode,rules,notice) "
                  "values (%s,%s,%s,'notify','{}','Private notification')", (tenant, owner, booking))

        def visible(user):
            c.execute("select set_config('test.member',%s,false)", (str(user),))
            c.execute("set role authenticated")
            result = c.execute("select count(*) from concierge_messages").fetchone()[0]
            c.execute("reset role")
            return result

        def counts():
            return [visible(u) for u in (owner, colleague, outsider)]

        assert counts() == [1, 1, 0]
        c.execute(migration.with_suffix(".sql").read_text(encoding="utf-8"))
        assert counts() == [1, 0, 0]
        c.execute("insert into concierge_messages(tenant_id,role,content) values(%s,'assistant','Shared')", (tenant,))
        assert counts() == [2, 1, 0]
        c.execute("select set_config('test.member',%s,false)", (str(colleague),))
        c.execute("set role authenticated")
        assert c.execute("delete from concierge_messages where user_id=%s", (owner,)).rowcount == 0
        assert c.execute("update concierge_messages set content='test' where user_id=%s", (owner,)).rowcount == 0
        insert = "insert into concierge_messages(tenant_id,user_id,role,content) values(%s,%s,'user','Private')"
        with pytest.raises(driver.errors.InsufficientPrivilege):
            c.execute(insert, (tenant, owner))
        c.execute(insert, (tenant, colleague))
        c.execute("reset role")
        c.execute("grant insert on concierge_messages to service_role")
        c.execute("grant update,select on concierge_responsibilities to service_role")
        c.execute("set role service_role")
        c.execute("update concierge_responsibilities set notice='Private worker alert'")
        c.execute("reset role")
        assert counts() == [3, 2, 0]
        c.execute(Path(str(migration) + "_rollback.sql").read_text(encoding="utf-8"))
        assert counts() == [4, 4, 0]
