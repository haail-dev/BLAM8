import json
from pathlib import Path
import pytest
from app import db
from tests.test_inbound_depth import _unit_cfg,_exec,_row

@pytest.mark.parametrize("strict,party,expected",[(False,2,"Four-seat table"),(True,2,None),(False,4,"Four-seat table"),(True,4,"Four-seat table")])
def test_four_small_tables_busy(monkeypatch,strict,party,expected):
    cfg={**_unit_cfg(), **json.loads(Path(__file__).with_name("schedule.json").read_text())}
    assert cfg["party_size"]["allow_larger"] is False
    cfg["party_size"]["allow_larger"]=not strict
    day="2026-06-17"
    busy=[_row(day,72,6,resource_type="Two-seat table",id="unit"+str(i)) for i in range(4)]
    rows=[]
    monkeypatch.setattr(db,"crm_list_field_definitions",lambda *a,**k:[])
    call,_=_exec(monkeypatch,cfg,busy,rows,service_types=cfg["service_types"],intake_fields=cfg["intake_fields"])
    times=call("check_availability",dict(date_from=day,date_to=day,party_size=party))["available"]
    by_time={s["window"]:s["resource"] for s in times}
    assert by_time.get("18:00")==by_time.get("19:30")==expected
    assert by_time["19:45"]==("Two-seat table" if party==2 else "Four-seat table")
    result=call("hold_booking",dict(date=day,window="18:00",party_size=party,details={"Customer name":"Sam","Party size":str(party)},summary="Test"))
    assert bool(result.get("held"))==bool(expected)
    assert [r["resource_type"] for r in rows]==([expected] if expected else [])

def test_saved_policy_matches_couples_rule(monkeypatch):
    cfg={**_unit_cfg(), **json.loads(Path(__file__).with_name("schedule.json").read_text())}
    day="2026-06-17"
    busy=[_row(day,72,6,resource_type="Two-seat table",id="unit"+str(i)) for i in range(4)]
    monkeypatch.setattr(db,"crm_list_field_definitions",lambda *a,**k:[])
    call,_=_exec(monkeypatch,cfg,busy,[],service_types=cfg["service_types"],intake_fields=cfg["intake_fields"])
    starts=call("check_availability",dict(date_from=day,date_to=day,party_size=2))["available"]
    offered=[(s["window"],s["resource"]) for s in starts if s["window"]>="18:00"]
    assert offered[0]==("19:45","Two-seat table"),offered[0]
