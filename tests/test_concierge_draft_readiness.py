"""Turn completion tells the truth about a draft's actual review artifact."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import concierge, concierge_actions as actions, concierge_booking_claims as claims
from app import concierge_routes as routes, security
from app.auth import TenantCtx
from app.main import app


TENANT = "draft-readiness-fixture"
CONTACT = "lee@example.test"


def completion_world(monkeypatch):
    client = object()
    ctx = SimpleNamespace(tenant_id=TENANT, client=client, user_id="owner-fixture")
    receipts = {"messages": [], "proposals": [], "events": [], "stage_calls": 0}

    def guard(tenant, client):
        assert tenant == TENANT and client is ctx.client

    def conversation(tenant, contact, client=None):
        guard(tenant, client)
        return ([{"id": "email-fixture", "subject": "Progress update", "from_address": CONTACT,
                  "mailbox_id": "mailbox-fixture", "body_in": "What is holding things up?"}]
                if contact == CONTACT else [])

    def config(tenant, *args, client=None, **kwargs):
        guard(tenant, client)
        return {"auto_send": False, "draft_hold": True, "timezone": "Europe/London"}

    def insert(tenant, kind, summary, payload, **kwargs):
        guard(tenant, kwargs["client"])
        receipts["proposals"].append({"kind": kind, "summary": summary, "payload": deepcopy(payload), "status": "pending"})
        return "proposal-fixture"

    def save(tenant, role, content, **kwargs):
        guard(tenant, kwargs["client"])
        receipts["messages"].append({"role": role, "content": content})

    def bookings(tenant, contact, client=None):
        guard(tenant, client)
        return []

    real_stage = actions.stage
    def stage(*args, **kwargs):
        receipts["stage_calls"] += 1
        return real_stage(*args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("No live database, model or action execution in completion replay")

    monkeypatch.setattr(routes.db, "db", forbidden)
    monkeypatch.setattr(routes.db, "get_conversation", conversation)
    monkeypatch.setattr(routes.db, "effective_config", config)
    monkeypatch.setattr(routes.db, "get_scheduling_config", config)
    monkeypatch.setattr(routes.db, "create_concierge_proposal", insert)
    monkeypatch.setattr(routes.db, "add_concierge_message", save)
    monkeypatch.setattr(claims, "read_bookings", bookings)
    monkeypatch.setattr(actions, "stage", stage)
    monkeypatch.setattr(actions, "execute", forbidden)
    monkeypatch.setattr(concierge, "answer_business", forbidden)
    monkeypatch.setattr(routes.usage, "record_anthropic", lambda *a, **kw: None)
    monkeypatch.setattr(routes.trace, "emit", lambda *a, **kw: receipts["events"].append({"event": a[1], **kw}))
    return ctx, receipts


def complete(ctx, reply, action=None, question="Draft a reply to Lee with an update.", **kwargs):
    result = concierge.BusinessReply(reply=reply, action=action, links=[], usage={}, model="offline-replay")
    return routes.finish_business_turn(ctx, result, question=question, trail=[], tools_called=[],
                                       t0=0.0, full_qa=True, scheduling_on=False, **kwargs)


def test_missing_review_proposal_preserves_text_but_names_missing_artifact(monkeypatch):
    ctx, saved = completion_world(monkeypatch)
    prose = "Here's the draft reply.\n\nHi Lee, we are waiting for your approval.\n\nShall I queue it for review?"
    done = complete(ctx, prose)
    assert done["proposal"] is None and saved["stage_calls"] == 0 and not saved["proposals"]
    assert done["correction"] and "No reviewable email draft was prepared" in done["correction"]
    assert prose in done["reply"]
    assert saved["messages"][-1]["content"] == done["reply"]


@pytest.mark.parametrize('claim', [
    'The draft is queued for your approval. The work is waiting for source tables.',
    'The reply has been saved for review.',
    "I've prepared a draft for approval.",
])
def test_missing_card_does_not_preserve_a_contradictory_readiness_claim(monkeypatch, claim):
    ctx, saved = completion_world(monkeypatch)
    done = complete(ctx, claim)
    assert done['proposal'] is None and saved['stage_calls'] == 0
    assert done['reply'] == 'No reviewable email draft was prepared. There is no draft card to approve.'
    assert saved['messages'][-1]['content'] == done['reply']


@pytest.mark.parametrize("question", ["What's blocking the order?", "What did we last tell Lee?",
                                      "How do I draft a reply?", "Do not draft a reply to Lee."])
def test_readonly_or_negated_requests_remain_ordinary_answers(monkeypatch, question):
    ctx, saved = completion_world(monkeypatch)
    done = complete(ctx, "The last reply asked for approval.", question=question)
    assert done["reply"] == "The last reply asked for approval."
    assert done["correction"] is None and done["proposal"] is None
    assert not saved["proposals"] and saved["stage_calls"] == 0


@pytest.mark.parametrize("question", ["Could you prepare an email to Lee?", "Please write back to Lee about the order.",
                                      "Compose a response to Lee."])
def test_other_explicit_draft_requests_get_the_same_truthful_boundary(monkeypatch, question):
    ctx, _ = completion_world(monkeypatch)
    done = complete(ctx, "Here is the wording for Lee.", question=question)
    assert done["correction"] and done["proposal"] is None


@pytest.mark.parametrize("mode", ["invalid", "failure"])
def test_failed_staging_has_no_confirmation_artifact(monkeypatch, mode):
    ctx, saved = completion_world(monkeypatch)
    if mode == "failure":
        def fail(*a, **k): raise RuntimeError("disposable persistence unavailable")
        monkeypatch.setattr(routes.db, "create_concierge_proposal", fail)
    action = {"kind": "draft_reply", "contact": CONTACT, "draft_text": "" if mode == "invalid" else "Hi Lee, please send approval."}
    done = complete(ctx, "Your draft is ready to confirm.", action)
    assert done["reply"] == done["correction"]
    assert "Nothing has changed" in done["reply"]
    assert done["proposal"] is None and not saved["proposals"] and saved["stage_calls"] == 1


def test_successful_staging_keeps_recipient_body_and_single_approval(monkeypatch):
    ctx, saved = completion_world(monkeypatch)
    action = {"kind": "draft_reply", "contact": CONTACT, "draft_text": "Hi Lee, please send the approved artwork."}
    done = complete(ctx, "Prepared for your review.", action)
    assert done["reply"] == "Prepared for your review."
    assert "hold_notice" not in done["proposal"]
    assert done["proposal"]["draft_text"] == action["draft_text"]
    assert CONTACT in done["proposal"]["summary"] and done["proposal"]["approval"] == "confirm"
    assert saved["stage_calls"] == 1 and len(saved["proposals"]) == 1
    assert saved["proposals"][0]["payload"]["log_id"] == "email-fixture"
    assert saved["proposals"][0]["status"] == "pending" and done["correction"] is None


@pytest.mark.parametrize("claim", ["Ready for your approval.", "I've sent the reply.", "Here is the proposed wording."])
def test_a_held_proposal_remains_reviewable_and_explains_the_hold(monkeypatch, claim):
    ctx, saved = completion_world(monkeypatch)
    action = {"kind": "draft_reply", "contact": CONTACT,
              "draft_text": "A provider has offered Thursday 3 December at 10am, but access still needs agreement."}
    done = complete(ctx, claim, action)
    assert done["proposal"]["summary"].startswith("Held for review")
    assert "Could not verify the booking date" in done["proposal"]["details"][0]
    assert "Nothing has been queued" in done["proposal"]["details"][1]
    assert saved["proposals"][0]["payload"]["booking_hold"] == done["proposal"]["details"][0]
    assert saved["proposals"][0]["status"] == "pending" and saved["stage_calls"] == 1
    assert done["proposal"]["draft_text"] == action["draft_text"]
    assert done["proposal"]["hold_notice"] == done["reply"]
    assert done["reply"] == done["correction"]
    assert claim not in done["reply"] and "on hold" in done["reply"]
    assert all(detail in done["reply"] for detail in done["proposal"]["details"])
    assert saved["messages"][-1]["content"].startswith(done["reply"])


@pytest.mark.parametrize("grouped", [False, True])
def test_bulk_does_not_count_held_drafts_as_ready(monkeypatch, grouped):
    ctx, saved = completion_world(monkeypatch)
    items = [{"kind": "draft_reply", "contact": CONTACT,
              "draft_text": "A provider has offered Thursday 3 December at 10am."}]
    if grouped:
        items.extend([{"kind": "draft_reply", "contact": CONTACT, "draft_text": "Thanks for the details."},
                      {"kind": "draft_reply", "contact": CONTACT, "draft_text": ""}])
    done = complete(ctx, "Everything is ready.", {"kind": "bulk", "items": items})
    card = done["proposal"]
    assert "ready" not in card["summary"].lower() and "ready" not in done["reply"].lower()
    assert done["reply"] == card["hold_notice"] == done["correction"]
    assert "Could not verify the booking date" in done["reply"]
    assert len(saved["proposals"]) == 1
    if grouped:
        assert card["kind"] == "bulk" and "One draft is on hold" in card["summary"]
        assert "couldn't prepare 1" in card["summary"]
        assert [item["ok"] for item in card["items"]] == [True, True, False]
    else:
        assert card["kind"] == "draft_reply" and card["draft_text"] == items[0]["draft_text"]


def test_held_draft_stream_and_reloaded_history_agree(monkeypatch):
    ctx, saved = completion_world(monkeypatch)
    # Keep this HTTP replay's request counts independent of other TestClient cases.
    monkeypatch.setattr(security, "_BUCKETS", {})
    owner = TenantCtx(tenant_id=TENANT, client=ctx.client, user_id=ctx.user_id)
    monkeypatch.setitem(app.dependency_overrides, routes.require_concierge, lambda: owner)
    monkeypatch.setitem(app.dependency_overrides, routes.require_csrf_header, lambda: None)
    monkeypatch.setattr(routes.db, "get_member", lambda *a, **kw: None)
    monkeypatch.setattr(routes.db, "increment_concierge_daily", lambda *a, **kw: 1)
    monkeypatch.setattr(routes.db, "get_tenant", lambda *a, **kw: {"name": "Example"})
    monkeypatch.setattr(routes.db, "get_tenant_config", lambda *a, **kw: {})
    monkeypatch.setattr(routes.db, "visible_modules", lambda *a, **kw: {"crm"})
    monkeypatch.setattr(routes.db, "list_concierge_messages", lambda *a, **kw: deepcopy(saved["messages"]))
    claim = "Ready for your approval."

    async def answer(*args, **kwargs):
        return concierge.BusinessReply(
            reply=claim, links=[], usage={}, model="offline-replay",
            action={"kind": "draft_reply", "contact": CONTACT,
                    "draft_text": "A provider has offered Thursday 3 December at 10am, but access still needs agreement."})

    monkeypatch.setattr(concierge, "answer_business", answer)
    client = TestClient(app)
    response = client.post("/concierge/business", json={
        "surface": "page", "question": "Please write back to Lee about the visit."})
    assert response.status_code == 200
    done, = [event for event in map(json.loads, response.text.splitlines()) if event["type"] == "done"]
    assert done["proposal"] and saved["proposals"], done
    reason = saved["proposals"][0]["payload"]["booking_hold"]
    assert reason in done["reply"] and claim not in response.text
    history = client.get("/concierge/business/history")
    assert history.status_code == 200
    restored = history.json()
    assert restored["messages"][-1]["content"] == done["reply"] + "\n\n[Proposed: " + done["proposal"]["summary"] + "]"
    assert reason in restored["html"] and claim not in restored["html"]
    assert saved["stage_calls"] == 1 and len(saved["proposals"]) == 1


@pytest.mark.parametrize("kwargs", [{"persist": False}, {"actions": False}, {"origin": "voice"},
                                    {"tasks": {"batch_id": "batch-fixture", "tasks": []}}])
def test_other_completion_paths_are_not_misreported_as_missing_typed_cards(monkeypatch, kwargs):
    ctx, saved = completion_world(monkeypatch)
    done = complete(ctx, "The separate surface has its own outcome.", **kwargs)
    assert done["correction"] is None and not saved["proposals"]
