"""Use the real contact schema and a disposable PostgreSQL server only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from uuid import uuid4

import pytest

from tests.test_booking_capacity_database import cluster  # noqa: F401


def test_contact_resolution_capture_race_and_rollback(cluster):
    driver, dsn = cluster
    root = Path(__file__).resolve().parents[1] / "db"
    schema = (root / "schema.sql").read_text()
    migration = (root / "migrations/20261216_whatsapp_crm.sql").read_text()
    rollback = (root / "migrations/20261216_whatsapp_crm_rollback.sql").read_text()
    tenant, other, task = uuid4(), uuid4(), uuid4()
    phone = "+447700900123"

    def lookup(tid=tenant):
        return conn.execute("select whatsapp_caller(%s,%s)", (tid, phone)).fetchone()[0]

    def capture(db, key, expected=None, name=None, tid=tenant, topics=None):
        return db.execute("select whatsapp_enquiry(%s,%s,%s,%s,now(),%s,%s,%s)",
                          (tid, phone, expected, key * 64, name, topics or ["pricing"], task)).fetchone()[0]

    def worker(key):
        with driver.connect(dsn, autocommit=True) as db:
            db.execute("set role service_role")
            return capture(db, key)

    with driver.connect(dsn, autocommit=True) as conn:
        conn.execute("""
            create role anon; create role authenticated; create role service_role bypassrls;
            create table tenants(id uuid primary key);
            create table crm_companies(id uuid primary key);
            create table crm_deals(id uuid primary key);
            create table crm_promises(id uuid primary key);
        """)
        for table in ("crm_contacts", "crm_activities", "crm_tasks"):
            conn.execute(re.search(r"create table if not exists " + table + r" \(.*?\n\);", schema, re.S)[0])
        for column in ("phone", "do_not_sequence"):
            conn.execute(re.search("alter table crm_contacts add column if not exists " + column + "[^;]+;", schema)[0])
        for index in ("crm_contacts_tenant_phone_uniq", "crm_activities_source_uniq"):
            conn.execute(re.search("create unique index if not exists " + index + "[^;]+;", schema)[0])
        conn.execute("grant select, insert, update on crm_contacts, crm_activities, crm_tasks to service_role")
        conn.execute("insert into tenants values (%s),(%s)", (tenant,other))
        conn.execute("""insert into crm_tasks(id,tenant_id,title,description,source)
            values (%s,%s,'Review',%s,'whatsapp')""", (task,tenant,"Caller "+phone+" requested a slot"))
        conn.execute(migration)
        conn.execute(migration)
        for role in ("anon", "authenticated"):
            for func in ("whatsapp_caller(uuid,text)", "whatsapp_enquiry(uuid,text,uuid,text,timestamptz,text,text[],uuid)"):
                assert not conn.execute("select has_function_privilege(%s,%s,'execute')", (role,func)).fetchone()[0]
        conn.execute("set role service_role")
        with pytest.raises(driver.errors.CheckViolation):
            conn.execute("insert into crm_contacts(tenant_id) values (%s)", (tenant,))
        with pytest.raises(driver.errors.RaiseException):
            capture(conn, "a", topics=["raw transcript"])
        assert lookup() == {"state":"new"}
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert sorted(pool.map(worker, "aaaa")) == ["created", "duplicate", "duplicate", "duplicate"]
        cid, email, name, suppressed = conn.execute(
            "select id,email,name,do_not_sequence from crm_contacts").fetchone()
        assert (email,name,suppressed) == (None,None,True)
        assert conn.execute("select contact_id from crm_tasks").fetchone() == (cid,)
        assert conn.execute("select contact_id,subject,summary from crm_activities").fetchall() == [
            (cid,"WhatsApp enquiry · New prospect","WhatsApp call about pricing.")]
        assert lookup() == {"state":"returning","id":str(cid),"named":False}
        assert capture(conn, "b", cid, "Alex") == "linked"
        assert capture(conn, "c", cid, "Sam") == "unresolved"
        assert capture(conn, "c", uuid4()) == "unresolved"
        assert conn.execute("select name from crm_contacts").fetchall() == [("Alex",)]
        assert lookup(other) == {"state":"new"}
        old = conn.execute("""insert into crm_contacts(tenant_id,phone,email,name,last_activity_at)
            values (%s,'07700 900-123','person@example.org','Sam Jones',now()+interval '1 day')
            returning id,last_activity_at""",(other,)).fetchone()
        assert lookup(other) == {"state":"known","id":str(old[0]),"named":True}
        assert capture(conn, "a", old[0], "Sam", other) == "linked"
        assert conn.execute("""select name,last_activity_at,do_not_sequence from crm_contacts where tenant_id=%s""",
                            (other,)).fetchone() == ("Sam Jones",old[1],False)
        conn.execute("insert into crm_contacts(tenant_id,phone,email) values (%s,%s,'two@example.org')",(other,phone))
        assert lookup(other) == {"state":"ambiguous"}
        assert capture(conn, "d", old[0], tid=other) == "unresolved"
        assert conn.execute("select count(*) from crm_activities").fetchone()[0] == 3
        conn.execute("reset role")
        with pytest.raises(driver.errors.RaiseException):
            conn.execute(rollback)
        conn.execute("rollback")
        assert lookup()["id"] == str(cid)
        conn.execute("update crm_contacts set email='alex@example.org' where id=%s", (cid,))
        conn.execute(rollback)
        assert conn.execute("select count(*) from crm_activities").fetchone()[0] == 3
        with pytest.raises(driver.errors.NotNullViolation):
            conn.execute("insert into crm_contacts(tenant_id,phone) values (%s,'+44123456789')",(tenant,))
