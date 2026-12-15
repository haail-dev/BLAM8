"""CRM access starts on Starter. Automated sequences require a separate grant."""
import asyncio

import pytest
from fastapi.testclient import TestClient

import app.dashboard as dashboard
from app import agent, crm, crm_extract, crm_fields, crm_intel, db, pipeline, plans, usage
from app import crm_sequences as seqmod
from app import knowledge as kb
from app.auth import TenantCtx, require_onboarded
from app.main import app

EMAIL = {"from_address": "ops@acme.co.uk", "subject": "Quote", "body": "Friday?"}


# ── plans: the entitlement bundles ───────────────────────────────────────────

def test_crm_on_every_public_plan_and_sequences_from_pro():
    assert plans.modules_for("email") == {"scheduling", "crm"}
    for tier in ("starter", "concierge", "professional", "scale", "enterprise"):
        assert {"scheduling", "crm", "crm_sequences"} <= plans.modules_for(tier)
    assert {"crm", "crm_sequences"} <= set(plans.MANAGED_MODULES)
    # free/unknown tiers still get nothing — the module gate stays real
    assert plans.modules_for("pilot", None) == set()
    assert plans.modules_for(None, None) == set()


# ── routes: pages + API 404 without the module ──────────────────────────────

@pytest.fixture
def client():
    app.dependency_overrides[require_onboarded] = lambda: TenantCtx(tenant_id="t1", client=None)
    yield TestClient(app)   # no `with`: startup events must not run
    app.dependency_overrides.clear()


def test_crm_pages_become_a_locked_door_and_the_api_still_404s(client, monkeypatch):
    # Disabled accounts still have a locked landing page.
    monkeypatch.setattr(dashboard.db, "active_modules", lambda *a, **k: set())
    monkeypatch.setattr(dashboard.db, "list_email_log", lambda *a, **k: [])
    monkeypatch.setattr(dashboard.db, "get_tenant", lambda *a, **k: {"name": "Koth"})
    monkeypatch.setattr(dashboard.db, "is_enterprise", lambda *a, **k: False)
    monkeypatch.setattr(dashboard.billing, "has_active_subscription", lambda *a, **k: False)
    monkeypatch.setattr(dashboard.db, "crm_list_contacts", lambda *a, **k: [])
    monkeypatch.setattr(dashboard.db, "crm_list_companies", lambda *a, **k: [])
    door = client.get("/app/crm")
    assert door.status_code == 200 and "CRM access is turned off" in door.text
    nothing_usable = TestClient(app, follow_redirects=False)
    for path in ("/app/crm/pipeline", "/app/crm/tasks", "/app/crm/reports", "/app/crm/sequences"):
        r = nothing_usable.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/app/crm", path
    for path in ("/api/crm/contacts", "/api/crm/pipeline"):
        assert client.get(path).status_code == 404, path


@pytest.mark.parametrize("plan, sequences", [("email", False), ("starter", True), ("concierge", True)])
def test_crm_page_and_sequence_navigation(client, monkeypatch, plan, sequences):
    monkeypatch.setattr(dashboard.db, "active_modules", lambda *a, **k: plans.modules_for(plan))
    monkeypatch.setattr(dashboard.db, "list_email_log", lambda *a, **k: [])
    monkeypatch.setattr(dashboard.db, "get_tenant", lambda *a, **k: {"name": "Koth"})
    monkeypatch.setattr(dashboard.db, "is_enterprise", lambda *a, **k: False)
    monkeypatch.setattr(dashboard.billing, "has_active_subscription", lambda *a, **k: False)
    monkeypatch.setattr(dashboard.db, "crm_list_contacts", lambda *a, **k: [])
    page = client.get("/app/crm")
    assert page.status_code == 200
    assert ('href="/app/crm/sequences"' in page.text) is sequences


def test_crm_preview_lights_the_pages_too(client, monkeypatch):
    """Preview is an additive overlay on every module surface — CRM included."""
    monkeypatch.setattr(dashboard.db, "active_modules", lambda *a, **k: set())
    monkeypatch.setattr(dashboard.db, "preview_modules", lambda *a, **k: {"crm"})
    monkeypatch.setattr(dashboard.db, "list_email_log", lambda *a, **k: [])
    monkeypatch.setattr(dashboard.db, "get_tenant", lambda *a, **k: {"name": "Koth"})
    monkeypatch.setattr(dashboard.db, "is_enterprise", lambda *a, **k: False)
    monkeypatch.setattr(dashboard.billing, "has_active_subscription", lambda *a, **k: False)
    monkeypatch.setattr(dashboard.db, "crm_list_contacts", lambda *a, **k: [])
    assert client.get("/app/crm").status_code == 200


