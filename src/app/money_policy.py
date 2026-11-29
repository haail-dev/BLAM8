"""Customer-facing money automation permission, independent of module access and billing."""
import re

from app import db

REASON = "The owner handles this financial request personally."
INSTRUCTION = ("The owner handles all financial matters personally. Do not introduce or discuss quotes, "
               "prices, invoices, deposits, payment methods or amounts in customer messages. "
               "Leave financial requests for the owner. Continue helping with unrelated matters.")
# Covers direct requests, document names, links and amounts in existing drafts. The
# drafting instruction also applies to every reply, including indirect wording.
MONEY_TEXT = re.compile(
    r"\b(?:quotes?|quotations?|estimates?|invoic(?:es?|ing)|bills|billing|the bill|bill (?:for|due|attached)|payments?|paid|paying|pay(?! (?:attention|a visit|you a visit|us a visit))|"
    r"pric(?:e[sd]?|ing)|costs?|fees?|deposits?|refunds?|discounts?|balances? due|how much|"
    r"bank transfer|sort code|rate card|pro.forma)\b|\b(?:INV|QUO)-\d+\b|https?://[^\s]+/(?:q|pay)/|[£$€]\s*\d|\b\d+(?:\.\d+)?\s*(?:GBP|USD|EUR|pounds?|dollars?|euros?)\b",
    re.IGNORECASE)


def preferences(cfg):
    return ((cfg or {}).get("onboarding_state") or {}).get("money_assistance") or {}


def mode(cfg):
    return preferences(cfg).get("mode")


def instruction(cfg):
    if mode(cfg) in ('off', 'track'):
        return INSTRUCTION
    if mode(cfg) == 'review':
        selected = ', '.join(preferences(cfg).get('documents', []))
        return f"The owner permits financial drafts for {selected} only. Leave other financial requests for the owner. Every financial message needs their approval."
    return ''


def allows_draft(cfg, document):
    choice = mode(cfg)
    return choice not in ("off", "track") and (choice != "review" or document in preferences(cfg).get("documents", []))


def allows_tracking(cfg, document):
    return mode(cfg) != "off" and (mode(cfg) not in ("track", "review") or document in preferences(cfg).get("documents", []))


def blocks_content(cfg, *parts):
    if not mode(cfg) or not mentions_money(*parts):
        return False
    if mode(cfg) in ("off", "track"):
        return True
    words = " ".join(str(part or "") for part in parts)
    for document, pattern in (("quotes", r"\b(?:quotes?|quotations?|estimates?)\b"),
                              ("invoices", r"\binvoic(?:es?|ing)\b"),
                              ("payments", r"\b(?:payments?|pay|bank transfer|refunds?|deposits?)\b")):
        if re.search(pattern, words, re.I) and not allows_draft(cfg, document):
            return True
    return False


def mentions_money(*parts):
    return any(MONEY_TEXT.search(str(part or "")) for part in parts)


def check_message(tenant_id, subject, body, attachments=(), *, approved=False, client=None):
    names = [item[0] for item in attachments or () if isinstance(item, (list, tuple)) and item]
    if mentions_money(subject, body, *names):
        cfg = db.get_tenant_config(tenant_id, client=client)
        if blocks_content(cfg, subject, body, *names):
            raise ValueError(REASON)
        if mode(cfg) == "review" and not approved:
            raise ValueError("A person must approve this financial message before sending.")
