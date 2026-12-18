"""Synthetic diary and customer journeys. No mail transport or provider."""
from datetime import datetime, timedelta, timezone

import pytest

from app import concierge_responsibilities as work, requirement_evidence as evidence

START = datetime(2027, 1, 12, 10, tzinfo=timezone.utc)
BOOKING = dict(tenant_id="t", id="b", booking_date="2027-01-12", contact="a@example.test",
               start_block=40, length_blocks=4, status="confirmed", details={"Service": "Visit"})
CFG = dict(timezone="Europe/London", intake_fields=[
    dict(label="Form", required=True), dict(label="Other", required=True, services=["Remote"]),
    dict(label="Optional"), dict(label="Email", required=True)])
RULES = dict(revision=1, opening=9, closing=17, before=48, alert=24, maximum=2, gap=12, completion=True, recipient=BOOKING["contact"])


def inspect(b=BOOKING, cfg=CFG, groups=(), subjects=(), docs=()):
    return evidence.evaluate(b, cfg, {"id": "c"}, [], groups, subjects, docs)


def watch(**kw):
    return dict(dict(id="w", booking_id="b", user_id="u", tenant_id="t", revision=1, mode="notify",
                     rules=dict(RULES, scope=inspect()["scope"]), status="watching", sent=0,
                     evidence=inspect(), created_at=(START-timedelta(days=6)).isoformat()), **kw)


def test_scoped_details_completion_and_expiry():
    ev = inspect()
    assert ev["missing"] == ["Form"]
    before = START - timedelta(hours=49)
    row = watch()
    assert work.decide(row, BOOKING, ev, before)[0] == "watching"
    assert work.decide(row, BOOKING, ev, before+timedelta(hours=1))[0] == "due"
    assert work.decide(row, BOOKING, ev, START-timedelta(hours=23))[0] == "escalated"
    assert work.decide(row, BOOKING, ev, START)[0] == "expired"
    for value, result in [("TBC", "watching"), ("Received", "completed")]:
        b = dict(BOOKING, details={**BOOKING["details"], "Form": value})
        assert work.decide(row, b, inspect(b), before)[0] == result
    assert work.decide(row, dict(BOOKING,status="cancelled"), {}, before)[0] == "cancelled"
    assert work.decide(row, dict(BOOKING,contact="other"), ev, before)[0] == "review"


def test_moved_booking_and_changed_scope():
    ev = inspect(dict(BOOKING, booking_date="2027-01-13"))
    assert work.decide(watch(), BOOKING, ev, START-timedelta(hours=40))[0] == "watching"
    row = watch(rules=dict(watch()["rules"], fixed=True, anchor=START.isoformat()))
    assert work.decide(row, BOOKING, ev, START-timedelta(hours=40))[0] == "review"
    assert work.decide(watch(), BOOKING, dict(ev, scope="changed"), START)[0] == "review"


def test_documents_and_subject_proof():
    cfg = dict(CFG, intake_fields=[dict(label="File", required=True, doc=True)])
    doc = dict(id="d",booking_id="b",filename="form.pdf")
    assert inspect(cfg=cfg, docs=[doc])["review"] == ["File"]
    assert inspect(dict(BOOKING, details={"File":"form.pdf"}), cfg, docs=[doc])["result"] == "complete"
    group = dict(id="g",fields=[dict(key="expiry",label="Permit",proof=True,gate=True,required=True)])
    sub = dict(id="s",group_id="g",contact_id="c",tenant_id="t",name="First",data={"expiry":"2027-01-13"})
    b = dict(BOOKING, length_blocks=200)
    proof = dict(doc,instance_id="s",requirement_keys=["expiry"])
    assert "First · Permit" in inspect(b,CFG,[group],[sub],[proof])["missing"]
    assert inspect(BOOKING,CFG,[group],[sub],[proof])["missing"] == ["Form"]
    assert inspect(BOOKING,CFG,[group],[sub],[dict(proof,requirement_keys=[])])["review"]
    with pytest.raises(ValueError):
        inspect(BOOKING,CFG,[group],[dict(sub,tenant_id="other")],[proof])


