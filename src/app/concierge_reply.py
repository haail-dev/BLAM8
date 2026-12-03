"""Hand verified, turn-local context to the email writer. Never run inbox automation here."""
import asyncio
import json
import logging
from copy import deepcopy
from secrets import token_hex

from app import agent, concierge_actions, db, knowledge, textfmt, usage
from app.conversation_direction import direction, replayable_history

log = logging.getLogger(__name__)
Error = concierge_actions.ActionError


class InvalidReference(Error):
    """The model can correct a selection before any writer or action runs."""


_READS = {"list_deals", "get_conversation", "get_contact_record", "get_contact_timeline",
          "list_followups", "list_bookings", "get_availability", "search_knowledge_base",
          "list_invoices", "list_quotes"}
_CONTEXT = ("deal_id", "title", "contact", "subject", "date", "reply_status", "status",
            "booking_id", "stage", "label", "activity_id", "occurred_at", "direction",
            "truncated", "text_truncated")
_METADATA = {"id", "deal_id", "reply_log_id", "booking_id", "activity_id", "contact_id",
             "source_id", "key", "label", "contact", "reply_status", "direction", "draft_refs"}


def _sources(name, result):
    # One reference carries all recorded work fields together. A search summary
    # cannot stand in for the exact detail checked by Coverage.writer_facts.
    if name == "list_deals":
        for i, row in enumerate(result.get("deals") or []):
            if (isinstance(row, dict) and row.get("deal_id") and "recorded_fields" in row
                    and not row.get("text_truncated") and not row.get("locked") and not row.get("error")
                    and not any(f.get("truncated") for f in row["recorded_fields"])):
                yield f"deals[{i}]", {"source": name, "deal_id": row["deal_id"], "work": row}
        return
    yield from _fields(result, {"source": name})


def _fields(value, context, path=""):
    """Map paths in the returned snapshot to complete fields with their parent identity."""
    if isinstance(value, list):
        for i, item in enumerate(value):
            yield from _fields(item, context, f"{path}[{i}]")
    elif isinstance(value, dict):
        if value.get("error") or value.get("locked") or value.get("truncated") or value.get("text_truncated"):
            return
        context = {**context, **{k: value[k] for k in _CONTEXT if isinstance(value.get(k), (str, bool))}}
        for key, item in value.items():
            if key in _METADATA or (key == "agent_reply" and context.get("reply_status") != "sent"):
                continue
            if context["source"] == "get_conversation" and key not in {"messages", "customer_wrote", "agent_reply"}:
                continue
            child = f"{path}.{key}" if path else key
            if isinstance(item, (list, dict)):
                yield from _fields(item, context, child)
            elif isinstance(item, str) and item.strip() and not item.rstrip().endswith(("…", "...")):
                yield child, {**context, "field": key, "value": item}


class Evidence:
    """Issue opaque, turn-local handles only after a permitted read succeeds."""

    def __init__(self):
        self._prefix = token_hex(5)
        self._facts = {}
        self.targets = {}
        self.coverage = None

    def record(self, name, result):
        if name not in _READS or not isinstance(result, dict) or result.get("error") or result.get("locked"):
            return result
        if name == "get_conversation" and result.get("reply_log_id"):
            self.targets[str(result["contact"]).lower()] = result["reply_log_id"]
        # Keep metadata out of the original result, the coverage ledger and the writer.
        shown = {k: v for k, v in result.items() if k != "draft_refs"}
        refs = {}
        for path, fact in _sources(name, result):
            if len(refs) >= 24 or len(self._facts) >= 128:
                shown["draft_refs_limited"] = True
                break
            if len(path) > 160 or len(json.dumps(fact, ensure_ascii=False)) > 6000:
                shown["draft_refs_limited"] = True
                continue
            ref = f"@{self._prefix}.{len(self._facts) + 1}"
            self._facts[ref] = deepcopy(fact)
            refs[path] = ref
        if refs:
            shown["draft_refs"] = refs
        return shown

    def select(self, lines):
        if lines is not None and not isinstance(lines, str):
            raise InvalidReference("Use only the current draft_refs IDs, one per line.")
        refs = list(dict.fromkeys((lines or "").split()))
        if len(refs) > 8:
            raise InvalidReference("Please narrow the supporting details for this reply.")
        if any(ref not in self._facts for ref in refs):
            raise InvalidReference("I couldn't verify a supporting reference for this reply.")
        facts = [deepcopy(self._facts[ref]) for ref in refs]
        if len(json.dumps(facts, ensure_ascii=False)) > 6000:
            raise InvalidReference("The supporting details are too long. Please narrow the request.")
        return facts

    def work_title(self, lines):
        # Only a hint. Coverage still requires an owner-grounded identity and
        # checks completeness, ambiguity and the exact row before composition.
        try:
            facts = self.select(lines)
        except InvalidReference:
            return None
        work = [f["work"] for f in facts if f.get("source") == "list_deals"]
        return work[0].get("title") if len(work) == 1 else None

    def needs_repair(self, action):
        if not self._facts or not action or action.get("kind") != "draft_reply":
            return False
        try:
            self.select(action.get("content"))
        except InvalidReference:
            return True
        return False


