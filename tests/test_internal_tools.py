"""Unreleased tools must fail closed before tenant data or provider access."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from jinja2 import Template

from app import guards, admin_outreach, tenant_outreach, telephone_live
from app.config import settings
from tests.test_telephone_inbound_routes import api
from tests.test_tenant_outreach import client

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("allowed,tenant,expected", [
    ("", "test", False), ("test", None, False), ("test", "other", False),
    ("test", "test", True), (" test ", "test", True),
])
def test_gate_requires_exact_deployment_tenant(monkeypatch, allowed, tenant, expected):
    monkeypatch.setattr(settings, "internal_test_tenant_id", allowed)
    assert guards.internal_tools_available(tenant) is expected


@pytest.mark.parametrize("path", ["/app/phone", "/api/telephone/readiness", "/api/telephone/calls", "/api/telephone/route"])
def test_other_tenant_phone_reads_do_not_reach_store(api, monkeypatch, path):
    monkeypatch.setattr(settings, "internal_test_tenant_id", "another-tenant")
    assert api[0].get(path).status_code == 404
    assert api[3] == []


def test_other_tenant_phone_write_does_not_reach_store(api, monkeypatch):
    monkeypatch.setattr(settings, "internal_test_tenant_id", "another-tenant")
    response = api[0].post("/api/telephone/policy", headers={"X-CSRF-Token": "offline-csrf"}, json={
        "enabled": False, "daily_budget_minor": 100, "max_call_cost_minor": 50,
        "max_concurrent": 1, "max_duration_seconds": 60,
    })
    assert response.status_code == 404
    assert api[3] == []


def test_other_tenant_outreach_reads_and_writes_are_blocked(client, monkeypatch):
    from app.main import app
    from app.security import require_csrf
    app.dependency_overrides[require_csrf] = lambda: None
    monkeypatch.setattr(settings, "internal_test_tenant_id", "another-tenant")
    monkeypatch.setattr(tenant_outreach, "rows", lambda *a, **k: pytest.fail("Tenant data read"))
    assert client.get("/app/outreach").status_code == 404
    assert client.get("/app/outreach/template.csv").status_code == 404
    assert client.post("/app/outreach/settings", data={"enabled": "on", "daily_cap": 10}).status_code == 404


def test_outreach_background_and_inbox_cannot_bypass_gate(monkeypatch):
    monkeypatch.setattr(settings, "internal_test_tenant_id", "test")
    monkeypatch.setattr(tenant_outreach, "rows", lambda *a, **k: pytest.fail("Tenant data read"))
    assert asyncio.run(tenant_outreach.process_step({"tenant_id": "other"}, {}, {}, {}, {})) is False
    with pytest.raises(HTTPException) as denied:
        asyncio.run(tenant_outreach.send_draft("other", {"id": "draft"}, "Approved text"))
    assert denied.value.status_code == 404
    with pytest.raises(HTTPException):
        tenant_outreach.enroll_list("other", "campaign")


def test_disabled_operator_outreach_makes_no_database_or_provider_call(monkeypatch):
    monkeypatch.setattr(settings, "admin_outreach_interval_seconds", 0)
    monkeypatch.setattr(admin_outreach.db, "db", lambda: pytest.fail("Disabled worker touched database"))
    assert admin_outreach.run() == {"blocked": "Automatic outreach is disabled"}


def test_carrier_cannot_start_calls_for_other_tenant(monkeypatch):
    monkeypatch.setattr(settings, "internal_test_tenant_id", "test")
    store = SimpleNamespace(command=lambda *a: {"tenant_id": "other"})
    service = telephone_live.TelephoneLiveService(store, objectives=object(),
        carrier_factory=lambda *a: pytest.fail("Carrier used"),
        realtime_factory=lambda *a: pytest.fail("Model used"))
    assert service.voice({}, {})[1] == "<Response><Hangup/></Response>"
    with pytest.raises(HTTPException) as denied:
        service.dispatch("other", "owner", "call")
    assert denied.value.status_code == 404


@pytest.mark.parametrize("filename,href", [
    ("base.html", "/app/phone"), ("_crm_nav.html", "/app/outreach"),
])
def test_menu_requires_both_tenant_access_and_existing_role(filename, href):
    text = (ROOT / "src/app/templates/app" / filename).read_text(encoding="utf-8")
    # Keep the whole guarded link: its class may contain a nested active-state if.
    block = next(line for line in text.splitlines() if f'href="{href}"' in line)
    template = Template(block)
    assert href not in template.render(crm_sequences_on=True, people_admin=True, internal_tools=False)
    assert href not in template.render(crm_sequences_on=True, people_admin=False, internal_tools=True)
    assert href in template.render(crm_sequences_on=True, people_admin=True, internal_tools=True)
    if href == "/app/outreach":
        assert href not in template.render(crm_sequences_on=False, people_admin=True, internal_tools=True)
