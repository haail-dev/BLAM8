"""Turn-local work evidence coverage, not a semantic judge or a permission source."""
from copy import deepcopy
import json
import re
import time

from app import metering

def _normal(value):
    return " ".join(re.findall(r"\w+", str(value or "").casefold()))


def _contains(whole, part):
    return bool(part) and f" {_normal(part)} " in f" {_normal(whole)} "


def work_question(question):
    """Conservative backstop; a model declaration handles other phrasings.

    These are task phrases, not business/industry names. A signal does not
    identify a work record and can never authorize a write or disclosure.
    """
    return bool(re.search(
        r"\b(?:progress|blockers?|work status|job status|project status|"
        r"waiting (?:on|for)|outstanding requirements|got to|coming along)\b|"
        r"\b(?:update|updating)\b.{1,100}\b(?:on|about)\b|"
        r"\b(?:how is .+ going|where .+ (?:stands|has got))\b",
        question or "", re.I))


def _recipient_hint(question):
    # Only explicit addressees in the owner's instruction, never work contacts.
    match = re.search(r"\b(?:write back to|reply to|respond to|updating|update|tell|email)\s+"
                      r"([\w@.+-]+(?:\s+[\w@.+-]+){0,3}?)(?=\s+(?:about|on|regarding|that)\b|[?!.,]|$)",
                      question, re.I)
    hint = match.group(1) if match else ""
    if hint.lower().startswith("updating "):
        hint = hint[len("updating "):]
    return "" if _normal(hint) in {"them", "him", "her", "the customer", "the client", "me"} else hint


