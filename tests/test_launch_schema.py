"""Compatibility with the separate, initially empty launch database."""
import asyncio
import runpy
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import admin, auth_routes, billing, billing_routes, db, guards, journey, oauth, onboarding, plans, usage
from app import main, scheduler
from app.config import settings
from app.templating import templates


@pytest.fixture
def launch(monkeypatch):
    monkeypatch.setattr(settings, "launch_schema", True)
    monkeypatch.setattr(settings, "internal_test_tenant_id", "example")
    monkeypatch.setattr(settings, "admin_outreach_interval_seconds", 10)


def test_launch_router_and_jobs(launch, monkeypatch):
    # Build a fresh route table without changing the regular suite's app.
    monkeypatch.setattr(templates.env, "globals", templates.env.globals.copy())
    monkeypatch.setattr(templates.env, "cache", {})
    ns = runpy.run_path(main.__file__)
    app = ns["app"]
    paths = {r.path for r in app.routes}
    assert {"/app/diary", "/app/conversations", "/app/crm", "/billing/plans",
            "/app/concierge", "/oauth/status", "/stripe/webhook", "/admin"} <= paths
    for prefix in ("/partner", "/partners", "/admin/partners", "/admin/voice-crm",
                   "/admin/outreach", "/admin/src", "/admin/os-access", "/admin/withdrawals",
                   "/app/modules", "/app/os", "/app/outreach", "/app/plan", "/app/phone",
                   "/app/fsm", "/app/tms", "/app/board", "/app/driver", "/app/fleet",
                   "/app/shop", "/app/assets", "/app/practice", "/app/events", "/app/wholesale",
                   "/billing/request-os-access", "/webhook/sms", "/app/channels", "/track"):
        assert not any(p == prefix or p.startswith(prefix + "/") for p in paths), prefix
    assert "/admin/tenants/{tenant_id}/os-access" not in paths
    assert "/app/plan" in {r.path for r in main.app.routes}
    client = TestClient(app)
    for url in ("/pages", "/login?partner=1&ref=x", "/stripe", "/llms.txt", "/sitemap.xml"):
        response = client.get(url)
        assert response.status_code == 200
        assert "/partners" not in response.text and "/partner/join" not in response.text
        assert 'href="/app/plan"' not in response.text
    for url in ("/capabilities", "/llms.txt"):
        response = client.get(url)
        assert response.status_code == 200
        for unavailable in ("Field OS", "live voice", "missed-call", "founding partners", "what-is-an-os-module"):
            assert unavailable not in response.text
    assert client.get("/app/plan").status_code == 404

    jobs = []
    async def record(*args):
        jobs.append(args[-1])
    async def run():
        ns["_start_daily_jobs"].__globals__["background_jobs_on"] = lambda: True
        await ns["_start_daily_jobs"]()
        await asyncio.sleep(0)
    monkeypatch.setattr(scheduler, "run_every", record)
    monkeypatch.setattr(scheduler, "run_daily", record)
    asyncio.run(run())
    assert {"crm_sequences", "job_sheets", "send_reminders", "morning_debrief"} <= set(jobs)
    assert not set(jobs).intersection({
        "scheduled_plan", "admin_outreach", "send_recall", "wholesale-standing",
        "deposit_lifecycle", "assemble_run_sheets", "send_service_reminders",
        "send_handover_reminders", "chase_stakeholders", "score_no_shows",
        "send_appointment_reminders", "send_best_before", "release_stale_reservations", "ready_reminders",
    })


def test_launch_subscriptions_and_preview(launch, monkeypatch):
    updates = {}
    monkeypatch.setattr(db, "get_tenant", lambda t: {"industry": "logistics"})
    monkeypatch.setattr(db, "set_module_active", lambda t, m, on: updates.update({m: on}))
    assert db.apply_plan_modules("example", "concierge") == {
        "scheduling", "crm", "crm_sequences", "concierge"}
    assert set(updates) == set(plans.PUBLIC_MODULES)
    assert db.apply_plan_modules("example", "email") == {"scheduling", "crm"}
    assert not updates["crm_sequences"] and not updates["concierge"]
    assert "tms" not in db.apply_plan_modules("example", "professional")
    assert db.preview_modules("example") == set()
    assert db.tenants_with_modules(("tms", "practice")) == []
    assert not guards.internal_tools_available("example")
    assert not admin._pending_os()
    with pytest.raises(HTTPException) as result:
        admin.set_module("example", module="stock_control", active="1", ctx=None)
    assert result.value.status_code == 404