# ── pipeline: ingest for everyone, LLM passes only with the module ──────────

class _PipelineEnv:
    """The trial-pipeline Env pattern: patch every collaborator of
    draft_for_email, record which CRM passes ran."""

    def __init__(self, monkeypatch, modules: set):
        self.ingested = 0
        self.extracted = 0
        self.intel = 0

        async def fake_draft(cfg, email, **kw):
            return agent.DraftResult(text="Reply.", usage={"input_tokens": 1}, model="m")

        async def fake_retrieve(*a, **k):
            return []

        async def fake_extract(*a, **k):
            self.extracted += 1
            return {}

        async def fake_intel(*a, **k):
            self.intel += 1
            return {}

        def fake_ingest(tid, row):
            self.ingested += 1
            return {"contact_id": "ct1", "company_id": "co1"}

        monkeypatch.setattr(pipeline.agent, "draft_reply", fake_draft)
        monkeypatch.setattr(pipeline.agent, "escalation_match", lambda *a, **k: None)
        monkeypatch.setattr(kb, "retrieve", fake_retrieve)
        monkeypatch.setattr(kb, "render_for_prompt", lambda *a, **k: None)
        monkeypatch.setattr(db, "is_ignored", lambda *a, **k: False)
        monkeypatch.setattr(db, "mailbox_self_addresses", lambda *a, **k: set())
        monkeypatch.setattr(db, "own_mailbox_addresses", lambda *a, **k: set())
        monkeypatch.setattr(db, "bookings_for_contact", lambda *a, **k: [])
        monkeypatch.setattr(db, "get_scheduling_config", lambda *a, **k: None)
        monkeypatch.setattr(db, "get_tenant", lambda *a, **k: {"industry": "logistics"})
        monkeypatch.setattr(db, "effective_config", lambda *a, **k: {})
        monkeypatch.setattr(db, "get_conversation", lambda *a, **k: [])
        monkeypatch.setattr(db, "active_modules", lambda *a, **k: set(modules))
        monkeypatch.setattr(db, "insert_email_log", lambda *a, **k: ("log-1", True))
        monkeypatch.setattr(db, "crm_contact_by_email", lambda *a, **k: None)
        monkeypatch.setattr(db, "crm_list_field_definitions",
                            lambda *a, **k: [{"id": "f1", "entity": "contact"}])
        monkeypatch.setattr(usage, "record_anthropic", lambda *a, **k: None)
        monkeypatch.setattr(crm, "ingest_email_log_row", fake_ingest)
        monkeypatch.setattr(crm_extract, "extract", fake_extract)
        monkeypatch.setattr(crm_fields, "apply_extraction",
                            lambda *a, **k: {"autofilled": 0, "suggested": 0})
        monkeypatch.setattr(crm_intel, "process_email", fake_intel)


def test_pipeline_without_crm_ingests_but_never_pays_llm(monkeypatch):
    env = _PipelineEnv(monkeypatch, modules=set())
    log_id = asyncio.run(pipeline.draft_for_email("t1", EMAIL, source_message_id="m1"))
    assert log_id == "log-1"
    assert env.ingested == 1          # zero-LLM prefill runs for every tenant
    assert env.extracted == 0         # no CRM enrichment while disabled
    assert env.intel == 0


def test_starter_pipeline_runs_the_crm_passes(monkeypatch):
    env = _PipelineEnv(monkeypatch, modules=plans.modules_for("email"))
    asyncio.run(pipeline.draft_for_email("t1", EMAIL, source_message_id="m1"))
    assert env.ingested == 1
    assert env.extracted == 1
    assert env.intel == 1


# ── sequence engine: a downgraded tenant's enrollments stop, loudly ──────────

def test_sequence_engine_exits_enrollment_when_module_off(monkeypatch):
    exited = []
    monkeypatch.setattr(seqmod.db, "active_modules", lambda *a, **k: set())
    monkeypatch.setattr(seqmod.db, "crm_exit_enrollment",
                        lambda eid, tid, reason: exited.append((eid, reason)))
    out = asyncio.run(seqmod._process_one(
        {"id": "e1", "tenant_id": "t1", "sequence_id": "sq1", "contact_id": "ct1"}))
    assert out == "exited"
    assert exited == [("e1", "module_off")]
