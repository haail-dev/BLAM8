"""Inventory transitions on disposable PostgreSQL, including racing connections."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest

from tests.test_booking_capacity_database import cluster

ROOT = Path(__file__).resolve().parents[1] / "db"
UP = (ROOT / "migrations/20261204_stock_settlement.sql").read_text(encoding="utf8")
DOWN = (ROOT / "migrations/20261204_stock_settlement_rollback.sql").read_text(encoding="utf8")


@pytest.fixture(scope="module")
def stock_db(cluster):
    driver, dsn = cluster
    schema = (ROOT / "schema.sql").read_text(encoding="utf8")
    start = schema.index("create table if not exists shop_products (")
    end = schema.index("alter table shop_products ", start)
    assert UP.removeprefix("begin;\n").removesuffix("\ncommit;\n").strip() in schema
    with driver.connect(dsn, autocommit=True) as c:
        for role in ("anon", "authenticated", "service_role"):
            if not c.execute("select 1 from pg_roles where rolname=%s", (role,)).fetchone():
                c.execute("create role " + role)
        c.execute("create table tenants(id uuid primary key); create table crm_contacts(id uuid primary key);"
                  "create table crm_companies(id uuid primary key)")
        c.execute(schema[start:end])
        c.execute(DOWN)
        c.execute(UP)
        c.execute(UP)
    return driver, dsn


@pytest.fixture
def inventory(stock_db):
    driver, dsn = stock_db
    with driver.connect(dsn, autocommit=True) as c:
        t, p = uuid4(), uuid4()
        c.execute("insert into tenants values (%s)", (t,))
        c.execute("insert into shop_products(id,tenant_id,name,qty_on_hand,unit_price) values (%s,%s,'item',10,3)", (p,t))
        yield c, t, p
        c.execute("delete from tenants where id=%s", (t,))


def reserve(c, t, p, qty=3, tx=None):
    row = c.execute("select id from shop_hold_stock_if_available(%s,%s,%s,%s)", (t,p,qty,tx)).fetchone()
    return row[0] if row else None


def move(c, t, tx, status, cutoff=None):
    return c.execute("select status from shop_transition_transaction(%s,%s,%s,%s)",
                     (t,tx,status,cutoff)).fetchone()


def counts(c, p):
    return c.execute("select qty_on_hand,qty_reserved from shop_products where id=%s",(p,)).fetchone()


def ledger(c, tx):
    return dict(c.execute("select reason,sum(delta) from shop_stock_movements where source_ref=%s group by reason",
                          (str(tx),)).fetchall())


def race(stock_db, *actions):
    driver, dsn = stock_db
    barrier = Barrier(len(actions))
    def run(action):
        with driver.connect(dsn, autocommit=True) as c:
            c.execute("set statement_timeout='8s'")
            barrier.wait(timeout=10)
            return action(c)
    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(run, actions))


def test_complete_once_and_protect_other_hold(inventory):
    c,t,p = inventory
    tx = reserve(c,t,p)
    other = reserve(c,t,p,2)
    assert move(c,t,tx,"ready")
    assert not move(c,t,tx,"cancelled","infinity")
    assert move(c,t,tx,"completed")
    assert not move(c,t,tx,"completed")
    assert not move(c,t,tx,"cancelled")
    assert not move(c,t,tx,"ready")
    assert not reserve(c,t,p,1,tx)
    assert counts(c,p) == (7,2)
    assert ledger(c,tx) == {"reserve":-3,"release":3,"sale":-3}
    assert c.execute("select completed_at from shop_transactions where id=%s",(tx,)).fetchone()[0]
    assert move(c,t,other,"cancelled")
    assert counts(c,p) == (7,0)


def test_expiry_rechecks_cutoff_and_business(inventory):
    c,t,p = inventory
    tx = reserve(c,t,p)
    assert not move(c,uuid4(),tx,"completed")
    assert not move(c,t,tx,"cancelled","-infinity")
    assert move(c,t,tx,"cancelled","infinity")
    assert not move(c,t,tx,"cancelled","infinity")
    assert counts(c,p) == (10,0)
    assert ledger(c,tx) == {"reserve":-3,"release":3}


def enquiry(c,t,p,n):
    tx = c.execute("insert into shop_transactions(tenant_id,total_amount) values (%s,%s) returning id",(t,n*3)).fetchone()[0]
    c.execute("insert into shop_transaction_items(tenant_id,transaction_id,product_id,product_name,qty) values (%s,%s,%s,'item',%s)",(t,tx,p,n))
    return tx


def test_unheld_lines_never_take_another_orders_reservation(inventory):
    c,t,p = inventory
    reserve(c,t,p,8)
    assert move(c,t,enquiry(c,t,p,2),"cancelled")
    assert not move(c,t,enquiry(c,t,p,3),"completed")
    assert counts(c,p) == (10,8)
    assert move(c,t,enquiry(c,t,p,2),"completed")
    assert counts(c,p) == (8,8)


def test_convert_enquiry_preserves_quantity_and_total(inventory):
    c,t,p = inventory
    tx = enquiry(c,t,p,2)
    assert not reserve(c,t,p,1,tx)
    assert reserve(c,t,p,2,tx) == tx
    assert c.execute("select total_amount from shop_transactions where id=%s",(tx,)).fetchone()[0] == 6
    assert move(c,t,tx,"completed")
    assert counts(c,p) == (8,0)


def test_multiline_failure_rolls_back_earlier_products(inventory):
    c,t,p = inventory
    p2 = uuid4()
    c.execute("insert into shop_products(id,tenant_id,name,qty_on_hand) values (%s,%s,'second',10)",(p2,t))
    first,last = sorted([p,p2])
    tx = reserve(c,t,first,2)
    assert reserve(c,t,first,1,tx)
    assert reserve(c,t,last,4,tx)
    c.execute("update shop_products set qty_reserved=0 where id=%s",(last,))
    assert not move(c,t,tx,"completed")
    assert counts(c,first) == (10,3)
    assert ledger(c,tx) == {"reserve":-7}
    assert c.execute("select status from shop_transactions where id=%s",(tx,)).fetchone()[0] == "reserved"
    c.execute("update shop_products set qty_reserved=4 where id=%s",(last,))
    assert move(c,t,tx,"completed")
    assert counts(c,first) == (7,0) and counts(c,last) == (6,0)


@pytest.mark.parametrize("second,cutoff", [("completed",None),("cancelled",None),("cancelled","infinity")])
def test_concurrent_terminal_actions_have_one_winner(inventory,stock_db,second,cutoff):
    c,t,p = inventory
    tx = reserve(c,t,p)
    results = race(stock_db,lambda x: move(x,t,tx,"completed"),lambda x: move(x,t,tx,second,cutoff))
    assert sum(bool(r) for r in results) == 1
    sold = ("completed",) in results
    assert counts(c,p) == (7 if sold else 10,0)
    assert ledger(c,tx) == ({"reserve":-3,"release":3,"sale":-3} if sold else {"reserve":-3,"release":3})


def test_competing_hold_and_completion_use_same_lock_order(inventory,stock_db):
    c,t,p = inventory
    tx = reserve(c,t,p)
    held,done = race(stock_db,lambda x: reserve(x,t,p,1,tx),lambda x: move(x,t,tx,"completed"))
    assert done and counts(c,p) == (6 if held else 7,0)


def test_rollback_preserves_history_and_restores_original_function(inventory):
    c,t,p = inventory
    tx = reserve(c,t,p)
    assert move(c,t,tx,"completed")
    try:
        c.execute(DOWN)
        assert c.execute("select to_regprocedure('shop_transition_transaction(uuid,uuid,text,timestamptz)')").fetchone()[0] is None
        assert counts(c,p) == (7,0)
        assert ledger(c,tx)["sale"] == -3
        assert reserve(c,t,p,1)
    finally:
        c.execute(UP)


def test_fractional_stock_and_ready_timestamp(inventory):
    from decimal import Decimal
    c, t, p = inventory
    tx = reserve(c, t, p, Decimal("1.25"))
    assert move(c, t, tx, "ready")
    assert c.execute("select completed_at from shop_transactions where id=%s", (tx,)).fetchone()[0] is None
    assert move(c, t, tx, "completed")
    assert counts(c, p) == (Decimal("8.75"), 0)


def test_authenticated_caller_uses_existing_tenant_policies(inventory):
    c, t, p = inventory
    tx = reserve(c, t, p)
    tables = ("shop_products", "shop_transactions", "shop_transaction_items", "shop_stock_movements")
    with c.transaction(force_rollback=True):
        for table in tables:
            c.execute(f"alter table {table} enable row level security")
            c.execute(f"create policy own_rows on {table} using (tenant_id=current_setting('test.tenant')::uuid)")
            c.execute(f"grant select,insert,update on {table} to authenticated")
        c.execute("set local role authenticated")
        c.execute("select set_config('test.tenant', %s, true)", (str(uuid4()),))
        assert not move(c, t, tx, "completed")
        c.execute("select set_config('test.tenant', %s, true)", (str(t),))
        assert counts(c, p) == (10, 3)
        assert move(c, t, tx, "completed")
        assert counts(c, p) == (7, 0)


def test_last_units_cannot_be_sold_and_reserved_twice(inventory, stock_db):
    c, t, p = inventory
    tx = enquiry(c, t, p, 10)
    sale, hold = race(stock_db, lambda x: move(x, t, tx, "completed"),
                      lambda x: reserve(x, t, p, 10))
    assert bool(sale) != bool(hold)
    assert counts(c, p) == ((0, 0) if sale else (10, 10))
