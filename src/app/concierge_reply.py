"""Hand verified, turn-local context to the email writer. Never run inbox automation here."""
import asyncio
import json
import logging

from app import agent, concierge_actions, db, knowledge, textfmt, usage
from app.conversation_direction import direction, replayable_history

log = logging.getLogger(__name__)
Error = concierge_actions.ActionError


def _matches(value, quote, source):
    """Keep the whole matching field (including negation) and its record identity."""
    if isinstance(value, list):
        for item in value:
            yield from _matches(item, quote, source)
    elif isinstance(value, dict):
        context = {k: value[k] for k in ("deal_id", "title", "contact", "subject", "date",
                                         "reply_status", "status", "booking_id", "stage", "label",
                                         "activity_id", "occurred_at", "direction", "truncated", "text_truncated")
                   if isinstance(value.get(k), (str, bool))}
        for key, item in value.items():
            yield from _matches(item, quote, {**source, **context, "field": key})
    elif isinstance(value, str):
        # Models sometimes quote the displayed field label with its value.
        # Accept only a complete, mechanically reconstructible field rendering;
        # arbitrary prefixes, paraphrases and shortened values remain invalid.
        labels = {source.get("field", "").replace("_", " "), source.get("label", "")}
        labelled = {f"{label}: {value}" for label in labels if label}
        title = source.get("title")
        if title:
            labelled |= {f"{title}{separator}{text}" for text in list(labelled)
                         for separator in (" — ", " – ")}
        prefix, colon, quoted_value = quote.partition(": ")
        labelled_match = colon and any(
            prefix.casefold() == text.partition(": ")[0].casefold()
            and quoted_value == text.partition(": ")[2] for text in labelled)
        if quote in value or labelled_match:
            yield {**source, "value": value}


class Evidence:
    """Only selected excerpts from successful, permission-filtered reads cross the handoff."""

    def __init__(self):
        self.reads = []
        self.targets = {}
        self.coverage = None

    def record(self, name, result):
        if not isinstance(result, dict) or result.get("error") or result.get("locked"):
            return
        if name == "get_conversation" and result.get("reply_log_id"):
            self.targets[str(result["contact"]).lower()] = result["reply_log_id"]
        if name in {"list_deals", "get_conversation", "get_contact_record", "get_contact_timeline",
                    "list_followups", "list_bookings", "get_availability", "search_knowledge_base",
                    "list_invoices", "list_quotes"}:
            self.reads.append((name, result))

    def track(self, execute):
        async def tracked(name, args):
            result = await execute(name, args)
            self.record(name, result)
            return result
        return tracked

    def select(self, lines):
        quotes = list(dict.fromkeys(q.strip() for q in (lines or "").splitlines() if q.strip()))
        if len(quotes) > 8:
            raise Error("Please narrow the supporting details for this reply.")
        facts = []
        for quote in quotes:
            matches = [m for name, result in self.reads
                       for m in _matches(result, quote, {"source": name})]
            unique = [dict(items) for items in dict.fromkeys(tuple(m.items()) for m in matches)]
            # A work value can be repeated in its stage and a recorded field,
            # or in both summary and exact reads. Preserve every field meaning
            # when the full value and stable work identity agree. Different
            # records or different full values are still ambiguous.
            same_work = bool(unique and unique[0].get("deal_id")) and all(
                (m.get("source"), m.get("deal_id"), m.get("value")) ==
                (unique[0].get("source"), unique[0]["deal_id"], unique[0].get("value"))
                for m in unique)
            if not unique or (len(unique) > 1 and not same_work):
                raise Error("I couldn't match a supporting detail to one source. Please clarify the record.")
            if any(m.get("field") == "agent_reply" and m.get("reply_status") != "sent" for m in unique):
                raise Error("An unsent draft is not evidence of an agreement or completed action.")
            facts.extend(m for m in unique if m not in facts)
        if len(facts) > 8:
            raise Error("Please narrow the supporting details for this reply.")
        if len(json.dumps(facts, ensure_ascii=False)) > 6000:
            raise Error("The supporting details are too long. Please narrow the request.")
        return facts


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
