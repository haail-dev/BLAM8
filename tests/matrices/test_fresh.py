"""Synthetic new guest. Real portal routes with in-memory storage and test mail."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import json
from pathlib import Path
from datetime import datetime,timedelta
import pytest
from app import db,portal,scheduling,portal_self_service as direct
from tests.matrices.test_controls import exercise
from tests.matrices.test_parallel import profiles, signature
from tests.test_portal_self_service import (
    guest as original_guest, reservation,
    test_retry_only_reads_original_result_after_completion as overlap,
)

@pytest.fixture(params=["solo", "parallel"])
def mode(request):
    return request.param


@pytest.fixture(params=[1,2,3,4])
def guest(original_guest, monkeypatch, request, mode):
    g=original_guest
    g.schedule.update(json.loads(Path(__file__).with_name("schedule.json").read_text()))
    g.cfg["portal_booking_confirmation"]=True
    monkeypatch.setattr(portal,"email_footer",lambda *a,**kw:"Test footer")
    monkeypatch.setattr(db,"get_tenant_by_portal_slug",lambda slug:dict(id=slug,portal_slug=slug,name="Example venue"))
    today=datetime.now(scheduling.DIARY_TZ).date()
    first=today+timedelta(days=(3-today.weekday())%7+7)
    g.day=first.isoformat()
    g.next=(first+timedelta(days=1)).isoformat()
    g.choice.update(name="New Test Guest",email="fresh@example.invalid",day=g.day,window="18:15",party_size=request.param)
    if mode == "parallel":
        # Overlap each account, availability and booking request with decisions
        # for the other 11 profiles. Only the guest uses the test mailbox.
        active = profiles()
        pristine = signature(active)
        peers = [name for name in active if name != "Restaurant"]
        checks = ("A2", "A3", "B1", "B2", "C4", "P2", "P3")
        expected = {(case, name): exercise(case, name, active[name])
                    for case in checks for name in peers}
        original = g.post
        pool = ThreadPoolExecutor(max_workers=len(peers))
        request.addfinalizer(pool.shutdown)
        seen = set()
        from itertools import cycle
        sequence = cycle(checks)

        def concurrent_request(route, **kwargs):
            gate = Barrier(len(peers) + 1)
            case = next(sequence)
            seen.add(case)
            futures = {name: pool.submit(exercise, case, name, active[name], gate)
                       for name in peers}
            gate.wait(timeout=20)
            response = original(route, **kwargs)
            for name, job in futures.items():
                assert job.result(timeout=20) == expected[case, name]
            assert signature(active) == pristine
            return response

        g.post = concurrent_request
        g.controls = seen
    assert not g.contacts and not g.rows and not g.emails
    assert 'id="ps-check"' in g.client.get("/c/a").text
    assert g.post("account",action="bookings").json()=={"error":"verify"}
    assert "18:15" in g.post("times",day=g.day,party_size=request.param).json()["times"]
    proof=g.request()
    wrong=dict(proof,code="000000" if proof["code"]!="000000" else "111111")
    assert g.post("confirm",**wrong).json()=={"error":"code"}
    assert not g.contacts and not g.rows
    g.request=lambda:proof
    return g

def test_guest_roundtrip(reservation):
    g=reservation
    size=g.choice["party_size"]
    expect="Two-seat table" if size<=2 else "Four-seat table"
    receipt=dict(booked=True,window="18:15",date=g.day,ref="BK-1")
    assert g.post("confirm",**g.request()).json()==receipt
    assert len(g.emails)==2 and len(g.contacts)==len(g.rows)==1
    assert "BK-1" in g.emails[1][2] and "6:15pm" in g.emails[1][2]
    assert all(m[1]==g.choice["email"] for m in g.emails)
    assert g.row["resource_type"]==expect and g.row["status"]=="confirmed"
    assert g.row["details"]["Party size"]==str(size)
    assert g.items()[0]["window"]=="18:15"
    old=g.identity()
    assert "19:15" in g.post("alternatives",**old,day=g.next).json()["times"]
    # Block every suitable unit and make sure the original survives.
    count = next(r["count"] for r in g.schedule["resource_types"] if r["name"] == expect)
    g.rows.extend(dict(id=str(i), status="confirmed", booking_date=g.next, window="19:15",
                       resource_type=expect, length_blocks=6, start_block=77) for i in range(count))
    assert g.post("change", **old, action="move", confirm=True,
                  day=g.next, window="19:15").json() == {"error": "unavailable_time"}
    del g.rows[1:]
    assert g.identity() == old and g.items()[0]["date"] == g.day
    assert g.post("change",**old,action="move",confirm=True,day=g.next,window="19:15").json()==dict(moved=True,date=g.next,window="19:15")
    assert g.row["booking_ref"]=="BK-1" and g.row["resource_type"]==expect
    assert g.items()[0]["date"]==g.next and g.items()[0]["window"]=="19:15"
    assert g.post("change",**old,action="cancel",confirm=True).json()==dict(error="stale")
    fresh=g.identity()
    assert g.post("change",**fresh,action="cancel",confirm=True).json()==dict(cancelled=True)
    assert g.post("change",**fresh,action="cancel",confirm=True).json()==dict(error="stale")
    assert not g.items() and g.row["status"]=="cancelled" and len(g.rows)==1
    assert "19:15" in g.post("times",day=g.next,party_size=size).json()["times"]
    direct._pending[g.request()["challenge"]].expires=0
    assert g.post("confirm",**g.request()).json()==dict(error="code")
    assert not g.items()
    if hasattr(g, 'controls'):
        assert len(g.controls) == 7

def test_double_tap(guest, monkeypatch):
    overlap(guest, monkeypatch)


def test_approval(reservation):
    from app import portal_data
    g = reservation
    g.cfg["portal_reschedule_mode"] = "approve"
    change = dict(g.identity(), action="move", confirm=True, day=g.next, window="19:15")
    db.insert_email_log.side_effect = [("log", True), ("log", False)]
    portal_data.push.notify.reset_mock()
    for _ in range(2):
        assert g.post("change", **change).json() == {"requested": True}
    keys = [c.kwargs["source_message_id"] for c in db.insert_email_log.call_args_list]
    assert len(keys) == 2 and len(set(keys)) == 1
    portal_data.push.notify.assert_called_once()
    assert g.row["window"] == "18:15" and g.row["booking_date"] == g.day