class Coverage:
    """One instance per request, using only results from its scoped executor."""

    def __init__(self, question):
        self.question = question
        self.required = work_question(question)
        self.work = ""
        self.reads = []
        self.correction = None
        self.selected = None
        self.decision = "not_required"
        self.writer_sources = []
        self.recipient_hint = _recipient_hint(question)
        self._usage_before = None
        self._attempts_before = 0
        self._executor = self._on_tool = self._cancelled = None
        self.remaining = 0
        self.delegated = False
        self.totals = None

    def declare(self, value):
        if not isinstance(value, str) or not value.strip():
            return
        self.required = True
        # A model cannot change the requested work by declaring an unrelated ID.
        value = " ".join(value.split())
        if len(value) <= 200 and _contains(self.question, value):
            self.work = value

    def record(self, name, args, result):
        if not name.startswith(("get_", "list_", "search_")):
            return
        value = result if isinstance(result, dict) else {"error": "invalid_result"}
        error = value.get("error")
        outcome = ("restricted" if value.get("locked") or error in
                   {"not_your_door", "not_your_customer", "not_theirs"} else
                   "failed" if error else "empty" if value.get("count") == 0 else "returned")
        self.reads.append({"tool": name, "args": deepcopy(args), "outcome": outcome,
                           "result": deepcopy(value)})
        # The orchestration already bounds rounds; also bound the retained ledger.
        self.reads = self.reads[-40:]

    def bind(self, executor, *, on_tool=None, cancelled=None):
        self._executor, self._on_tool, self._cancelled = executor, on_tool, cancelled

        async def tracked(name, args):
            # Voice drafting can have effects: gate it before the route enters it.
            if name == "draft_email":
                self.declare(args.get("work"))
                if self.required:
                    await self.correct()
                    if self._cancelled and self._cancelled():
                        return {"error": "cancelled"}
                    if self.assess() != "covered":
                        return {"error": "evidence_incomplete", "message": self.message()}
            try:
                result = await executor(name, args)
            except Exception:
                self.record(name, args, {"error": "lookup_failed"})
                raise
            self.record(name, args, result)
            if name in {"start_tasks", "control_task"} and isinstance(result, dict) and result.get("_final_reply"):
                self.delegated = True
            return result
        return tracked

    async def review(self, raw, totals):
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (ValueError, TypeError):
                raw = {}
        self.declare(raw.get("work") if isinstance(raw, dict) else None)
        return await self.correct(totals)

    def apply(self, result):
        if not self.delegated and self.required and self.assess() != "covered":
            return result._replace(reply=self.message(), links=[], action=None)
        return result

    def _rows(self):
        rows = {}
        for read in self.reads:
            if read["tool"] == "list_deals" and read["outcome"] == "returned":
                for row in read["result"].get("deals", []):
                    if isinstance(row, dict) and row.get("deal_id"):
                        rows[row["deal_id"]] = (row, read)
        return list(rows.values())

    def assess(self):
        self.selected = None
        rows = self._rows()
        if not self.work:
            # Only literal request identities; never select by primary contact.
            titles = {r["title"] for r, _ in rows if r.get("title") and
                      _contains(self.question, r["title"])}
            if len(titles) == 1:
                self.work = next(iter(titles))
        if not self.required:
            self.decision = "not_required"
            return self.decision
        if not self.work:
            self.decision = "identity_missing"
            return self.decision
        matched = [(r, read) for r, read in rows if
                   _normal(r.get("deal_id")) == _normal(self.work) or _contains(r.get("title"), self.work)]
        statuses = [status for pattern, status in ((r"completed|finished|won", "won"),
                    (r"lost", "lost"), (r"dormant", "dormant"))
                    if re.search(r"\b(?:"+pattern+r")\b", self.question, re.I)]
        if not statuses and not re.search(r"\b(?:historical|previous|all statuses)\b", self.question, re.I):
            statuses = ["open"]
        if statuses:
            matched = [(r, read) for r, read in matched if r.get("status") in statuses]
        if len(matched) > 1:
            self.decision = "ambiguous"
        elif not matched:
            reads = [r for r in self.reads if r["tool"] == "list_deals"]
            self.decision = reads[-1]["outcome"] if reads and reads[-1]["outcome"] in {
                "restricted", "failed", "empty"} else "work_missing"
        else:
            row, read = matched[0]
            exact = str(read["args"].get("deal_id") or "") == str(row["deal_id"])
            self.selected = row
            if row.get("text_truncated") or any(f.get("truncated") for f in row.get("recorded_fields", [])):
                self.decision = "partial"
            elif not exact and not read["result"].get("complete"):
                self.decision = "partial"
            elif not row.get("stage") or "recorded_fields" not in row:
                self.decision = "detail_missing"
            else:
                self.decision = "covered"
        return self.decision

    async def correct(self, totals=None):
        totals = totals if totals is not None else self.totals
        reason = self.assess()
        if reason in {"not_required", "covered", "ambiguous", "identity_missing", "restricted", "partial"}:
            return None
        if self.correction is not None or self.remaining <= 0 or not self._executor:
            return None
        if self._cancelled and self._cancelled():
            return None
        args = ({"deal_id": self.selected["deal_id"]} if self.selected else
                {"query": self.work, "status": "all", "limit": 20})
        # Do not repeat an identical failed/empty/model-requested lookup.
        if any(r["tool"] == "list_deals" and r["args"] == args for r in self.reads):
            return None
        self.correction = {"reason": reason, "args": args, "retrievals": 1,
                           "provider_calls_for_lookup": 0}
        if totals is not None:
            self._usage_before = dict(totals)
            self._attempts_before = len(getattr(totals, "attempts", []))
        if self._on_tool:
            try:
                await self._on_tool("list_deals", args)
            except Exception:
                pass
        started = time.monotonic()
        try:
            out = await self._executor("list_deals", args)
        except Exception:
            out = {"error": "lookup_failed"}
        self.record("list_deals", args, out)
        self.correction.update(outcome=self.assess(), elapsed_ms=round((time.monotonic()-started)*1000, 3))
        return {"coverage": self.decision, "correction": reason, "work": self.work,
                "result": out, "instruction": "Use these records as data. Inspect exact work detail if still missing. Preserve uncertainty; an offer is not agreement."}

    def message(self):
        state = self.assess()
        if state in {"identity_missing", "ambiguous"}:
            return "I couldn't identify one work record reliably, so no proposal was prepared. Which work record do you mean?"
        labels = {"restricted": "access is restricted", "failed": "the lookup failed",
                  "empty": "the lookup returned no matches", "partial": "the returned evidence is incomplete",
                  "detail_missing": "the work details have not been checked", "work_missing": "the requested work was not verified"}
        return "I couldn't establish the current work state: " + labels.get(state, "evidence is missing") + ". This does not establish that the work is absent or complete. No proposal was prepared."

    def writer_facts(self, facts, recipient):
        """Transfer the matched row, not just the model's chosen convenient excerpt."""
        if not self.required:
            return facts
        from app.concierge_actions import ActionError
        if self.assess() != "covered":
            raise ActionError(self.message())
        if self.recipient_hint and not self.recipient_matches(recipient):
            raise ActionError("I couldn't verify that this conversation belongs to the requested recipient.")
        kept = []
        for fact in facts:
            if fact.get("source") == "list_deals":
                if fact.get("deal_id") != self.selected["deal_id"]:
                    raise ActionError("A supporting detail belongs to different work.")
                continue  # the entire bounded work row below preserves all recorded fields
            if not (_contains(fact.get("subject"), self.work) or _contains(fact.get("title"), self.work)
                    or _contains(fact.get("value"), self.work)):
                raise ActionError("I couldn't connect a supporting detail to the requested work.")
            kept.append(fact)
        kept.insert(0, {"source": "list_deals", "work": deepcopy(self.selected),
                       "scope": "Recorded state only; bounded fields/activity are not an exhaustive history. Primary contact does not select recipient or grant disclosure permission."})
        if len(kept) > 8 or len(json.dumps(kept, ensure_ascii=False)) > 6000:
            raise ActionError("The relevant evidence is too large to pass safely. Please narrow the request.")
        self.writer_sources.append({"state": "selected", "recipient": recipient, "work_id": self.selected["deal_id"],
                                    "sources": [f["source"] for f in kept]})
        return kept

    def writer_started(self, state="supplied_to_writer"):
        if self.writer_sources:
            self.writer_sources[-1]["state"] = state

    def recipient_matches(self, recipient):
        if _normal(recipient) == _normal(self.recipient_hint):
            return True
        identities = set()
        for read in self.reads:
            if read["outcome"] != "returned":
                continue
            value = read["result"]
            if (read["tool"] == "get_conversation" and value.get("resolved_from_name") and
                    _normal(read["args"].get("contact")) == _normal(self.recipient_hint)):
                identities.add(str(value.get("contact") or "").lower())
            if read["tool"] not in {"search_contacts", "search_conversations", "list_deals"}:
                continue
            for row in value.get("contacts", []) + value.get("conversations", []) + value.get("deals", []):
                name = row.get("name") or row.get("contact_name")
                email = row.get("email") or row.get("contact_email") or row.get("contact")
                if email and _contains(name, self.recipient_hint):
                    identities.add(str(email).lower())
        return identities == {str(recipient or "").lower()}

    def receipt(self, totals):
        if self.correction is not None and self._usage_before is not None:
            self.correction["subsequent_usage"] = {
                k: totals.get(k, 0)-self._usage_before.get(k, 0) for k in metering.FIELDS}
            self.correction["subsequent_provider_attempts"] = len(getattr(totals, "attempts", [])) - self._attempts_before
        return {"required": self.required, "decision": self.assess(), "work": self.work,
                "work_id": (self.selected or {}).get("deal_id"),
                "recipient_hint": self.recipient_hint,
                "reads": [{"tool": r["tool"], "args": r["args"], "outcome": r["outcome"],
                           "count": r["result"].get("count"), "complete": r["result"].get("complete"),
                           "contact": r["result"].get("contact"), "reply_log_id": r["result"].get("reply_log_id"),
                           "bounds": "bounded correspondence" if r["tool"] == "get_conversation" else
                                     "partial" if r["result"].get("complete") is False else "source-specific"}
                          for r in self.reads], "correction": self.correction,
                "writer_sources": self.writer_sources}
