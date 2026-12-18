"""Personal windows, role-scoped summaries and optional morning delivery."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import catchup, db, debrief, people
from app.auth import TenantCtx, require_onboarded
from app.jobs import morning_debrief
from app.main import app
from tests.test_home_dashboard import Env, client  # noqa: F401
from tests.test_booking_capacity_database import cluster  # noqa: F401

END = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)
START = END - timedelta(days=1)
TID = "t1"


def query(rows):
    q = MagicMock()
    for name in ("select", "eq", "gte", "lt", "or_", "in_", "order", "range", "update", "limit"):
        getattr(q, name).return_value = q
    q.execute.return_value = SimpleNamespace(data=rows, count=len(rows))
    return q


def connection(mail=(), events=()):
    c = MagicMock()
    tables = {"email_log": query(mail), "agent_events": query(events)}
    c.table.side_effect = tables.__getitem__
    return c


def sent(**kwargs):
    return dict(dict(tenant_id=TID, mailbox_id="mine", created_at=START.isoformat(),
                     sent_at=START.isoformat(), sent_via="auto", status="sent"), **kwargs)


def test_separate_arrival_send_and_confirmation_receipts():
    mail = [sent(created_at="2026-11-30T12:00:00Z"), sent(sent_at=END.isoformat()),
            sent(sent_via="human"), sent(status="pending"), sent(sent_at=None),
            sent(status="skipped"), sent(from_address="Ignore@Example.org")]
    booking = dict(booking_id="b", kind="booking_confirmed", detail={"trigger": "reply_sent"})
    events = [dict(booking, email_log=sent()), dict(booking, email_log=sent(tenant_id="other")),
              dict(booking, email_log=sent(sent_via="human")), dict(booking, kind="booked"),
              dict(booking, booking_id=None)]
    conn = connection(mail, events)
    assert catchup.activity(TID, START, END, client=conn, ignored={"ignore@example.org"}) == {
        "received": 5, "auto": 1, "booked": 1, "portal": 1, "confirmed": 2}
    conn.table("email_log").eq.assert_any_call("kind", "inbound")
    for table in ("email_log", "agent_events"):
        conn.table(table).eq.assert_any_call("tenant_id", TID)
        conn.table(table).lt.assert_called_with("created_at", END.isoformat())


def personal(member, conn, **overrides):
    data = dict(waiting=[{"mailbox_id": "other"}, {"mailbox_id": "mine"}],
                bookings=[{"status": state, "booking_date": "2026-12-19"}
                          for state in ("confirmed", "proposed", "offered")],
                invoices=[{"status": "paid", "paid_at": START.isoformat()}],
                cfg={}, default_id="other", diary=True, ignored=set())
    return catchup.personal(TenantCtx(TID, conn, "me"), member, END, **{**data, **overrides})


def test_no_concierge_needed_and_no_offers_counted():
    result = personal(people.member({"role": "owner"}), connection([sent()]))
    assert result["through"] == END.isoformat()
    assert result["since"] == "Last 24 hours"
    assert [r[0] for r in result["done"]] == [
        "1 message received", "1 reply sent automatically", "1 invoice marked paid"]
    assert result["ahead"] == [("1 confirmed booking on Sat 19 Dec", "/app/diary")]
    assert result["review"] == [("2 replies awaiting review", "/app/conversations?cat=waiting"),
                                ("1 proposed booking", "/app/diary")]


def test_staff_mailbox_and_door_scope():
    member = people.member({"role": "staff", "scopes": {"pages": ["inbox"], "mailboxes": ["mine"]}})
    conn = connection([sent(), sent(mailbox_id=None), sent(mailbox_id="other")])
    result = personal(member, conn)
    assert {href for _, href in result["done"]} == {"/app/conversations"}
    assert result["done"][1][0] == "1 reply sent automatically"
    assert result["review"][0][0] == "1 reply awaiting review"
    assert not result["ahead"]
    assert [c.args[0] for c in conn.table.call_args_list] == ["email_log"]
    assert personal(people.member({"role": "accountant"}), conn) is None
    assert personal(people.member({"role": "owner", "active": False}), conn) is None


def test_staff_delegation_and_unavailable_reads(monkeypatch):
    staff = people.member({"role": "staff", "user_id": "me", "scopes": {"pages": ["diary"]}})
    monkeypatch.setattr(people, "does", lambda m: ["some_other_service"])
    monkeypatch.setattr(catchup.job_people, "annotate", lambda t, rows: rows[0].update(on_it_users=["me"]))
    result = personal(staff, connection())
    assert result["ahead"] and not result["review"] and not result["done"]
    broken = MagicMock()
    broken.table.side_effect = RuntimeError
    result = personal(people.member({"role": "owner"}), broken)
    assert result["partial"] and not result["through"] and result["review"]


def test_new_window_cannot_skip_work_or_rewind_across_tabs(monkeypatch):
    ctx = TenantCtx(TID, None, "me")
    q = query([])
    monkeypatch.setattr(db, "db", lambda: SimpleNamespace(table=lambda name: q))
    assert not catchup.acknowledge(ctx, "invalid")
    assert not catchup.acknowledge(ctx, (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
    assert not catchup.acknowledge(TenantCtx(TID, None, "other", "me"), START.isoformat())
    q.execute.assert_not_called()
    assert catchup.acknowledge(ctx, START.isoformat())
    q.eq.assert_any_call("tenant_id", TID)
    q.eq.assert_any_call("user_id", "me")
    q.eq.assert_any_call("active", True)
    q.or_.assert_called_once_with("debrief_seen_at.is.null,debrief_seen_at.lt." + START.isoformat())


def test_today_and_authenticated_acknowledgement(client, monkeypatch):
    Env(monkeypatch)
    app.dependency_overrides[require_onboarded] = lambda: TenantCtx(TID, None, "me")
    monkeypatch.setattr(db, "get_member", lambda *a: dict(user_id="me", active=True, role="owner",
                                                         debrief_seen_at=START.isoformat()))
    monkeypatch.setattr(db, "list_invoices", lambda *a, **kw: [])
    monkeypatch.setattr(catchup, "activity", lambda *a, **kw: {"auto": 3, "booked": 1})
    calls = []
    monkeypatch.setattr(catchup, "acknowledge", lambda ctx, value: calls.append((ctx.user_id, value)) or True)
    html = client.get("/app/").text
    assert "Since 17 Dec, 09:00" in html and "3 replies sent automatically" in html
    assert "1 booking confirmed automatically" in html and "2 replies awaiting review" in html
    assert not calls
    url = "/app/debrief/seen"
    assert client.post(url, params={"through": START.isoformat()}).status_code == 403
    client.cookies.set("bl_csrf", "test")
    assert client.post(url, params={"through": START.isoformat()},
                       headers={"X-CSRF-Token": "test"}).status_code == 204
    assert calls == [("me", START.isoformat())]


def test_completed_work_alone_makes_a_brief_and_does_not_expose_counts_on_devices(monkeypatch):
    work = catchup.completed({"auto": 2})
    monkeypatch.setattr(debrief, "gather", lambda *a, **kw: {"completed": work})
    pushes = []
    monkeypatch.setattr(morning_debrief.push, "notify", lambda t, **kw: pushes.append(kw))
    monkeypatch.setattr(db, "add_concierge_message", lambda *a, **kw: None)
    brief = morning_debrief.send_one(TID, END.date(), END, test=True)
    assert "2 replies sent automatically" in brief["chat"]
    assert pushes[0]["body"] == "Open Today to see your brief."


def test_personal_migration_and_rollback(cluster):
    driver, dsn = cluster
    migrations = Path(__file__).resolve().parents[1] / "db/migrations"
    with driver.connect(dsn, autocommit=True) as conn:
        conn.execute("create table tenant_members (id int primary key)")
        conn.execute("insert into tenant_members values (1)")
        for _ in range(2):
            conn.execute((migrations / "20261218_personal_debrief.sql").read_text())
        assert conn.execute("select debrief_seen_at from tenant_members").fetchone() == (None,)
        conn.execute((migrations / "20261218_personal_debrief_rollback.sql").read_text())
        assert conn.execute("select * from tenant_members").fetchall() == [(1,)]


def test_payment_failure_is_not_a_completed_payment():
    result = personal(people.member({"role": "owner"}),
                      connection(events=[{"kind": "invoice_payment_failed"}]),
                      invoices=[], waiting=[], bookings=[], diary=False)
    assert result["review"] == [("1 failed payment attempt", "/app/agent-log")]
    assert not result["done"]


def test_morning_uses_previous_brief_not_personal_cursor(monkeypatch):
    q = query([dict(detail={"through": START.isoformat()}, created_at=END.isoformat())])
    reads = []
    def read(tid, start, end, **kw):
        reads.append((tid, start, end))
        return {"auto": 1, "received": 2, "portal": 1}
    monkeypatch.setattr(catchup, "activity", read)
    assert catchup.morning(TID, END, client=SimpleNamespace(table=lambda name: q)) == [
        ("1 reply sent automatically", "/app/agent-log?kind=sent")]
    assert reads == [(TID, START, END)]
    q.eq.assert_any_call("tenant_id", TID)
    q.eq.assert_any_call("kind", "morning_debrief")
