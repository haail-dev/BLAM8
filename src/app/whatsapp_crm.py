"""Private, per-call CRM intake. The voice model cannot read or write records."""
from datetime import datetime, timezone
import re
from uuid import UUID

from app import db

# Only these labels can leave the call as a CRM description. Avoid turning a
# greeting, an acknowledgement or a bare name into an enquiry.
_TOPICS = {
    "pricing": r"prices?|pricing|costs?|how much|fees?|rates?|charge|discounts?",
    "availability": r"availability|available|free slots?|vacancies|spaces?",
    "opening hours": r"opening (?:hours|times)|what time (?:do you|are you)|when do you (?:open|close)",
    "location": r"where are you|where do you|based|location|areas? (?:you |do you )?cover",
    "quotation": r"quotes?|quotation|estimate",
    "booking": r"book(?:ings?)?|appointments?|reschedule|reservations?",
    "services": r"services?|packages?|what (?:do you|can you) (?:do|offer)|do you (?:do|provide|offer)",
}
_QUESTION = re.compile(
    r"\b(?:how|what|when|where|which|who|do you|are you|is there|is it|can (?:you|i|we)|"
    r"could (?:you|i|we)|would you|does|tell me|interested in|looking for|i(?:'d like| need| want))\b")
_EXCLUDE = re.compile(
    r"\b(?:wrong (?:number|person|business)|misdial(?:led|ed)?|prank|spam|just (?:a test|testing)|"
    r"cold call(?:ing)?|calling to (?:sell|offer)|on behalf of|shared (?:phone|number)|"
    r"(?:don't|do not|never|can't|stop|rather not|no need to) (?:want (?:you )?to )?"
    r"(?:be )?(?:sav|stor|keep|record|log|retain|add|contact|remember|tak|collect|writ|us)\w*|"
    r"(?:don't|do not) want (?:my|that|this|any)|(?:prefer|rather) (?:you )?not|"
    r"(?:forget|remove|erase|delete) (?:my|me|this)|opt out|off the record|"
    r"no (?:record|saving|storage)|(?:don't|do not) (?:make|take) (?:a |any )?notes?)\b")
_NAME = r"[^\W\d_]+(?:[-'][^\W\d_]+)?"
_INTRO = re.compile(r"^(?:(?:hi|hello|yes|sure|okay)[,!. ]+)?my name(?:'s| is) ("
                    + _NAME + r")(?: " + _NAME + r")?(?=[,!.?]|$)", re.I)
_DECLINE = {"no", "nope", "yes", "okay", "sure", "thanks", "please", "anonymous", "stop",
            "hello", "hi", "bye", "goodbye", "nothing", "private", "fine", "not", "rather"}


def _clean(text):
    return " ".join(re.sub(r"\[[^\]]*\]", " ", text).replace("’", "'").split())


def recognise(service, stamp):
    service.access(stamp, crm=True)
    match = db.db().rpc("whatsapp_caller", {
        "p_tenant": service.tid, "p_phone": service.phone}).execute().data
    if match == {"state": "new"}:
        return Caller(None, True)
    if match["state"] in ("known", "returning") and type(match["named"]) is bool:
        return Caller(str(UUID(match["id"])), match["state"] == "returning" and not match["named"])
    return None


class Caller:
    """Keep a bounded input turn until a response, pause or disconnect."""

    def __init__(self, contact_id, ask_name):
        self.contact_id = contact_id
        self.ask_name = ask_name
        self.name = None
        self.topics = set()
        self.excluded = False
        self.turn = self.output_tail = self.suffix = ""
        self.end = -1
        self.awaiting_name = False

    def input(self, start, end, text):
        if self.excluded:
            return
        if start - self.end > 1600:
            self.flush()
        if end < self.end or len(self.turn) + len(text) > 1000:
            self.exclude()
            return
        self.end = end
        self.turn += text
        self.output_tail = ""

    def output(self, text):
        self.flush()
        # A bare first name is accepted only in answer to the specific prompt.
        # No assistant speech is ever parsed as a name, topic or consent.
        if self.ask_name and not self.name and not self.excluded:
            self.output_tail = (self.output_tail + text)[-100:]
            if "what first name" in self.output_tail.lower():
                self.awaiting_name = True

    def exclude(self):
        self.excluded = True
        self.name = None
        self.topics.clear()
        self.turn = self.output_tail = self.suffix = ""

    def flush(self):
        text = _clean(self.turn)
        self.turn = ""
        if not text or self.excluded:
            return
        value = text.casefold().strip(" .!?")
        combined = (self.suffix + " " + value).strip()
        self.suffix = combined[-80:]
        if value in {"stop", "please don't", "don't do that", "i'd rather not"} or _EXCLUDE.search(combined):
            self.exclude()
            return
        intro = _INTRO.match(text)
        if not intro and self.awaiting_name:
            intro = re.fullmatch(r"(?:it's |i'm )?(" + _NAME + r")[.!]?", text, re.I)
        self.awaiting_name = False
        if intro:
            name = intro[1]
            if 2 <= len(name) <= 40 and name.casefold() not in _DECLINE:
                if self.name and self.name.casefold() != name.casefold():
                    self.exclude()
                    return
                self.name = name
            value = text[intro.end():].casefold().strip(" ,.?!")
        if not value or re.fullmatch(r"(?:can|could|do) you (?:hear|understand) me", value):
            return
        topics = {label for label, pattern in _TOPICS.items()
                  if re.search(r"\b(?:" + pattern + r")\b", value)}
        question = _QUESTION.search(value)
        if topics and (question or "?" in text or "please" in value):
            self.topics.update(topics)
        elif (re.search(r"\bdo you (?!know\b|hear\b|understand\b|remember\b|think\b|have my\b)", value)
              and len(value.split()) >= 4):
            self.topics.add("services")
        elif question and len(value.split()) >= 4 and re.search(
                r"\b(?:work|help with|support|features?|plans?|products?|integrate|included|trial)\b", value):
            self.topics.add("product information")

    def public_question(self, question):
        self.flush()
        if self.excluded:
            return "" if _EXCLUDE.search(_clean(question).casefold()) else question
        question = _INTRO.sub("", _clean(question)).lstrip(" ,.!?")
        if self.name:
            question = re.sub(r"^(?:it's |i'm )?" + re.escape(self.name) + r"\b[, .!]*",
                              "", question, flags=re.I)
        return question

    def finish(self, call):
        self.flush()
        if self.excluded:
            return
        if call.actions:
            self.topics.add("booking")
        if not self.topics:
            return
        service = call.service
        service.access(call.stamp, crm=True)
        created = call.actions.get("new")
        result = db.db().rpc("whatsapp_enquiry", {
            "p_tenant": service.tid, "p_phone": service.phone, "p_expected": self.contact_id,
            "p_call": call.key.rsplit(":", 1)[-1],
            "p_at": datetime.fromtimestamp(call.stamp, timezone.utc).isoformat(),
            "p_name": self.name, "p_topics": sorted(self.topics),
            "p_task": created[0] if created else None}).execute().data
        if result not in ("created", "linked", "duplicate", "unresolved"):
            raise ValueError("Unexpected capture result")
