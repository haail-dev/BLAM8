"""Read-only checks against one app import. All data and services are synthetic."""
import asyncio, json, random, hashlib, threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from app import db, knowledge as kb, product_knowledge, portal_data, scheduling
from app.knowledge_collection import subject_plan
from tests.test_inbound_depth import OPEN, PRICED, NOW, _unit_cfg, _row

DAY="2026-06-17"
TOPICS={"Restaurant":"Sitting duration","Room stays":"Arrival time","Kennels":"Vaccination records",
        "Group lessons":"Group size","Hair appointments":"Patch tests","Plumbing":"Call out area",
        "Property management":"Repair reporting","Wedding photography":"Gallery delivery",
        "Wedding venue":"Venue hire","Driving lessons":"Collection point",
        "Equipment hire":"Returns policy","Garage / MOT":"Vehicle drop off"}
NAMES=list(TOPICS)
def profiles():
    p={}
    for i,name in enumerate(NAMES):
        cfg=deepcopy(OPEN)
        if i==0:
            cfg={**_unit_cfg(),**json.loads(Path(__file__).with_name("schedule.json").read_text())}
        elif i in [1,2]:
            cfg=deepcopy(PRICED)
            cfg["stay_pricing"]["rate"]=[0,80,35][i]
        elif i==3:
            cfg.update(capacity_per_window=8,party_size=dict(enabled=True,max_people=8),
                       service_types=[dict(name="Class",minutes=60)])
        elif i==10:
            cfg.update(resource_types=[dict(name="Kit",count=3,rate=25,rate_unit="day")])
        else:
            cfg.update(windows="slots",open_time=f"{i+3:02d}:00",close_time="18:00",slot_minutes=30)
        p[name]=cfg
    return p

def busy(tid,*a,**kw):
    if tid=="Restaurant":
        return [_row(DAY,72,6,id=str(j),resource_type="Two-seat table") for j in range(4)]
    if tid=="Group lessons":
        return [_row(DAY,36,4,window="09:00",quantity=6)]
    if tid=="Equipment hire":
        return [_row("2026-06-20",0,288,resource_type="Kit",quantity=2)]
    return []