def test_launch_does_not_read_legacy_tables(launch, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Attempted to use a table outside the launch schema")
    for name in ("list_branches", "get_partner_by_email", "get_tenant_referral",
                 "list_recent_visits", "tenant_pending_os_request", "count_pending_os_requests"):
        monkeypatch.setattr(db, name, unexpected)
    user = {"email": "user@example.test"}
    request = SimpleNamespace(cookies={}, query_params={})
    assert not auth_routes._partner_landing(request, user, True)
    monkeypatch.setattr(auth_routes.partners, "reconcile_leads_for_signup", unexpected)
    auth_routes._record_signup_attribution(request, None, user, "example", True)
    assert onboarding._referral_state("example") is None
    assert journey._visit_rollup("example")["count"] == 0
    tenant = {"industry": "logistics", "plan": "email", "subscription_status": "active",
              "stripe_subscription_id": "sub_example"}
    assert billing.billable_depots(tenant, "example") == 0
    assert usage.extra_depot_allowance(tenant, "example") == 0
    monkeypatch.setattr(db, "get_tenant", lambda *a, **kw: tenant)
    monkeypatch.setattr(billing_routes, "app_shell", lambda *a, **kw: {})
    monkeypatch.setattr(templates, "TemplateResponse", lambda request, name, data: data)
    ctx = SimpleNamespace(tenant_id="example", client=None)
    page = billing_routes.plans_page(request, ctx)
    assert not page["os_previewable"] and not page["os_request_pending"]
    assert [p["name"] for p in page["plans"]] == ["Starter", "Pro", "Pro + Concierge"]


def test_industry_and_mail_status_use_permitted_columns(launch):
    client = MagicMock()
    db.set_tenant_industry("example", "logistics", client=client)
    client.table.return_value.update.assert_called_once_with({"industry": "logistics"})
    table = client.table.return_value
    table.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = [
        {"token_expires": "tomorrow"}]
    assert oauth.status(SimpleNamespace(tenant_id="example", client=client)) == {
        "connected": True, "token_expires": "tomorrow"}
    table.select.assert_called_once_with("subscription_id,sub_expires,token_expires")


def test_launch_help_and_channels(launch, monkeypatch):
    from app import platform_content, platform_facts, platform_public, sms
    monkeypatch.setattr(platform_facts, "_signup_availability", lambda: "Sign in")
    monkeypatch.setattr(settings, "twilio_account_sid", "configured")
    monkeypatch.setattr(settings, "twilio_auth_token", "configured")
    assert not sms.configured()
    assert sms.preferred_sms_destination("example", "+447700900111") is None
    assert "A hold is not a confirmed booking" in platform_facts.sheet()
    visible = {row["id"] for row in platform_public.public_capabilities()}
    assert {"scheduling", "crm"}.issubset(visible)
    hidden = {"knowledge.review", "extensions", "outreach", "automation.scheduled"}
    assert not hidden.intersection(visible)
    assert not hidden.intersection(r.get("capability") for r in platform_content.articles())


def test_launch_agent_only_sees_released_product(launch, monkeypatch):
    import json
    from app import concierge, help_investigation, platform_content, platform_facts
    from app import platform_capabilities, platform_help, platform_public, product_inventory
    monkeypatch.setattr(platform_facts, "_signup_availability", lambda: "Sign in")
    ctx = platform_capabilities.Context(active=frozenset({"scheduling", "crm", "concierge"}))
    payload = platform_help.lookup("all features", ctx, all_features=True)
    ids = {g["id"] for g in payload["guides"]}
    assert ids == product_inventory.LAUNCH_CAPABILITIES
    assert not {"tms", "fleet"} & concierge.help_destinations().keys()
    for source in (platform_facts.sheet(), platform_content.articles(), platform_public.public_plans(),
                   platform_content.seed_sources(), payload, help_investigation.instructions(),
                   concierge.help_system(facts=platform_facts.sheet(), knowledge=platform_help.prompt("all features"))):
        value = json.dumps(source).lower()
        for retired in ("field os", "industry os", "outreach", "fleet", "sms", "partner programme",
                        "automation.scheduled", "missed-call", "operational modules", "live voice",
                        "knowledge.review", "what-is-an-os-module", "stock control", "founding partners"):
            assert retired not in value, retired
    assert "why-is-google-sign-in-invite-only" in {t["slug"] for t in platform_content.public_topics()}
    assert "calendar access is optional" in platform_help.prompt("Google access").lower()


@pytest.fixture
def google_flow(launch, monkeypatch):
    from app import gmail
    from starlette.requests import Request
    from urllib.parse import urlsplit, parse_qs
    from unittest.mock import AsyncMock
    ctx = SimpleNamespace(tenant_id="test", client=None)
    target = {"provider": "google", "address": "desk@example.test", "id": "inbox"}
    state = {}
    tokens = {"access_token": "new", "refresh_token": "lasting", "expires_in": 3600}
    monkeypatch.setattr(oauth, "_google_connect_allowed", lambda *args: True)
    monkeypatch.setattr(oauth._security, "bind_consent", lambda *args: None)
    monkeypatch.setattr(oauth._security, "consent_is_this_browsers", lambda *args: True)
    monkeypatch.setattr(db, "put_oauth_state", lambda key, tenant, mode: state.update({key: (tenant, mode, None)}))
    monkeypatch.setattr(db, "pop_oauth_state", state.pop)
    monkeypatch.setattr(db, "list_mailboxes", lambda tenant: [target])
    monkeypatch.setattr(db, "active_modules", lambda *args, **kwargs: {"scheduling"})
    monkeypatch.setattr(db, "is_onboarded", lambda tenant: True)
    monkeypatch.setattr(gmail, "exchange_code_for_tokens", AsyncMock(return_value=tokens))
    monkeypatch.setattr(gmail, "get_profile_email", AsyncMock(return_value="desk@example.test"))
    monkeypatch.setattr(db, "grant_google_calendar", MagicMock(return_value=True))
    monkeypatch.setattr(db, "upsert_email_connection", MagicMock(return_value="inbox"))
    monkeypatch.setattr(db, "sync_tenant_mailbox_mirror", MagicMock())
    monkeypatch.setattr(db, "set_calendar_connected", MagicMock())
    monkeypatch.setattr(billing, "sync_mailbox_addon", MagicMock())
    monkeypatch.setattr(gmail, "current_history_id", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "gmail_pubsub_topic", "")
    monkeypatch.setattr(templates, "TemplateResponse", lambda *args, **kwargs: oauth.JSONResponse({}, **kwargs))

    def begin(mode):
        response = oauth.connect(None, provider="google", mode=mode, ctx=ctx)
        query = parse_qs(urlsplit(response.headers["location"]).query)
        assert "include_granted_scopes" not in query
        tokens["scope"] = query["scope"][0]
        request = Request({"type":"http", "headers":[], "query_string":
                           ("code=test&state=" + query["state"][0]).encode()})
        return lambda: asyncio.run(oauth.google_callback(request))
    return begin, tokens, target


def test_gmail_then_explicit_sync(google_flow):
    from app import gmail
    begin, tokens, _ = google_flow
    finish = begin("replace")
    assert tokens["scope"].split() == ["https://www.googleapis.com/auth/gmail.readonly",
                                      "https://www.googleapis.com/auth/gmail.send"]
    assert finish().status_code == 200
    db.upsert_email_connection.assert_called_once()
    db.set_calendar_connected.assert_not_called()
    finish = begin("calendar")
    assert tokens["scope"].split() == gmail.MAIL_SCOPES.split() + ["https://www.googleapis.com/auth/calendar.events"]
    assert finish().status_code == 303
    db.grant_google_calendar.assert_called_once()
    assert db.grant_google_calendar.call_args.args[:3] == ("test", "inbox", "desk@example.test")
    db.upsert_email_connection.assert_called_once()
    billing.sync_mailbox_addon.assert_called_once()


@pytest.mark.parametrize("failure", ["wrong_account", "changed_inbox", "no_refresh", "partial", "broader", "lost_diary", "lost_race"])
def test_google_upgrade_keeps_existing_inbox(google_flow, failure, monkeypatch):
    from app import gmail
    begin, tokens, target = google_flow
    finish = begin("calendar")
    if failure == "wrong_account":
        gmail.get_profile_email.return_value = "other@example.test"
    elif failure == "changed_inbox":
        target["id"] = "other"
    elif failure == "no_refresh":
        tokens.pop("refresh_token")
    elif failure == "partial":
        tokens["scope"] = gmail.MAIL_SCOPES
    elif failure == "broader":
        tokens["scope"] += " https://www.googleapis.com/auth/drive"
    elif failure == "lost_diary":
        monkeypatch.setattr(db, "active_modules", lambda tenant: set())
    else:
        db.grant_google_calendar.return_value = False
    assert finish().status_code == 400
    db.upsert_email_connection.assert_not_called()
    billing.sync_mailbox_addon.assert_not_called()
    if failure != "lost_race":
        db.grant_google_calendar.assert_not_called()
