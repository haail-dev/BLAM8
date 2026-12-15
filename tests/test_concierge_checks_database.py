"""Real migration, rollback, tenant privileges and competing wake-ups."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from uuid import uuid4

import pytest

from tests.test_booking_capacity_database import cluster  # noqa: F401


def test_one_result_only_and_safe_rollback(cluster):
    driver, dsn = cluster
    base = Path(__file__).resolve().parents[1] / "db"
    migration = (base / "migrations/20261215_concierge_checks.sql").read_text()
    rollback = (base / "migrations/20261215_concierge_checks_rollback.sql").read_text()
    # Check the optional migration against the actual baseline chat table.
    schema = (base / "schema.sql").read_text()
    chat = re.search(r"create table if not exists concierge_messages \(.*?\n\);", schema, re.S)[0]
    tid, uid, key = uuid4(), uuid4(), uuid4()
    with driver.connect(dsn, autocommit=True) as conn:
        conn.execute("""
            create role anon; create role authenticated; create role service_role bypassrls;
            create table tenants(id uuid primary key);
        """)
        conn.execute(chat)
        conn.execute("grant insert on concierge_messages to service_role")
        conn.execute("insert into tenants values (%s)", (tid,))
        conn.execute(migration)
        conn.execute(migration)
        for role in ("anon", "authenticated"):
            assert not conn.execute("select has_table_privilege(%s,'concierge_checks','select,update,insert')",
                                    (role,)).fetchone()[0]
        conn.execute("set role service_role")
        insert = """insert into concierge_checks(id,tenant_id,user_id,title,kind,due_at)
                    values (%s,%s,%s,'Call back','reminder',now()+interval '1 day')"""
        conn.execute(insert, (key,tid,uid))
        with pytest.raises(driver.errors.RaiseException):
            conn.execute("""update concierge_checks set status='completed',outcome='too soon',evidence='{}'""")
        conn.execute("update concierge_checks set due_at=now()+interval '250 milliseconds'")
        assert conn.execute("select revision,jsonb_array_length(history) from concierge_checks").fetchone() == (2,1)
        conn.execute("select pg_sleep(0.3)")
        def finish(revision):
            with driver.connect(dsn, autocommit=True) as worker:
                worker.execute("set role service_role")
                return worker.execute("""update concierge_checks set status='completed', outcome='Reminder',
                        evidence='{"source":"confirmed_reminder"}'
                        where id=%s and revision=%s and status='scheduled'""", (key,revision)).rowcount
        assert finish(1) == 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(finish,[2,2])) == [0,1]
        conn.execute(insert, (uuid4(),tid,uid))
        conn.execute("update concierge_checks set status='cancelled' where status='scheduled'")
        conn.execute("reset role")
        assert conn.execute("select tenant_id,user_id,role,content from concierge_messages").fetchall() == [(tid,uid,"assistant","Reminder")]
        with pytest.raises(driver.errors.RaiseException):
            conn.execute(rollback)
        conn.execute("rollback")
        conn.execute("delete from tenants")
        conn.execute(rollback)
        assert conn.execute("select to_regclass('public.concierge_checks')").fetchone()[0] is None
