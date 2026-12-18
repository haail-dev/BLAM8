"""Bounded email operation for confirmed booking requirements.

Keep pending text on the private responsibility. An ordinary Inbox approval
must not bypass the fresh evidence check. Only delivered mail goes in Inbox.
"""
import asyncio
import re
from uuid import uuid4

from app import db, disclosure, mailbox, money_policy, sign_off, tenant_outreach
from app.config import settings
from app.requirement_evidence import digest


class Hold(ValueError):
    """Safe owner-facing reason to withhold contact."""


def sender(tid, booking):
    boxes = tenant_outreach.identities(tid)
    source = booking.get("email_log_id")
    entry = db.get_email_log_entry(source, tid) if source else {}
    if source and (not entry or entry.get("channel", "email") != "email"):
        raise Hold("Check the original conversation.")
    box = entry.get("mailbox_id") or (boxes[0]["id"] if len(boxes) == 1 else None)
    found = next((b for b in boxes if b["id"] == box), None)
    if not found or found.get("sync_failing_since"):
        raise Hold("Choose a healthy, unambiguous sending mailbox.")
    address = tenant_outreach.email(found.get("send_as_address") or found["address"])
    return box, address


def contact_ok(tid, address):
    if not re.fullmatch(r"[a-z0-9._+'-]+@[a-z0-9.-]+\.[a-z]{2,}", address):
        raise Hold("Check the booking email address.")
    if db.is_ignored(tid, address) or (db.get_contact_draft_stats(tid, address) or {}).get("status", "active") != "active":
        raise Hold("Contact is suppressed.")
    contacts = (db.db().table("crm_contacts").select("id,do_not_sequence,email")
                .eq("tenant_id", tid).ilike("email", address).limit(2).execute().data)
    if (len(contacts) > 1 or any(c.get("do_not_sequence") or c["email"].lower() != address for c in contacts)
            or address in db.own_mailbox_addresses(tid)):
        raise Hold("Check the customer contact and permissions.")
    if not settings.launch_schema and tenant_outreach.rows("outreach_suppressions", tid, order="email", email=address):
        raise Hold("Contact is suppressed.")


def conversation(row, booking):
    """A pending reply or intervening message always needs a fresh human decision."""
    tid, rules = row["tenant_id"], row["rules"]
    since = rules.get("baseline") or row["created_at"]
    def query():
        return (db.db().table("email_log").select("id,status,kind,created_at,sent_at")
                .eq("tenant_id", tid).ilike("from_address", rules["recipient"]))
    if query().in_("status", ["pending", "approved"]).limit(1).execute().data:
        raise Hold("A conversation is already waiting for review.")
    recent = (query().or_(f"created_at.gte.{since},sent_at.gte.{since}")
              .order("created_at", desc=True).limit(10).execute().data)
    if any(m["id"] not in rules.get("receipts", []) for m in recent) or len(recent) == 10:
        raise Hold("The conversation changed. Review it before following up.")
    if (db.db().table("portal_messages").select("id").eq("tenant_id", tid)
            .eq("contact", rules["recipient"]).eq("role", "customer")
            .gte("created_at", since).limit(1).execute().data):
        raise Hold("A portal reply arrived. Check the conversation.")
    if booking.get("reminder_queued_at") and booking["reminder_queued_at"] != rules.get("reminder"):
        raise Hold("A booking reminder was already prepared.")


def envelope(row, booking, evidence):
    tid, rules = row["tenant_id"], row["rules"]
    contact_ok(tid, rules["recipient"])
    box, address = sender(tid, booking)
    if (box, address) != (rules["box"], rules["sender"]):
        raise Hold("Sending identity changed.")
    tenant_cfg = db.get_tenant_config(tid)
    if not tenant_cfg or tenant_cfg.get("draft_hold"):
        raise Hold("Drafting is paused or unavailable.")
    cfg = db.effective_config(tid, box)
    if not cfg or cfg.get("draft_hold"):
        raise Hold("Drafting is paused.")
    conversation(row, booking)
    labels = evidence["missing"]
    if not labels or any(re.search(r"[\r\n<>@]|https?://", v, re.I) for v in labels):
        raise Hold("Review the requirement labels.")
    subject = "Information for your booking on " + booking["booking_date"]
    # Use the business sign-off, never free-form model instructions, unverified
    # values, booking edits or invented links in an unattended follow-up.
    body = ("Hello,\n\nCould you please send us the following for your booking?\n\n"
            + "\n".join("• " + label for label in labels) + "\n\nThank you.")
    body = sign_off.apply(body, cfg)[0]
    if money_policy.blocks_content(cfg, subject, body) or money_policy.mentions_money(body):
        raise Hold("Review financial wording separately.")
    if row["mode"] == "auto":
        body = disclosure.wrap(cfg, body)
    key = digest([evidence["fingerprint"], row["sent"], row["mode"], rules, body])
    if row["mode"] == "draft" and row.get("draft") and row["draft"]["fingerprint"] == key:
        body = row["draft"]["body"]
    return dict(subject=subject, body=body, to=rules["recipient"], sender=address, box=box, fingerprint=key)


def personalise(row, draft, evidence):
    """Compose once for human approval only. Keep the exact deterministic fallback."""
    from app import agent, usage
    tid = row["tenant_id"]
    cfg = db.effective_config(tid, draft["box"])
    if not cfg or cfg.get("draft_hold") or not cfg.get("tone"):
        return draft
    result = asyncio.run(agent.compose_outbound(
        cfg, "Ask for only these missing details. Keep each label exactly. No links or promises.",
        "\n".join(evidence["missing"]), tenant_id=tid, log_operation="reminder"))
    usage.record_anthropic(tid, result.model, result.usage, operation="reminder")
    body = result.text or ""
    if (not all(label in body for label in evidence["missing"]) or len(body)>2000
            or re.search(r"https?://|www\.|@", body, re.I) or money_policy.mentions_money(body)):
        return draft
    return dict(draft, body=body)


def deliver(tid, draft, auto):
    """Any error after entering transport is ambiguous until reconciled."""
    asyncio.run(mailbox.send_mail(tid, draft["to"], draft["subject"], draft["body"],
                                  mailbox_id=draft["box"], expected_sender=draft["sender"]))
    from app import concierge_checks
    receipt = dict(id=str(uuid4()), tenant_id=tid, mailbox_id=draft["box"],
                   from_address=draft["to"], subject=draft["subject"],
                   draft_reply=draft["body"], kind="reminder", status="sent",
                   sent_via="auto" if auto else "human", sent_at=concierge_checks.now().isoformat(),
                   source_message_id="requirements-" + draft["token"])
    saved = db.db().table("email_log").insert(receipt).execute().data
    if not saved or saved[0]["id"] != receipt["id"]:
        raise RuntimeError("Missing mail receipt")
    return receipt
