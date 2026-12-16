"""Optional business-side adapter for the single verified test line.

Only the separate review factory installs it. The ordinary WhatsApp pilot
has neither a business client nor permission to create review work.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import hashlib
import json
import logging
import re
from threading import Lock
import time
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from app import concierge_actions, concierge_checks, db, people, proposal_outcomes, slotgrid
from app.whatsapp import InboundText, Route, resolve, send_call_text

log = logging.getLogger("uvicorn.error")
UK = ZoneInfo("Europe/London")
DAY = 86400
REFUSED = "I couldn't verify that request. Please contact the team directly."
REVIEW = "I've passed your request to the business for review. Nothing is confirmed yet."
# Only explicit, single requests. Never use a model-provided ID, recipient,
# summary or state. A question about a product's booking features is not a request.
_REQUEST = re.compile(
    r"(?:(?:please|can you|could you|can i|i'd like to|i want to) )?(?:please )?"
    r"(confirm|cancel|move|reschedule|book) (?:my|the|a|an) (?:booking|appointment|visit)"
    r"(?: (?:to |for )?(today|tomorrow|[0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"(?: at| in the)? (morning|afternoon|[0-9]{1,2}(?::[0-9]{2})? ?(?:am|pm)?))?"
    r"(?: please)?"
)
_CORRECTION = re.compile(
    r"^(?:(?:this|that) needs (?:changing|correcting)|actually\b|correction\b|i meant\b|sorry\b|(?:oh )?no\b|(?:this|that)(?:'s| is) (?:wrong|incorrect)|"
    r"(?:please |can you |could you )?(?:change|move|cancel|correct|reschedule)\b)", re.I)
_KINDS = {"move": "move_booking", "reschedule": "move_booking",
          "confirm": "confirm_booking", "cancel": "cancel_booking"}


def _key(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _when(day, block=None, window=None):
    label = date.fromisoformat(day).strftime("%a %d %b %Y")
    if type(block) is int and 0 <= block < 96:
        return f"{label} at {slotgrid.hhmm(block)}"
    if block is not None or window not in {"am", "pm", "day"}:
        raise ValueError("Unrecognised diary time")
    return label + {"am": " morning", "pm": " afternoon", "day": ""}[window]


def _slot(day, clock):
    if clock in ("morning", "afternoon"):
        today = datetime.now(UK).date()
        value = {"today": today, "tomorrow": today + timedelta(days=1)}.get(day)
        value = value or date.fromisoformat(day)
        if value <= today:
            raise ValueError("Require a future window")
        window = "am" if clock == "morning" else "pm"
        return value.isoformat(), window, _when(value.isoformat(), window=window)
    stamp = concierge_checks.suggested_time(f"{day} at {clock}")
    if not stamp:
        raise ValueError("Require one future UK time")
    wall = datetime.fromisoformat(stamp)
    if wall.minute % 15:
        raise ValueError("Require a grid time")
    return stamp[:10], stamp[11:], _when(stamp[:10], slotgrid.block_at(wall.time()))


@dataclass(frozen=True)
class Grant:
    route: Route
    sender: str = field(repr=False)
    operator: str
    opted_in_at: int
    crm_opted_in_at: int = 0


class Receipts:
    """One explicitly opted-in caller on a fixed grant. Redis must be shared."""

    def __init__(self, grant, lookup, store):
        self.grant, self.lookup, self.store = grant, lookup, store
        self.tid = str(grant.route.tenant_id)
        self.phone = "+" + grant.sender
        self.scope = "wa:receipt:" + _key(self.tid, str(grant.route.connection_id),
                                           grant.route.phone_number_id, grant.sender)
        self.links = self.scope + ":" + _key(grant.operator, grant.opted_in_at)

    def access(self, stamp, *, crm=False):
        consent = self.grant.crm_opted_in_at if crm else self.grant.opted_in_at
        route = self.grant.route
        conn = resolve(self.lookup, route.waba_id, route.phone_number_id)
        now = time.time()
        if (not conn or conn.route != route or not 0 < consent <= stamp
                or stamp < route.active_from or not 0 <= now - stamp < DAY - 30
                or self.store.get(self.scope + ":stop")):
            raise PermissionError()
        uid = self.grant.operator
        concierge_checks.access(self.tid, uid)
        if not db.module_active(self.tid, "crm") or (not crm and not db.module_active(self.tid, "scheduling")):
            raise PermissionError()
        member = people.member(db.get_member(self.tid, uid))
        if not member["active"] or member["user_id"] != uid or not people.is_admin(member):
            raise PermissionError()
        if crm and not people.can_do(member, "crm", "edit"):
            raise PermissionError()
        return member

    def begin(self, route, sender, cid, stamp):
        if (route, sender) != (self.grant.route, self.grant.sender):
            raise PermissionError()
        return Call(self, self.scope + ":call:" + _key(cid), stamp)

    def accept_reply(self, msg):
        """Handle a quoted reply or an unambiguous correction before public chat."""
        if not isinstance(msg, InboundText) or (msg.route, msg.sender) != (
                self.grant.route, self.grant.sender):
            return False
        body = msg.body.strip()
        if body.casefold() == "stop":
            self.store.set(self.scope + ":stop", "1")
            return False  # also honour the pilot's existing chat STOP
        if body.casefold() == "reset" or not self.grant.opted_in_at:
            return False
        correction = _CORRECTION.match(body.replace("’", "'"))
        link = self.links + (":reply:" + _key(msg.reply_to) if msg.reply_to else ":single")
        raw = self.store.get(link)
        if not raw:
            return bool(msg.reply_to or correction)
        if raw in ("multiple", b"multiple"):
            data = {"ref": "for manual matching", "sent": msg.timestamp, "items": "multiple calls"}
        else:
            data = json.loads(raw)
        # An unrelated question is not a correction. Explicitly quoted
        # replies stay private even if their wording is unfamiliar.
        if not msg.reply_to and not correction:
            return False
        if msg.timestamp < data["sent"] or not 0 <= time.time() - data["sent"] < DAY:
            return True
        try:
            self.access(msg.timestamp)
        except PermissionError:
            return True
        if body.casefold().strip(" .!") in {"ok", "thanks", "thank you", "yes", "correct"}:
            return True
        # Deterministic primary key keeps webhook retries from duplicating work.
        ident = str(uuid5(NAMESPACE_URL, self.scope + ":correction:" + msg.message_id))
        row = dict(id=ident, tenant_id=self.tid, source="whatsapp",
                   title="Review WhatsApp call reply " + data["ref"],
                   description=f"From {self.phone} about {data['items']}\nCustomer reply: {body[:4096]}")
        db.db().table("crm_tasks").upsert(row, on_conflict="id", ignore_duplicates=True).execute()
        return True


@dataclass(frozen=True)
class Line:
    text: str
    completed: bool = False


class Call:
    """Only backend-issued, call-local references can generate a recap."""

    def __init__(self, service, key, stamp):
        self.service, self.key, self.stamp = service, key, stamp
        self.ref = key[-10:].upper()
        self.actions = {}
        self.lock = Lock()
        self.closed = False
        self.caller = None

    async def recognise(self):
        if not self.service.grant.crm_opted_in_at:
            return
        import asyncio
        from app import whatsapp_crm

        try:
            # A slow read must neither block media indefinitely nor install a
            # late result after the caller has already started talking.
            async with asyncio.timeout(1.5):
                self.caller = await asyncio.to_thread(whatsapp_crm.recognise, self.service, self.stamp)
        except Exception:
            log.warning("WhatsApp caller lookup unavailable")

    def request(self, text):
        value = " ".join(text.lower().replace("’", "'").strip(" .?!").split())
        match = _REQUEST.fullmatch(value)
        if not match:
            if re.search(r"\b(my|me|i|please|appointment|reschedule|cancel|move|confirm)\b", value) and re.search(
                    r"\b(book|bookings?|appointments?|visit|reschedule|cancel|move|confirm)\b", value):
                return "Ask for one clear booking request and an exact date and time for a move or new booking."
            return None
        if not self.service.grant.opted_in_at:
            return REFUSED
        verb, day, clock = match.groups()
        with self.lock:
            if self.closed or (verb in ("move", "reschedule", "book")) != bool(day):
                return REFUSED
            try:
                return self._stage(verb, _slot(day, clock) if day else None)
            except Exception:
                log.warning("WhatsApp booking request could not be verified")
                return REFUSED

    def _stage(self, verb, target):
        s = self.service
        member = s.access(self.stamp)
        tid, uid = s.tid, s.grant.operator
        if verb == "book":
            if not s.store.set(self.key + ":new", "1", nx=True, ex=DAY):
                return REFUSED
            task = db.crm_create_task(tid, title="Review WhatsApp booking request " + self.ref,
                description=f"Caller {s.phone} requested {target[2]} UK time. No slot is held.",
                source="whatsapp")
            if not task.get("id") or task.get("tenant_id") != tid:
                return REFUSED
            self.actions["new"] = (task["id"], target[2], task["description"])
            return REVIEW
        rows = [b for b in db.bookings_for_contact(tid, s.phone)
                if b["status"] in ("proposed", "confirmed") and b["contact"] == s.phone
                and b["booking_date"] >= datetime.now(UK).date().isoformat()]
        if len(rows) != 1 or rows[0]["id"] in self.actions:
            return REFUSED
        booking = rows[0]
        old = _when(booking["booking_date"], booking.get("start_block"), booking.get("window"))
        action = {"kind": _KINDS[verb], "booking_id": booking["id"]}
        if target:
            if target[1] in {"am", "pm"} and concierge_actions._is_services_diary(
                    db.get_scheduling_config(tid)):
                return "Ask for an exact time for the move. No request was recorded."
            action.update(new_date=target[0], new_window=target[1])
        if verb == "cancel":
            action.update(scope="one", notify="no")
        if not s.store.set(self.key + ":proposal", "1", nx=True, ex=DAY):
            return REFUSED
        card = concierge_actions.stage(tid, db.db(), action, full_qa=False, scheduling_on=True,
                                       user_id=uid, member=member, park=True)
        self.actions[booking["id"]] = (card["proposal_id"], action, old, target)
        return REVIEW

    def _line(self, key, record):
        s = self.service
        if key == "new":
            rows = (db.db().table("crm_tasks").select("id,description").eq("tenant_id", s.tid)
                    .eq("id", record[0]).eq("source", "whatsapp").eq("status", "open").execute().data)
            if len(rows) == 1 and rows[0].get("description") == record[2]:
                return Line("Requested a booking for " + record[1])
            return None
        pid, action, old, target = record
        row = db.get_concierge_proposal(pid, s.tid)
        if (not row or row.get("id") != pid or row.get("tenant_id") != s.tid
                or row.get("user_id") != s.grant.operator):
            return None
        if row.get("status") == "resurfaced":
            # The waiting card may have been rebuilt and approved during the call.
            children = (db.db().table("concierge_proposals").select("*").eq("tenant_id", s.tid)
                        .eq("user_id", s.grant.operator).eq("reprepared_from", pid).limit(2).execute().data)
            if len(children) != 1:
                return None
            row = children[0]
        payload = row.get("payload") or {}
        if (row.get("tenant_id") != s.tid or row.get("user_id") != s.grant.operator
                or row.get("kind") != action["kind"] or payload.get("_action") != action
                or payload.get("booking_id") != key):
            return None
        booking = db.get_booking(key, s.tid)
        if (not booking or booking.get("contact") != s.phone or booking.get("tenant_id") != s.tid
                or booking.get("id") != key):
            return None
        current = _when(booking["booking_date"], booking.get("start_block"), booking.get("window"))
        kind = action["kind"]
        if target:
            planned = _when(payload["new_date"], payload.get("new_start_block"), payload.get("new_window"))
            if planned != target[2]:
                return None
        state = proposal_outcomes.state(row)
        if row["status"] in {"pending", "superseded"}:
            if current != old or booking["status"] not in {"proposed", "confirmed"}:
                return None
            waiting = db.list_waiting_proposals(s.tid, s.grant.operator,
                max_age_s=concierge_actions.parked_lifetime_s(s.tid))
            if not any(item["proposal_id"] == row["id"] for item in waiting):
                return None
            if kind == "confirm_booking":
                return Line("Requested confirmation for " + old) if booking["status"] == "proposed" else None
            if kind == "cancel_booking":
                return Line("Requested cancellation of " + old)
            return Line(f"Requested a move from {old} to {target[2]}")
        if state != "completed":
            return None
        if kind == "cancel_booking" and current == old and booking["status"] == "cancelled":
            return Line("Cancelled the booking for " + old, completed=True)
        if booking["status"] == "confirmed":
            if kind == "confirm_booking" and current == old:
                return Line("Confirmed the booking for " + current, completed=True)
            if target and current == target[2]:
                return Line(f"Moved the booking from {old} to {current}", completed=True)
        return None

    def finish(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            if self.caller:
                try:
                    self.caller.finish(self)
                except Exception:
                    log.warning("WhatsApp enquiry could not be recorded")
                finally:
                    self.caller = None
            if not self.actions:
                return
            try:
                self._send()
            except Exception:
                # A timeout can mean Graph accepted the message. Never resend blindly.
                log.warning("WhatsApp call recap not verified")

    def _send(self):
        s = self.service
        s.access(self.stamp)
        entries = {k: self._line(k, rec) for k, rec in self.actions.items()}
        lines = [line for line in entries.values() if line]
        if not lines:
            return
        sections = ["Thanks for calling. Here's your summary (UK time)."]
        for heading, completed in (("Completed", True), ("Awaiting business approval", False)):
            items = ["• " + line.text for line in lines if line.completed == completed]
            if items:
                sections.append("\n".join([heading, *items]))
        if len(lines) < len(entries):
            sections.append("Please check the remaining request with the team.")
        sections.append("If anything is wrong, reply to this message with the correction for the team. "
                        "If everything looks right, no reply is needed.")
        body = "\n\n".join(sections)
        s.access(self.stamp)
        if not s.store.set(self.key, "attempted", nx=True, ex=DAY):
            return
        response = send_call_text(s.lookup, s.grant.route, s.grant.sender, body)
        if response is None or not response.is_success:
            log.warning("WhatsApp call recap not accepted")
            return
        mid = response.json()["messages"][0]["id"]
        if not isinstance(mid, str) or not re.fullmatch(r"wamid\.[!-~]{1,500}", mid):
            return
        data = json.dumps({"ref": self.ref, "sent": int(time.time()),
                           "items": ", ".join(k if k != "new" else rec[0]
                                              for k, rec in self.actions.items() if entries[k])})
        s.store.set(s.links + ":reply:" + _key(mid), data, ex=DAY)
        if not s.store.set(s.links + ":single", data, nx=True, ex=DAY):
            s.store.set(s.links + ":single", "multiple", ex=DAY)
        log.info("WhatsApp call recap accepted by provider")


def review_app():
    """Explicit entry point for a dedicated, non-production integration worker."""
    import os

    from app.whatsapp_pilot import create_app

    receipts = os.environ.get("WHATSAPP_CALL_RECEIPTS") == "true"
    crm = os.environ.get("WHATSAPP_CALLER_CRM") == "true"
    if not (receipts or crm):
        raise RuntimeError("WhatsApp review services are disabled")

    def consent(key, enabled):
        if not enabled:
            return 0
        stamp = int(os.environ[key])
        if not 0 < stamp <= time.time():
            raise RuntimeError("Missing caller consent")
        return stamp

    def factory(cfg, lookup):
        operator = str(UUID(os.environ["WHATSAPP_REVIEW_OPERATOR"]))
        if not cfg.calls_since or not cfg.live_api_key:
            raise RuntimeError("Missing call setup")
        grant = Grant(cfg.connection().route, cfg.tester, operator,
                      consent("WHATSAPP_RECEIPTS_OPTED_IN_AT", receipts),
                      consent("WHATSAPP_CALLER_CRM_OPTED_IN_AT", crm))
        from redis import Redis
        store = Redis.from_url(os.environ["WHATSAPP_CLAIMS_URL"], socket_timeout=3,
                               socket_connect_timeout=3)
        return Receipts(grant, lookup, store)

    return create_app(receipt_factory=factory)