class ReplyHandoff(Evidence):
    def __init__(self, client, member, *, check=None):
        super().__init__()
        self.client = client
        self.member = member
        self.check = check

    def _context(self, tenant_id, item):
        if self.check:
            self.check()
        if not concierge_actions.may_do(self.member, "draft_reply"):
            raise Error("You don't have permission to prepare replies.")
        contact = item.get("contact", "").strip().lower()
        target = self.targets.get(contact)
        if not target:
            raise Error("I need to check the recipient’s conversation before preparing a reply.")
        entry = db.get_email_log_entry(target, tenant_id, client=self.client)
        if not entry or (entry.get("from_address") or "").lower() != contact:
            raise Error("I couldn't verify the conversation for this reply.")
        concierge_actions._require_their_mailbox(tenant_id, self.client, self.member, entry)
        if direction(entry) not in {"inbound", "outbound"} or (entry.get("channel") or "email") != "email":
            raise Error("I couldn't verify the email to reply to in this conversation.")
        facts = self.select(item.get("content"))
        if self.coverage is not None:
            facts = self.coverage.writer_facts(facts, contact)
        mailbox = entry.get("mailbox_id")
        rows = db.get_conversation(tenant_id, contact, client=self.client, thread_id=entry.get("thread_id"))
        rows = [r for r in rows if r.get("mailbox_id") == mailbox
                and (r.get("from_address") or "").lower() == contact]
        if not rows or rows[-1]["id"] != target:
            raise Error("The conversation changed. Please check the latest message.")
        history = rows[:-1]
        cfg = db.effective_config(tenant_id, mailbox, client=self.client)
        email = dict(from_address=contact, subject=entry.get("subject") or "", body=entry.get("body_in") or "")
        if direction(entry) == "outbound" or entry.get("status") == "sent":
            history.append(entry)
            email["body"] = "[Business follow-up requested. There is no newer customer message.]"
        replayable_history(history)
        return target, contact, mailbox, facts, cfg, email, history

    async def compose(self, tenant_id, question, item):
        target, contact, mailbox, facts, cfg, email, history = await asyncio.to_thread(
            self._context, tenant_id, item)
        sources = await knowledge.retrieve(tenant_id, question + "\n" + email["subject"] + "\n" + email["body"],
                                           mailbox_id=mailbox, whole_if_small=True)
        if self.check:
            await asyncio.to_thread(self.check)
        if self.coverage is not None:
            self.coverage.record("search_knowledge_base", {"via": "writer", "mailbox_id": mailbox},
                                 {"count": len(sources), "sources": sources})
            self.coverage.writer_started()
        result = await agent.draft_reply(
            cfg, email, history=history, knowledge=knowledge.render_for_prompt(sources),
            owner_instruction=question, reply_evidence=facts, tenant_id=tenant_id,
            log_operation="concierge_email", log_module="concierge")
        usage.record_anthropic(tenant_id, result.model, result.usage,
                               operation="concierge_email", module="concierge")
        if result.blocked or result.deferred or not result.text.strip():
            reason = result.blocked or result.missing or result.category_reason
            raise Error("The email writer couldn't prepare this reply." + (f" {reason}" if reason else ""))
        text = textfmt.to_plain_text(result.text).strip()
        if not text or len(text) > 8000:
            raise Error("The reply was empty or too long to review.")
        # The writer applied the actual mailbox signature. Bind the card to the same row.
        return dict(kind="draft_reply", contact=contact, draft_text=text, reply_log_id=target)


async def finish(result, *, tenant_id, question, handoff):
    """Resolve reply intents before the existing booking repair, review and confirmation gates."""
    from app.concierge_booking_claims import repair_action, repair_reply
    action = result.action
    if not action:
        return result
    bulk = action.get("kind") == "bulk"
    items = action.get("items", []) if bulk else [action]
    if any(i.get("kind") == "draft_reply" for i in items):
        if handoff is None or not tenant_id:
            return result._replace(action=None, reply="I couldn't prepare a reply here. No reply was queued.")
        try:
            # Reject a bad reference anywhere in a batch before paying for its first writer.
            if bulk:
                for item in items:
                    if item.get("kind") == "draft_reply":
                        handoff.select(item.get("content"))
            prepared = [await handoff.compose(tenant_id, question, i)
                        if i.get("kind") == "draft_reply" else i for i in items]
        except Error as exc:
            return result._replace(action=None, reply=f"{exc} No proposal was prepared.")
        except Exception:
            log.exception("Concierge email composition failed")
            return result._replace(action=None, reply="I couldn't prepare the email. No proposal was prepared.")
        action = dict(action, items=prepared) if bulk else prepared[0]
        result = result._replace(action=action, reply="Please review the proposed changes." if bulk else
                                 f"Please review the reply to {action['contact']}. Confirm to place it in the inbox for approval.")
    if await repair_action(action, tenant_id):
        return result._replace(reply=repair_reply(action))
    return result
