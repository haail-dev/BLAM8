"""Operator-only product knowledge uses the release, with no publishing or network."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app import (concierge_data, dashboard, db, knowledge, pipeline, plans, platform_facts,
                 platform_help, portal_data, product_guides, product_knowledge)
from app.config import settings
from tests.agnostic_harness import EMAIL, World, fixtures

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
OLD = "33333333-3333-4333-8333-333333333333"


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(settings, "launch_schema", True)
    monkeypatch.setattr(settings, "product_knowledge_tenant_id", OWNER)
    monkeypatch.setattr(settings, "product_knowledge_retired_ids", OLD)
    monkeypatch.setattr(knowledge, "is_configured", lambda: False)
    monkeypatch.setattr(platform_facts, "_signup_availability", lambda: "Current invite availability")
    return OWNER


def read(tid, query="How much is Starter? Can we sync Google Calendar?", **kwargs):
    return asyncio.run(knowledge.retrieve(tid, query, **kwargs))


@pytest.mark.parametrize("key", ["", "  ", "wrong", OTHER, db.PLATFORM_TENANT_ID])
def test_deny_other_tenants_and_invalid_bindings(owner, monkeypatch, key):
    monkeypatch.setattr(settings, "product_knowledge_tenant_id", key)
    assert not read(owner)
    assert not read(db.PLATFORM_TENANT_ID)
    assert not read("BLAM8")
    assert not read("")
    assert not read(owner, " ")


def test_release_changes_reach_chat_and_mail_without_reseeding(owner, monkeypatch):
    before = read(owner, whole_if_small=True)
    assert before.outcome == "ok"
    assert not read(OTHER)
    original = knowledge.render_for_prompt(before)
    assert plans.pricing_blurb() in original
    assert "Current invite availability" in original
    assert "raise a support ticket with the team right here" not in original
    for text in ("Field OS", "missed-call", "SMS", "Fleet", "knowledge.review"):
        assert text not in original
    catalogue = deepcopy(plans.CATALOG)
    next(p for p in catalogue if p["key"] == "email")["price"] = "£47"
    monkeypatch.setattr(plans, "CATALOG", catalogue)
    monkeypatch.setitem(product_guides._LAUNCH_COPY, "calendar", "Calendar sync test revision")
    after = knowledge.render_for_prompt(read(owner, whole_if_small=True))
    assert "£47" in after and "£47" in platform_facts.sheet()
    assert "Calendar sync test revision" in after
    assert "Calendar sync test revision" in platform_help.prompt("Google Calendar")
    assert not ([r for r in before if r.get("product_id") and r.get("id")])


def wire_private(monkeypatch):
    calls = []
    def match(tid, vector, k, mailbox_id=None):
        calls.append((tid, mailbox_id, k))
        return [{"id": OLD, "source": "Plans", "content": "Retired pricing", "similarity": .99},
                {"id": "private", "source": "Plans", "content": "Private policy", "similarity": .91}][:k]
    monkeypatch.setattr(knowledge, "is_configured", lambda: True)
    monkeypatch.setattr(knowledge.embeddings, "embed_query", AsyncMock(return_value=([0.5], 1)))
    monkeypatch.setattr(knowledge.usage, "record_voyage", lambda *a, **kw: None)
    monkeypatch.setattr(db, "match_knowledge_chunks", match)
    return calls


def test_private_mailbox_is_separate_and_retirement_uses_ids(owner, monkeypatch):
    calls = wire_private(monkeypatch)
    rows = read(owner, mailbox_id="box", whole_if_small=True)
    assert calls == [(owner, "box", knowledge.WHOLE_KB_MAX_CHUNKS + 1)]
    assert "Private policy" in knowledge.render_for_prompt(rows)
    assert "Retired pricing" not in str(rows)
    assert "Private policy" not in platform_help.prompt("Plans")
    assert "Retired pricing" in str(read(OTHER, mailbox_id="other"))
    assert not any(r.get("product_id") for r in read(OTHER))
    corrections = asyncio.run(knowledge.search_chunks(owner, "plans", k=1, mailbox_id="box"))
    assert [r["chunk_id"] for r in corrections] == ["private"]
    assert calls[-1] == (owner, "box", 2)


def test_price_remains_available_during_embedding_failure(owner, monkeypatch):
    wire_private(monkeypatch)
    monkeypatch.setattr(knowledge.embeddings, "embed_query", AsyncMock(side_effect=RuntimeError("offline")))
    monkeypatch.setattr(knowledge.asyncio, "sleep", AsyncMock())
    rows = read(owner, "Starter price")
    assert rows.outcome == "failed"
    assert rows[0]["content"] == plans.pricing_blurb()


def test_product_provenance_is_scoped_and_versioned(owner, monkeypatch):
    stored = pipeline._draft_sources(read(owner, "Starter pricing", whole_if_small=True))
    price = next(s for s in stored if s.get("product_id") == "facts.pricing")
    assert price["chunk_id"] is None and price["similarity"] is None and "content" not in price
    assert not product_knowledge.resolve_sources(OTHER, stored)
    monkeypatch.setattr(dashboard, "_require_their_mail", lambda *a: None)
    monkeypatch.setattr(db, "get_email_log_entry", lambda *a, **k: {"draft_sources": [price]})
    ctx = SimpleNamespace(tenant_id=owner, client=None)
    assert dashboard.draft_sources("log", ctx)["sources"][0]["content"] == plans.pricing_blurb()
    monkeypatch.setattr(settings, "trial_days", settings.trial_days + 1)
    assert dashboard.draft_sources("log", ctx)["sources"][0]["missing"] is True


def test_portal_and_owner_get_complete_pricing(owner, monkeypatch):
    monkeypatch.setattr(portal_data, "_trace", lambda *a, **kw: None)
    args = {"query": "Starter pricing"}
    portal = asyncio.run(portal_data._search_knowledge_base(SimpleNamespace(tenant_id=owner), args))
    company = asyncio.run(concierge_data._search_knowledge_base(owner, None, args))
    for result in (portal, company):
        assert result["entries"][0]["content"] == plans.pricing_blurb()


@pytest.mark.parametrize("path", ["draft", "redraft"])
def test_email_writer_gets_release_and_records_evidence(owner, monkeypatch, path):
    real_retrieve = knowledge.retrieve
    world = World(monkeypatch, fixtures()["email_only"])
    monkeypatch.setattr(knowledge, "retrieve", real_retrieve)
    monkeypatch.setattr(knowledge, "is_configured", lambda: False)
    message = {**EMAIL, "subject": "Starter pricing", "body": "What does the plan cost?"}
    entry = {"id": "log-a", **message, "kind": "inbound", "body_in": message["body"],
             "status": "pending", "mailbox_id": "mailbox-a"}
    monkeypatch.setattr(db, "get_email_log_entry", lambda *a, **k: entry)
    if path == "draft":
        asyncio.run(pipeline.draft_for_email(owner, message, mailbox_id="mailbox-a"))
    else:
        asyncio.run(pipeline.redraft_email_log(owner, "log-a"))
    assert "Starter (" in str(world.io.calls)
    saved = next(w for w in world.writes if w["name"] in {"insert_email_log", "update_email_log_draft"})
    assert any(s.get("product_id") == "facts.pricing" for s in saved["kwargs"]["draft_sources"])


def test_launch_question_about_retired_features_does_not_load_old_articles(owner):
    rows = read(owner, "Can I use Field OS, SMS or outreach?", whole_if_small=True)
    text = knowledge.render_for_prompt(rows)
    assert "cannot confirm" in text
    assert not any(term in text for term in ("Field OS", "SMS", "outreach", "Operating System"))
    assert not read(owner, "Thanks")


def test_old_seed_command_checks_configuration_only(owner, capsys):
    import json
    from scripts.knowledge import seed_tenant_kb

    seed_tenant_kb.main([owner])
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "read-only" and result["profile"] == "launch"
    assert result["articles"] > 0 and result["excluded_ids"] == 1
    for invalid in (OTHER, "owner@example.test"):
        with pytest.raises(SystemExit):
            seed_tenant_kb.main([invalid])


def test_owner_product_help_reads_current_public_price(owner, monkeypatch):
    monkeypatch.setattr(platform_help, "runtime_context", lambda *args: platform_help.product.Context())
    monkeypatch.setattr(plans, "pricing_blurb", lambda: "New release price")
    result = concierge_data._get_product_help(owner, None, {"query": "price"})
    assert result["public_pricing"] == "New release price"
