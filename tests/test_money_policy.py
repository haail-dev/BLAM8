"""Onboarding's live financial boundary is tenant-scoped and checked again before sending."""
import asyncio

import pytest

from app import agent, concierge_actions, db, invoice_chase, mailbox, money_policy, quote_autodraft, sms
from app.jobs import check_quote_chases


def cfg(mode, *docs):
    return {"auto_send": True, "quote_auto_draft": "auto",
            "onboarding_state": {"money_assistance": {"mode": mode, "documents": list(docs)}}}


@pytest.mark.parametrize("mode", ["off", "track"])
def test_no_customer_money_draft_or_send(monkeypatch, mode):
    settings = cfg(mode, "quotes", "invoices", "payments")
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **kw: settings)
    result = asyncio.run(agent.draft_reply(settings, {"subject": "A quote please", "body": "Can we book?"}))
    assert not result.text and result.thread_state == "needs_attention"
    result = asyncio.run(agent.compose_outbound(settings, "Payment reminder", "An invoice is due"))
    assert not result.text
    assert quote_autodraft.mode_for(settings) == "off"
    for send in (mailbox.send_reply("t", "customer", "Re: booking", "The price is £25."),
                 mailbox.send_mail("t", "customer", "Your invoice", "Attached"),
                 sms.send_sms("t", "+447700900000", "Pay the deposit")):
        with pytest.raises((ValueError, mailbox.MailNotSentBeforeRequest), match="owner"):
            asyncio.run(send)
    with pytest.raises(concierge_actions.ActionError, match="owner"):
        asyncio.run(concierge_actions.execute("t", None, "quote_create", {}))
    assert asyncio.run(invoice_chase.stage_chase("t", settings, {}, 7, auto=True)) == ("stood_down", None)


def test_draft_only_and_document_scope(monkeypatch):
    settings = cfg("review", "quotes")
    monkeypatch.setattr(db, "get_tenant_config", lambda *a, **kw: settings)
    with pytest.raises(ValueError, match="approve"):
        money_policy.check_message("t", "Quote", "Ready")
    money_policy.check_message("t", "Quote", "Ready", approved=True)
    with pytest.raises(ValueError, match="owner"):
        money_policy.check_message("t", "Invoice", "Ready", approved=True)
    money_policy.check_message("t", "Meeting", "See you on Tuesday")
    assert quote_autodraft.mode_for(settings) == "propose"
    assert quote_autodraft.mode_for({"quote_auto_draft":"auto"}) == "auto"
    assert money_policy.allows_tracking(cfg("track", "payments"), "payments")
    assert not money_policy.allows_tracking(cfg("off"), "payments")


def test_opt_out_stops_scheduled_touches_before_the_first_write(monkeypatch):
    monkeypatch.setattr(db, "effective_config", lambda *a: cfg("off"))
    monkeypatch.setattr(db, "list_open_sent_quotes", lambda: [{"tenant_id":"t","valid_until":"2000-01-01"}])
    assert asyncio.run(check_quote_chases.run())["expired"] == 0