def test_dst():
    with pytest.raises(ValueError):
        inspect(dict(BOOKING, booking_date="2027-03-28", start_block=6))
    assert inspect(dict(BOOKING, booking_date="2027-07-12"))["start"].endswith("09:00:00+00:00")


def test_worker_withdraws_draft_on_completion(monkeypatch):
    monkeypatch.setattr(work, "access", lambda *a: None)
    monkeypatch.setattr(work, "policy", lambda tid: dict(mode="auto", revision=1))
    monkeypatch.setattr(work, "reserve", lambda *a: True)
    monkeypatch.setattr(work.db, "get_booking", lambda *a: BOOKING)
    monkeypatch.setattr(evidence, "read", lambda b: dict(inspect(),result="complete",missing=[]))
    monkeypatch.setattr(work, "save", lambda row, **kw: kw)
    result = work.tick(watch(status="draft",draft={"body":"obsolete"}),START-timedelta(days=3))
    assert result["status"] == "completed" and result["draft"] is None and result["next_at"] is None


@pytest.fixture
def journey(monkeypatch):
    now = START-timedelta(hours=46)
    monkeypatch.setattr(work.checks, "now", lambda: now)
    monkeypatch.setattr(work, "access", lambda *a: None)
    monkeypatch.setattr(work, "policy", lambda tid: dict(mode="auto", revision=1))
    monkeypatch.setattr(work, "reserve", lambda *a: True)
    monkeypatch.setattr(work.settings, "concierge_requirement_delivery", True)
    monkeypatch.setattr(work.db, "get_booking", lambda *a: BOOKING)
    monkeypatch.setattr(evidence, "read", lambda b: inspect())
    monkeypatch.setattr(work, "save", lambda row, **kw: dict(row, **kw))
    monkeypatch.setattr(work.mail, "sender", lambda *a: ("box", "owner@example.test"))
    monkeypatch.setattr(work.mail, "contact_ok", lambda *a: None)
    monkeypatch.setattr(work.mail, "conversation", lambda *a: None)
    monkeypatch.setattr(work.db, "get_tenant_config", lambda *a: {"draft_hold": False})
    monkeypatch.setattr(work.db, "effective_config", lambda *a: {"sign_off": "Thank you,\nThe team"})
    sent = []
    def deliver(tid, draft, auto):
        sent.append((draft, auto))
        return {"id":"sent1", "sent_at": now.isoformat()}
    monkeypatch.setattr(work.mail, "deliver", deliver)
    row = watch(mode="draft",rules=dict(watch()["rules"],box="box",sender="owner@example.test"))
    return row, now, sent


def test_approval_continues_watching(journey):
    row, now, sent = journey
    draft = work.tick(row,now)
    assert not sent and draft["status"] == "draft" and "Form" in draft["draft"]["body"]
    assert "Other" not in draft["draft"]["body"]
    saved = work.control(draft, "approve")
    assert saved["sent"] == 1 and saved["status"] == "watching" and saved["draft"] is None
    assert work.tick(saved,now)["status"] == "watching" and len(sent) == 1


def test_new_reply_and_last_second_changes(journey,monkeypatch):
    row, now, sent = journey
    draft = work.tick(row,now)
    def reply(*a):
        raise work.mail.Hold("New reply")
    monkeypatch.setattr(work.mail, "conversation", reply)
    assert work.tick(draft,now)["draft"] is None
    assert work.control(draft, "approve")["status"] == "review"
    monkeypatch.setattr(work.mail, "conversation", lambda *a: None)
    reads = iter([inspect(), dict(inspect(),result="complete")])
    monkeypatch.setattr(evidence, "read", lambda b: next(reads))
    assert work.control(draft, "approve")["draft"] is None
    assert not sent


