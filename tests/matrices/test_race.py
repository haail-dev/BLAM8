"""Race for 12 last places at the same time on the shared booking trigger."""
from collections import Counter
from pathlib import Path
import json
import pytest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from tests.test_booking_capacity_database import cluster,insert

@pytest.mark.parametrize("owners", [1, 12])
def test_last_place(cluster, owners):
    pg,dsn=cluster
    cfg = json.loads(Path(__file__).with_name("schedule.json").read_text())
    restaurant = uuid4()
    unit = cfg["resource_types"][0]
    caps = {restaurant: unit["count"]}
    caps.update({uuid4(): 1+i%3 for i in range(owners-1)})

    def book(conn, tid):
        if tid == restaurant:
            return insert(conn, tid, start=72, length=6, resource_type=unit["name"], status="confirmed")
        return insert(conn, tid, status="confirmed")

    with pg.connect(dsn) as c:
        for t,capacity in caps.items():
            c.execute("insert into scheduling_config(tenant_id,capacity_per_window) values (%s,%s)",(t,capacity))
            if t == restaurant:
                c.execute("update scheduling_config set resource_types=%s,capacity_per_window=%s where tenant_id=%s",
                          (json.dumps(cfg["resource_types"]), cfg["capacity_per_window"], t))
            for _ in range(capacity-1):
                book(c, t)
    gate=Barrier(2*owners)
    def race(t):
        try:
            with pg.connect(dsn,connect_timeout=5) as c:
                c.execute("set local statement_timeout = '12s'")
                gate.wait(timeout=20)
                book(c, t)
            return t,"booked"
        except pg.errors.RaiseException as e:
            assert "BLAM8_CAPACITY_CONFLICT" in str(e)
            return t,"conflict"
    with ThreadPoolExecutor(max_workers=24) as pool:
        results=list(pool.map(race,list(caps)*2))
    assert Counter(results)==Counter((t,r) for t in caps for r in ("booked","conflict"))
    with pg.connect(dsn) as c:
        rows=c.execute("select tenant_id,count(*) from bookings where status='confirmed' and tenant_id=any(%s) group by tenant_id", (list(caps),)).fetchall()
        assert dict(rows)==caps
        print(owners, "last places allocated once each")