def signature(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()

def test_multiple_owners(monkeypatch):
    active=profiles()
    pristine=signature(active)
    def read(tid,*a,**kw):
        return deepcopy(active[tid])
    patch=monkeypatch.setattr
    patch(db,"get_scheduling_config",read)
    patch(db,"list_active_bookings",busy)
    patch(db,"crm_list_field_definitions",lambda *a,**kw:[])
    patch(db,"offered_bookings_for_contact",lambda *a,**kw:[])
    patch(db,"release_offered_for_contact",lambda *a,**kw:0)
    def no_write(*args, **kwargs):
        raise AssertionError("An invalid hold reached the database")
    patch(db,"insert_stay_booking",no_write)
    patch(portal_data,"_trace",lambda *a,**kw:None)
    patch(product_knowledge,"enabled",lambda *a:False)
    patch(kb,"is_configured",lambda:True)
    patch(kb.usage,"record_voyage",lambda *a,**kw:None)
    async def embed(s):
        return [0.01],1
    patch(kb.embeddings,"embed_query",embed)
    def note(t):
        return "Information for guests. "*40+"Only here: "+TOPICS[t]
    def match(tid,vector,limit,mailbox_id=None):
        assert mailbox_id is None and limit>=48
        return [dict(source="Policy",content=note(tid),similarity=0.99)]
    patch(db,"match_knowledge_chunks",match)

    def run(t,barrier=None):
        if barrier: barrier.wait(timeout=20)
        cfg=read(t)
        owner=dict(goals="Answer enquiries",onboarding_state={"knowledge_scope":{"subjects":[TOPICS[t]]}})
        review=dict(sources=[dict(source="Restricted",content="Private",mailbox_id="different")],brief="",reviews=[])
        plan=subject_plan(owner,review)
        assert len(plan["items"])==1 and TOPICS[t].lower() in str(plan["items"][0]).lower() and "Restricted" not in str(plan), (t,plan)
        entries=asyncio.run(portal_data._search_knowledge_base(SimpleNamespace(tenant_id=t),dict(query="Policy")))["entries"]
        assert entries==[dict(source="Policy",content=note(t))],t
        call,_=scheduling.make_executor(t,contact="same@example.invalid",now=NOW,existing_bookings=[],
                service_types=cfg.get("service_types",[]),intake_fields=cfg.get("intake_fields",[]),
                stay=t in ("Room stays","Kennels","Equipment hire"))
        if barrier: barrier.wait(timeout=20)
        def check(**kw):
            return call("check_availability",kw)
        def times(**kw):
            return check(date_from=DAY,date_to=DAY,**kw)["available"]
        if t=="Restaurant":
            result=times(party_size=2)
            slots={s["window"]:s["resource"] for s in result}
            current=None if cfg["party_size"].get("allow_larger")==False else "Four-seat table"
            assert slots.get("18:00")==slots.get("19:30")==current and slots["19:45"]=="Two-seat table"
            if current is None:
                assert any(s["window"] == "18:00" and s["resource"] == "Four-seat table"
                           for s in times(party_size=4))
                hold = call("hold_booking", dict(date=DAY, window="18:00", party_size=2,
                            details={"Customer name": "Test", "Party size": "2"}, summary="Test"))
                assert hold.get("error") and not hold.get("held"), hold
        elif t in ("Room stays","Kennels"):
            def stay(end):
                return check(arrival="2026-06-20T14:00",departure=f"2026-06-{end}T10:00")
            assert stay(21)["error"]=="min_nights"
            result=stay(23)
            assert result["available"] and result["quote"]["amount"]==3*cfg["stay_pricing"]["rate"]
        elif t=="Group lessons":
            result=[times(service="Class",party_size=n) for n in [2,3]]
            assert [x[0]["window"] for x in result]==["09:00","10:00"],result
        elif t=="Equipment hire":
            result=[check(arrival="2026-06-20T09:00",departure="2026-06-22T17:00",resource="Kit",quantity=n) for n in (1,2)]
            assert [x.get("available") for x in result]==[True,False],result
        else:
            result=times()
            assert result[0]["window"]==cfg["open_time"] and result[-1]["window"]=="17:30",(t,result[:1],result[-1:])
        return signature([result,entries,plan["items"][0]["question"]])

    def parallel(seed):
        order=NAMES.copy()
        random.Random(seed).shuffle(order)
        barrier=threading.Barrier(len(order))
        with ThreadPoolExecutor(max_workers=len(order)) as pool:
            futures={t:pool.submit(run,t,barrier) for t in order}
            return {t:f.result() for t,f in futures.items()}
    baseline={t:run(t) for t in NAMES}
    golden=json.loads(Path(__file__).with_name("expected.json").read_text())
    assert golden["fixtures"]==pristine, "Setup drift"
    assert golden["replies"]==baseline, "Solo output changed from the reviewed baseline"
    for i in range(5):
        assert parallel(i)==baseline
        assert signature(active)==pristine
    for i,t in enumerate(["Restaurant","Kennels","Plumbing"]):
        active=profiles()
        if t=="Restaurant": active[t]["party_size"]["allow_larger"]=True
        if t=="Kennels": active[t]["stay_pricing"]["rate"]=41
        if t=="Plumbing": active[t]["open_time"]="08:30"
        before=signature(active)
        changed=parallel(10+i)
        assert {k for k in baseline if baseline[k]!=changed[k]}=={t}
        assert signature(active)==before
        print("Changed only",t)
    active=profiles()
    assert parallel(20)==baseline and signature(active)==pristine
    print("Restored all 12. Fixture fingerprint",pristine)
    for name in NAMES: print(name,baseline[name])
