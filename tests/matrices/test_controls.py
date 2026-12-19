"""Same-release comparisons of decision logic only. Uses disposable test fixtures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from threading import Barrier
from copy import deepcopy
import json, random, pytest
from app import booking_automation, debrief, people, concierge_actions
from tests.test_responsibilities import inspect, BOOKING, START, watch, work
from tests.test_personal_debrief import connection, sent, personal
from tests.matrices.test_parallel import NAMES, TOPICS, profiles, signature

def exercise(test, name, cfg, sync=None):
    i=NAMES.index(name)
    if sync: sync.wait(timeout=20)
    if test in ["A2","A3"]:
        answers=[]
        for intent in (["new"] if test=="A2" else ["move","cancel"]):
            key={"new":"auto_book","move":"auto_reschedule","cancel":"auto_cancel"}[intent]
            state={"bookings":[{"status":"offered"}]} if intent=="new" else dict(
                requested_change=True,calls=[(intent+"_booking",{},{"ok":True})])
            for enabled in (True,False):
                perms=dict(cfg,auto_send=True,auto_book=not enabled,auto_reschedule=not enabled,auto_cancel=not enabled)
                perms[key]=enabled
                result=booking_automation.decision(SimpleNamespace(booking_intent=intent),state,
                        dict(subject=TOPICS[name],body="Please help."),dict(scheduling=True),perms)
                assert (result==(key,"") if enabled else result[0] is None and result[1]),(name,result)
                answers.append(result)
        return answers
    if test=="B1":
        member=people.member({"role":"staff","scopes":{"pages":["inbox"],"mailboxes":["mine"]}})
        data=personal(member,connection([sent(),sent(mailbox_id="other")]),
                 waiting=[dict(mailbox_id="other")]+[dict(mailbox_id="mine") for _ in range(i+1)])
        expected="1 reply awaiting review" if i==0 else f"{i+1} replies awaiting review"
        assert data["review"][0][0]==expected and not data["ahead"]
        assert data["done"][1][0]=="1 reply sent automatically"
        return data["review"]
    if test=="B2":
        assert debrief.compose({},START.date(),at=START) is None
        line=debrief.compose(dict(drafts=dict(count=i+1,oldest_days=0)),START.date(),at=START)["body"]
        assert line==("1 draft waiting" if i==0 else f"{i+1} drafts waiting")
        return line
    if test=="C4":
        assert not concierge_actions.may_do({"role":"staff"},"schedule_check")
        assert concierge_actions.may_do({"role":"owner"},"schedule_check")
        return ["denied","permitted"]
    if test in ["P2","P3"]:
        label=TOPICS[name]
        scope=dict(timezone="Europe/London",intake_fields=[dict(label=label,required=True)])
        booking=dict(BOOKING,tenant_id=name)
        evidence=inspect(booking,scope)
        assert evidence["missing"]==[label]
        row=watch(tenant_id=name,evidence=evidence)
        row["rules"]["scope"]=evidence["scope"]
        def decide(b,h):
            return work.decide(row,b,inspect(b,scope),START-timedelta(hours=h))[0]
        if test=="P2":
            events=[decide(booking,h) for h in [49,48,23,0]]
            assert events==["watching","due","escalated","expired"]
        else:
            events=[decide(dict(booking,details={**booking["details"],label:answer}),49) for answer in ["TBC","Received"]]
            events.append(decide(dict(booking,status="cancelled"),49))
            assert events==["watching","completed","cancelled"]
        return events

@pytest.mark.parametrize("case",["A2","A3","B1","B2","C4","P2","P3"])
def test_control(case):
    configs=profiles()
    original=signature(configs)
    expected={name:exercise(case,name,configs[name]) for name in NAMES}
    assert all(r is not None for r in expected.values())
    for repeat in range(5):
        order=list(NAMES)
        random.Random(100+repeat).shuffle(order)
        gate=Barrier(len(order))
        with ThreadPoolExecutor(max_workers=len(order)) as pool:
            results={name:pool.submit(exercise,case,name,configs[name],gate) for name in order}
            got={name:task.result(timeout=30) for name,task in results.items()}
        assert got==expected
        assert signature(configs)==original
    print(json.dumps(dict(case=case,profiles=len(expected),rounds=5,outputs=signature(expected),setup=original)))