def test_interrupted_delivery_never_retries(journey,monkeypatch):
    row, now, sent = journey
    draft = work.tick(row,now)
    def fail(*a):
        raise TimeoutError()
    monkeypatch.setattr(work.mail, "deliver", fail)
    result = work.control(draft, "approve")
    assert result["status"] == "uncertain" and not result["next_at"]
    with pytest.raises(work.Error):
        work.control(result, "approve")
    assert work.tick(dict(draft,status="sending"),now)["status"] == "uncertain"
    assert not sent


def test_auto_is_independent_and_capped(journey, monkeypatch):
    row, now, sent = journey
    row = dict(row, mode="auto", rules=dict(row["rules"],maximum=1))
    result = work.tick(row,now)
    assert len(sent) == 1 and sent[0][1] and "automated" in sent[0][0]["body"]
    assert result["sent"] == 1 and result["status"] == "watching"
    assert work.tick(result,now+timedelta(hours=13))["status"] == "watching"
    monkeypatch.setattr(work, "policy", lambda _:dict(mode="off", revision=2))
    assert work.tick(row,now)["status"] == "paused" and len(sent) == 1


def test_quiet_hours_pause_and_competing_job(journey,monkeypatch):
    row, now, sent = journey
    row = dict(row,mode="auto")
    assert work.tick(row,now+timedelta(hours=8))["status"] == "watching"
    monkeypatch.setattr(work, "reserve", lambda *a: False)
    assert work.tick(row,now)["status"] == "review"
    monkeypatch.setattr(work.db, "get_tenant_config", lambda *a: {"draft_hold":True})
    assert work.tick(row,now)["status"] == "review" and not sent


def test_standing_consent_and_fixed_time(journey,monkeypatch):
    row, now, sent = journey
    p = dict(mode="draft",rules=RULES,revision=1,standing=True,user_id="u")
    plan = work.prepare("t",BOOKING,p,standing=True)
    assert plan["mode"] == "draft" and plan["standing"]
    monkeypatch.setattr(work, "policy", lambda t:p)
    assert work.permission(dict(plan,user_id="u",tenant_id="t"))
    assert not work.permission(dict(plan,user_id="other",tenant_id="t"))
    with pytest.raises(work.Error):
        work.prepare("t",BOOKING,p,"auto",standing=True)
    plan = work.prepare("t",BOOKING,p,"notify","2027-01-10T14:00","2027-01-11T09:00")
    assert work.deadlines(plan["rules"],START)[0].hour == 14
    with pytest.raises(work.Error):
        work.configure("t","u",1,"draft",True,dict(work.DEFAULTS,maximum=4))


def test_resolve_uncertain_once(journey):
    row, now, sent = journey
    result = work.resolve(dict(row,status="uncertain"),True)
    assert result["sent"] == 1 and result["status"] == "review"
    with pytest.raises(work.Error):
        work.resolve(result,True)


def test_private_review_still_observes_completion(journey,monkeypatch):
    row, now, sent = journey
    row = dict(row, status="review",rules=dict(row["rules"],anchor=START.isoformat()))
    assert work.tick(row,now)["next_at"]
    monkeypatch.setattr(evidence,"read",lambda b:dict(inspect(),result="complete",missing=[]))
    assert work.tick(row,now)["status"] == "completed"
    assert not sent


def test_draft_voice_once_then_current_evidence(journey,monkeypatch):
    from types import SimpleNamespace
    from app import agent, usage
    row, now, sent = journey
    calls=[]
    async def compose(*a,**kw):
        calls.append(kw["tenant_id"])
        return SimpleNamespace(text="Please return the Form.",model="mock",usage={})
    monkeypatch.setattr(work.db,"effective_config",lambda *a:dict(tone="Warm"))
    monkeypatch.setattr(agent,"compose_outbound",compose)
    monkeypatch.setattr(usage,"record_anthropic",lambda *a,**k:None)
    first=work.tick(row,now)
    second=work.tick(first,now)
    assert second["draft"]["body"] == "Please return the Form."
    assert work.control(second,"approve")["sent"] == 1
    assert calls == ["t"] and len(sent) == 1


