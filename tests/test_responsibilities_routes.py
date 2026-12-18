"""Actual confirmation and settings routes, with synthetic storage."""
from datetime import datetime, timezone
from uuid import uuid4

from app import concierge_actions as actions, concierge_responsibilities as work, requirement_evidence
from app.auth import TenantCtx, require_onboarded
from app.main import app
from app.security import require_csrf
from tests.test_concierge_checks import active  # noqa: F401
from tests.test_concierge_tap_only_delete import T1, _post, world, qrig, rig  # noqa: F401
from tests.test_responsibilities import BOOKING, inspect
from tests.test_settings_fold import _env, client  # noqa: F401


def test_monitor_card_requires_tap_and_fresh_evidence(world,active,monkeypatch):
    booking = dict(BOOKING,tenant_id=T1,id=str(uuid4()),booking_ref="BK-77")
    monkeypatch.setattr(work.settings,"concierge_responsibilities",True)
    monkeypatch.setattr(work.db,"get_booking",lambda *a,**kw:booking)
    monkeypatch.setattr(work,"policy",lambda t:dict(rules=work.DEFAULTS,mode="notify",revision=2))
    monkeypatch.setattr(requirement_evidence,"read",lambda b:inspect())
    card = actions.stage(T1,world.store,dict(kind="schedule_check",scope="booking_requirements",
                         booking_id=booking["id"]),full_qa=True,scheduling_on=True,user_id="u1")
    assert card["tap_only"] and card["requirement"]["missing"] == ["Form"]
    world.store.s["concierge_proposals"].append(dict(world.proposals[-1], id=card["proposal_id"],
        user_id="u1",status="pending",result={},executed_at=None,created_at=datetime.now(timezone.utc).isoformat()))
    world.store.s[work.TABLE]=[]
    for via, mode in [("words","notify"),("tap","auto")]:
        assert _post(world,card,confirm_via=via,requirement=dict(mode=mode)).json()["state"] == "pending"
    assert not world.store.s[work.TABLE]
    result = _post(world,card,confirm_via="tap",requirement=dict(mode="notify")).json()
    assert result["ok"], result
    assert _post(world,card,confirm_via="tap",requirement=dict(mode="notify")).json() == result
    assert len(world.store.s[work.TABLE]) == 1


def test_settings_and_consent(client,monkeypatch):
    _env(monkeypatch,modules=("scheduling",))
    monkeypatch.setattr(work.db,"list_conversations",lambda *a,**k:[])
    monkeypatch.setattr(work.db,"get_member",lambda *a,**k:dict(role="owner",active=True,user_id="u1"))
    app.dependency_overrides[require_onboarded] = lambda:TenantCtx(tenant_id="t1",client=None,user_id="u1")
    app.dependency_overrides[require_csrf] = lambda:None
    monkeypatch.setattr(work,"enabled",lambda:True)
    monkeypatch.setattr(work,"access",lambda *a:None)
    monkeypatch.setattr(work,"policy",lambda t:dict(mode="off",rules=work.DEFAULTS,standing=False,revision=0))
    html=client.get("/app/settings").text
    assert 'id="requirement-automation"' in html and "Watch all new confirmed bookings" in html
    data=dict(work.DEFAULTS,mode="draft",revision=0,standing=True)
    path="/app/settings/automation/requirements"
    assert client.post(path,data=data).status_code == 422
    saved=[]
    monkeypatch.setattr(work,"configure",lambda *a:saved.append(a))
    response=client.post(path,data=dict(data,consent=True),follow_redirects=False)
    assert response.status_code == 303 and saved[0][0:5] == ("t1","u1",0,"draft",True)
    assert saved[0][5] == work.DEFAULTS
