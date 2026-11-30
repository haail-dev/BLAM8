from pathlib import Path
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app import concierge_routes, db, onboarding, onboarding_journey as journey
from app.auth import TenantCtx, require_tenant
from app.main import app


@pytest.mark.parametrize("step,target", [("interview","mailbox"),("mailbox","voice"),("voice","records")])
def test_application_order_and_destinations(step,target):
    state = journey.describe(step,connected=True)
    assert list(journey.STEPS) == onboarding.STEPS
    assert state["next"]["href"] == ("/app/setup/" if target == "records" else "/onboarding/")+target
    assert state["requires_click"] is True
    assert state["saved_completion"] == {}  # viewing a step does not prove earlier saves


def test_knowledge_is_final_and_opens_today():
    state = journey.describe("knowledge")
    assert [step["id"] for step in state["order"]] == ["interview", "mailbox", "voice", "records", "charges", "diary", "knowledge"]
    assert state["next"]["href"] == "/app/"


@pytest.mark.parametrize("connected",[True,False,None])
def test_navigation_reply_uses_verified_connection(connected):
    text=journey.navigation_reply(journey.describe("mailbox",connected=connected))
    assert "Voice" in text and "Diary" not in text
    assert ("cannot verify" in text) == (connected is not True)


def test_navigation_turn_cannot_invent_order_or_execute(monkeypatch):
    app.dependency_overrides[require_tenant] = lambda: TenantCtx("tenant",None)
    monkeypatch.setattr(concierge_routes.fairuse,"onboarding_allowed",lambda *a,**kw:True)
    monkeypatch.setattr(db,"get_tenant",lambda *a,**kw:{"industry":"Example"})
    monkeypatch.setattr(db,"get_tenant_config",lambda *a,**kw:{"voice_profile_source":None})
    monkeypatch.setattr(db,"get_connection_status",lambda *a,**kw:{"id":"mailbox"})
    monkeypatch.setattr(concierge_routes,"_tenant_context",lambda *a:{})
    async def forbidden(*a,**kw): pytest.fail("Navigation uses authoritative state, not a model reconstruction")
    monkeypatch.setattr(concierge_routes.concierge,"answer_onboarding",forbidden)
    try:
        response=TestClient(app).post("/concierge/onboard",json={"step":"mailbox",
            "question":"The inbox is connected. Please take me to the Voice step so I can look it over."})
        assert response.status_code == 200
        result=response.json()
        assert "Next is Voice" in result["reply"]
        assert "Nothing is submitted" in result["reply"]
        assert result["form_fill"] == {} and result["notes"] == []
        assert result["journey"]["saved_completion"]["mailbox"] is True
        assert result["journey"]["next"]["href"] == "/onboarding/voice"
    finally:
        app.dependency_overrides.clear()


def test_navigation_detection_does_not_swallow_field_changes():
    assert journey.is_navigation_request("That looks right. Please save it and take me to Customer inbox.")
    assert not journey.is_navigation_request("Please change the name, then take me to the next step.")


def test_readiness_and_explicit_click_replay():
    root=Path(__file__).resolve().parents[1]
    node=shutil.which("node")
    assert node,"Node is required for the offline journey replay"
    result=subprocess.run([node,"tests/replays/onboarding_journey_replay.mjs"],cwd=root,capture_output=True,text=True,timeout=30)
    assert result.returncode == 0,result.stdout+result.stderr

def test_in_progress_owner_can_open_native_setup_but_still_needs_knowledge(monkeypatch):
    import asyncio
    from starlette.requests import Request
    from app import auth
    ctx = TenantCtx("in-progress", None)
    cfg = {"onboarding_state": {"guide": {"status": "active", "final_knowledge": True}}}
    monkeypatch.setattr(auth.navcache, "get_or_fill", lambda *a, **kw: False)
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **kw: cfg)
    def enter(path):
        return asyncio.run(auth.require_onboarded(Request({"type":"http", "path": path, "method":"GET", "headers":[]}), ctx))
    assert enter("/app/diary/dependants") == ctx
    with pytest.raises(auth.OnboardingRedirect):
        enter("/app/")
    with pytest.raises(auth.OnboardingRedirect):
        enter("/app/diary/cancel-all")
    cfg.clear()
    with pytest.raises(auth.OnboardingRedirect):
        enter("/app/diary/dependants")


def test_finished_settings_handoff_retains_legacy_destination():
    from app import guided_setup, onboarding_contract
    for final, destination in ((True, "/onboarding/knowledge"), (False, "/app/")):
        state = onboarding_contract.neutral_state()
        state["guide"] = dict(guided_setup.neutral(), current="finished", status="finished", final_knowledge=final)
        stops = guided_setup.steps(dict(state=state, modules=set(), cfg={}, groups=[]))
        assert stops[-1]["href"] == destination


def test_resumed_knowledge_keeps_the_saved_settings_order():
    cfg = {"onboarding_state": {"guide": {"status": "finished", "final_knowledge": True}}}
    page = onboarding._step_ctx("knowledge", story_cfg=cfg)
    assert [item["key"] for item in page["tuning"]] == ["records", "diary", "charges"]
    assert [item["id"] for item in page["journey"]["order"]][3:6] == ["records", "diary", "charges"]


def test_knowledge_preview_reads_current_tenant_edits_without_writing(monkeypatch):
    from app import knowledge_review, onboarding_routes
    tenant = TenantCtx("preview-owner", None)
    data = {"sources": [], "reviews": [{"state": "pending", "payload": {
        "entries": [{"id": "a", "label": "Hours", "content": "9 to 5"},
                    {"id": "b", "label": "Obsolete", "content": "Discard me"}],
        "draft_review_choices": {"content_a": "10 to 4", "action_b": "discard"}}}]}
    seen = []
    monkeypatch.setattr(onboarding_routes, "require_manager", lambda ctx: seen.append(ctx.tenant_id))
    monkeypatch.setattr(knowledge_review, "load", lambda key: data if key == tenant.tenant_id else pytest.fail(key))
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **kw: {"business_brief": "Property management"})
    monkeypatch.setattr(db, "get_scheduling_config", lambda *a, **kw: {})
    monkeypatch.setattr(db, "get_invoice_settings", lambda *a, **kw: {})
    app.dependency_overrides[require_tenant] = lambda: tenant
    try:
        response = TestClient(app).get("/onboarding/knowledge/preview")
        assert response.status_code == 200
        assert "no-store" in response.headers["cache-control"]
        entries = response.json()["entries"]
        assert {"label": "Hours", "content": "10 to 4"} in entries
        assert any(note.get("setup_brief") for note in entries)
        assert all(note["label"] != "Obsolete" for note in entries)
        assert data["reviews"][0]["payload"]["entries"][0]["content"] == "9 to 5"
        assert seen == [tenant.tenant_id]
    finally:
        app.dependency_overrides.pop(require_tenant)
