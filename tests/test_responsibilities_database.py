"""PostgreSQL claims, evidence, private receipts and safe rollback."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
import re
import pytest
from tests.test_booking_capacity_database import cluster  # noqa: F401


def test_persistence(cluster):
    driver, dsn = cluster
    base = Path(__file__).resolve().parents[1] / "db"
    sql = base / "migrations/20261218_concierge_responsibilities"
    migration = sql.with_suffix(".sql").read_text()
    rollback = Path(str(sql) + "_rollback.sql").read_text()
    chat = re.search(r"create table if not exists concierge_messages \(.*?\n\);",
                     (base / "schema.sql").read_text(), re.S)[0]
    tid, uid, bid, other = (uuid4() for _ in range(4))
    with driver.connect(dsn, autocommit=True) as c:
        c.execute("""create role anon; create role authenticated; create role service_role bypassrls;
                     create table tenants(id uuid primary key);""")
        c.execute(chat)
        c.execute("grant insert on concierge_messages to service_role; grant select on bookings to service_role")
        c.execute("insert into tenants values (%s),(%s)", (tid, other))
        c.execute("insert into bookings(id,tenant_id,booking_date,status) values(%s,%s,current_date+5,'confirmed')", (bid,tid))
        c.execute(migration)
        c.execute(migration)
        for role in ("anon", "authenticated"):
            for name in ("concierge_responsibilities", "concierge_requirement_policy"):
                assert not c.execute("select has_table_privilege(%s,%s,'select,update,insert')", (role,name)).fetchone()[0]
        c.execute("set role service_role")
        insert = """insert into concierge_responsibilities(tenant_id,user_id,booking_id,mode,rules)
                     values(%s,%s,%s,'draft','{}')"""
        with pytest.raises(driver.errors.RaiseException):
            c.execute(insert, (other,uid,bid))
        c.execute(insert, (tid,uid,bid))
        with pytest.raises(driver.errors.UniqueViolation):
            c.execute(insert, (tid,uuid4(),bid))
        with pytest.raises(driver.errors.CheckViolation):
            c.execute("update concierge_responsibilities set status='completed',next_at=null")
        c.execute("update concierge_responsibilities set status='draft',draft='{}',notice='Review this'")
        def claim(_):
            with driver.connect(dsn,autocommit=True) as worker:
                worker.execute("set role service_role")
                return worker.execute("""update concierge_responsibilities set status='sending'
                    where revision=2 and status='draft'""").rowcount
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(claim, range(2))) == [0,1]
        for kind, allowed in [("requirement",True),("requirement",False),("reminder",False)]:
            assert c.execute("select reserve_requirement_contact(%s,%s,%s)", (tid,bid,kind)).fetchone()[0] is allowed
        c.execute("update concierge_responsibilities set status='uncertain',next_at=null")
        with pytest.raises(driver.errors.RaiseException):
            c.execute("update concierge_responsibilities set status='watching',draft=null,next_at=now()")
        c.execute("reset role")
        assert c.execute("select tenant_id,user_id,content from concierge_messages").fetchall() == [(tid,uid,"Review this")]
        assert c.execute("select jsonb_array_length(history) from concierge_responsibilities").fetchone() == (4,)
        with pytest.raises(driver.errors.RaiseException):
            c.execute(rollback)
        c.execute("rollback")
        c.execute("delete from tenants")
        c.execute(rollback)
        assert not c.execute("select to_regclass('public.concierge_responsibilities')").fetchone()[0]