def test_real_envelope_and_mock_transport(monkeypatch):
    from unittest.mock import MagicMock
    from app import requirement_mail as mail
    from types import SimpleNamespace
    row=watch(mode="auto",rules=dict(watch()["rules"],box="main",sender="test@example.test"))
    monkeypatch.setattr(mail.tenant_outreach,"identities",lambda tid:[dict(id="main",address="test@example.test")])
    monkeypatch.setattr(mail.settings,"launch_schema",True)
    monkeypatch.setattr(mail.db,"is_ignored",lambda *a:False)
    monkeypatch.setattr(mail.db,"get_contact_draft_stats",lambda *a:None)
    monkeypatch.setattr(mail.db,"own_mailbox_addresses",lambda tid:set())
    monkeypatch.setattr(mail.db,"get_tenant_config",lambda *a,**kw:dict(draft_hold=False,auto_send=False))
    q=MagicMock()
    for name in ("table","select","eq","ilike","limit","order","in_","gte","or_"):
        getattr(q,name).return_value=q
    q.execute.return_value=SimpleNamespace(data=[])
    receipts=[]
    def insert(receipt):
        receipts.append(receipt)
        q.execute.return_value=SimpleNamespace(data=receipts)
        return q
    q.insert.side_effect=insert
    monkeypatch.setattr(mail.db,"db",lambda:q)
    monkeypatch.setattr(mail.db,"get_mailbox_config",lambda *a,**kw:None)
    sent=[]
    async def transport(*a,**kw):
        sent.append((a,kw))
    monkeypatch.setattr(mail.mailbox,"send_mail",transport)
    draft=mail.envelope(row,BOOKING,inspect())
    saved=mail.deliver("t",dict(draft,token="unique"),True)
    assert sent[0][0][1]=="a@example.test" and sent[0][1]["expected_sender"]=="test@example.test"
    assert saved["status"]=="sent" and saved["sent_via"]=="auto"
    monkeypatch.setattr(mail.db,"is_ignored",lambda *a:True)
    with pytest.raises(mail.Hold):
        mail.envelope(row,BOOKING,inspect())


def test_standing_scan_does_not_repeat_or_backfill(journey,monkeypatch):
    from unittest.mock import MagicMock
    row, now, sent = journey
    policy = dict(tenant_id="t",user_id="u",standing=True,mode="draft",revision=1,
                  rules=dict(RULES,since=now.isoformat()))
    known = dict(BOOKING,id="existing")
    created=[]
    q=MagicMock()
    for f in ("table","select","eq","gte","order"):
        getattr(q,f).return_value=q
    monkeypatch.setattr(work.db,"db",lambda:q)
    monkeypatch.setattr(work,"enabled",lambda:True)
    pages=iter([[policy],[dict(booking_id="existing")],[known,BOOKING]])
    def read(build):
        build("exact")
        return next(pages)
    monkeypatch.setattr(work.db,"_all_rows",read)
    monkeypatch.setattr(work,"register",lambda tid,uid,plan:created.append(plan))
    work.enrol()
    q.gte.assert_any_call("created_at",now.isoformat())
    q.eq.assert_any_call("status","confirmed")
    assert len(created)==1 and created[0]["booking_id"]=="b" and created[0]["standing"]


def test_denied_access_and_stale_controls(journey,monkeypatch):
    row,now,sent=journey
    monkeypatch.setattr(work,"owned",lambda *a:row)
    with pytest.raises(work.Error):
        work.change("t","u","w",0,"cancel",None)
    assert work.control(row,"pause")["next_at"] is None
    monkeypatch.setattr(work,"access",lambda *a: (_ for _ in ()).throw(work.Error("Revoked")))
    result=work.tick(row,now)
    assert result["status"]=="cancelled" and result["notice"] is None and not sent
