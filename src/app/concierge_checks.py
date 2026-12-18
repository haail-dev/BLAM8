"""One-off Concierge checks. Only the operator's card supplies the clock.
Reads can race or repeat. The revision-guarded write and its private chat
receipt commit together, so this worker must never perform outbound actions.
"""
from datetime import datetime, timedelta, timezone
import logging
import re
from uuid import UUID
from zoneinfo import ZoneInfo

from app import db, events, people, trial
from app.config import background_jobs_on, settings

log = logging.getLogger(__name__)
UK = ZoneInfo("Europe/London")
TABLE = "concierge_checks"


class InvalidCheck(ValueError):
    """Safe to display to the person setting up a check."""


def enabled():
    return settings.concierge_checks and background_jobs_on()


def now():
    return datetime.now(timezone.utc)


def unsaved_promise(reply):
    """Catch common unsupported free-text commitments outside the card path."""
    return bool(re.search(
        r"\b(?:I(?:['’]ll| will) (?:remind|check (?:back|again|at|tomorrow|later|on)|wake up|monitor|"
        r"keep an eye|follow up)|I(?:['’]ve| have) (?:scheduled (?:a |the |your )?(?:check|reminder)|"
        r"set (?:a |the |your )?reminder))\b", reply or "", re.I))


def due_time(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", value or ""):
        raise InvalidCheck("Choose a UK date and time on the card.")
    try:
        wall = datetime.fromisoformat(value)
        local = wall.replace(tzinfo=UK)
        utc = local.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise InvalidCheck("Choose a valid date and time.") from None
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise InvalidCheck("That time is skipped or repeated when UK clocks change. Choose another time.")
    if utc <= now():
        raise InvalidCheck("Choose a time in the future.")
    return utc


def suggested_time(question):
    """Prefill only an explicit day and clock in the owner's own request."""
    day = re.findall(r"\b(?:today|tomorrow|[0-9]{4}-[0-9]{2}-[0-9]{2})\b", question.lower())
    clock = re.findall(r"\b([0-9]{1,2})(?::([0-9]{2}))?\s*(am|pm)?\b", question.lower())
    clock = [(h, m, s) for h, m, s in clock if m or s]
    if len(day) != 1 or len(clock) != 1:
        return ""
    hour, minute, suffix = clock[0]
    hour = int(hour)
    if suffix:
        if not 1 <= hour <= 12:
            return ""
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    elif len(clock[0][0]) != 2:
        return ""
    date = day[0]
    if date in ("today", "tomorrow"):
        date = str(now().astimezone(UK).date() + timedelta(days=int(date == "tomorrow")))
    value = f"{date}T{hour:02d}:{minute or '00'}"
    try:
        due_time(value)
    except InvalidCheck:
        return ""
    return value


def display(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UK).strftime("%d %b %Y, %H:%M %Z")


def access(tid, uid):
    member = db.get_member(tid, uid)
    if not member or not member.get("active") or not people.is_admin(people.member(member)):
        raise InvalidCheck("Only an active owner or manager can use scheduled checks.")
    tenant = db.get_tenant(tid)
    if not tenant or not trial.is_active(tenant) or not db.module_active(tid, "concierge"):
        raise InvalidCheck("An active Concierge subscription or trial is required.")


def describe(tid, kind, title, booking_id, client=None):
    if kind == "pending_inbox":
        return "Count pending inbox items"
    if kind == "reminder":
        text = " ".join(str(title or "").split())
        if not 1 <= len(text) <= 145:
            raise InvalidCheck("Give the reminder a short description.")
        return "Reminder: " + text
    if kind == "booking_status":
        if not db.module_active(tid, "scheduling", client=client):
            raise InvalidCheck("The diary is unavailable.")
        try:
            ident = str(UUID(str(booking_id)))
        except ValueError:
            raise InvalidCheck("Choose one booking from the diary.") from None
        booking = db.get_booking(ident, tid, client=client)
        if not booking:
            raise InvalidCheck("That booking is unavailable.")
        return f"Check booking {booking.get('booking_ref') or ident} ({booking['booking_date']})"
    raise InvalidCheck("Choose a reminder, booking status or pending inbox count.")


def stage(tid, client, action):
    from app.concierge_actions import ActionError
    if not enabled():
        raise ActionError("Scheduled checks are switched off.")
    kind = action.get("scope")
    if kind == "booking_requirements":
        from app import concierge_responsibilities
        try:
            return concierge_responsibilities.stage(tid, client, action)
        except InvalidCheck as exc:
            raise ActionError(str(exc)) from exc
    booking_id = action.get("booking_id") if kind == "booking_status" else None
    try:
        title = describe(tid, kind, action.get("title"), booking_id, client)
    except InvalidCheck as exc:
        raise ActionError(str(exc)) from exc
    payload = {"kind": kind, "title": title, "booking_id": booking_id}
    return title, payload, ["One check in your Concierge chat. No customer contact."], None


def schedule(tid, uid, proposal, value):
    """The proposal claim fixes the requester, action and owner's explicit time."""
    if (not enabled() or not uid or proposal.get("user_id") != uid
            or proposal.get("tenant_id") != tid or proposal.get("kind") != "schedule_check"):
        raise InvalidCheck("Only the person who requested this check can schedule it while enabled.")
    access(tid, uid)
    payload = proposal["payload"]
    kind = payload["kind"]
    if kind == "booking_requirements":
        from app import concierge_responsibilities as work
        plan = work.confirm_plan(tid, uid, proposal, value)
        saved = work.register(tid, uid, plan, proposal["id"])
        return {"summary": work.message(saved, "Monitoring requirements. See What I’m looking after.")}
    booking_id = payload.get("booking_id") if kind == "booking_status" else None
    title = describe(tid, kind, payload["title"].removeprefix("Reminder: "), booking_id)
    if title != payload["title"]:
        raise InvalidCheck("The booking changed. Please request a fresh check.")
    due = due_time(value)
    row = dict(id=proposal["id"], tenant_id=tid, user_id=uid, title=title,
               booking_id=booking_id, kind=kind, due_at=due.isoformat())
    from postgrest.exceptions import APIError
    try:
        saved = db.db().table(TABLE).insert(row).execute().data
    except APIError as exc:
        if exc.code == "23505":
            raise InvalidCheck("This check already exists. Review your scheduled checks.") from exc
        raise
    if (not saved or any(saved[0].get(key) != row[key] for key in ("id", "user_id", "tenant_id", "kind"))
            or saved[0]["status"] != "scheduled" or datetime.fromisoformat(saved[0]["due_at"]) != due):
        raise RuntimeError("Missing check receipt")
    return {"summary": f"Scheduled for {display(saved[0]['due_at'])}. {title}. Results appear in this chat."}


def records(tid, uid):
    access(tid, uid)

    def query():
        return (db.db().table(TABLE).select("id,title,kind,status,due_at,revision,outcome,finished_at")
                .eq("tenant_id", tid).eq("user_id", uid))
    pending = query().eq("status", "scheduled").order("due_at").limit(101).execute().data
    recent = query().neq("status", "scheduled").order("finished_at", desc=True).limit(5).execute().data
    rows = pending[:100] + recent
    for row in rows:
        row["when"] = display(row["due_at"])
        row["local"] = datetime.fromisoformat(row["due_at"]).astimezone(UK).strftime("%Y-%m-%dT%H:%M")
        if row.get("finished_at"):
            row["finished"] = display(row["finished_at"])
    return {"items": rows, "more": len(pending) > 100}


def update(tid, uid, ident, revision, fields):
    return (db.db().table(TABLE).update(fields).eq("tenant_id", tid).eq("user_id", uid)
            .eq("id", ident).eq("revision", revision).eq("status", "scheduled").execute().data)


def change(tid, uid, ident, revision, operation, value):
    access(tid, uid)
    if operation == "cancel":
        fields = {"status": "cancelled"}
    elif operation == "move":
        fields = {"due_at": due_time(value).isoformat()}
    else:
        raise InvalidCheck("Unknown change.")
    if not update(tid, uid, ident, revision, fields):
        raise InvalidCheck("That check is no longer current. Refresh your list.")


def inspect(row):
    tid, kind = row["tenant_id"], row["kind"]
    if kind == "reminder":
        return row["title"], {"source": "confirmed_reminder"}
    if kind == "pending_inbox":
        count = (db.db().table("email_log").select("id", count="exact")
                 .eq("tenant_id", tid).eq("status", "pending").limit(1).execute().count)
        if count is None:
            raise InvalidCheck("Inbox count unavailable.")
        return f"Pending inbox items: {count}.", {"source": "email_log", "pending": count}
    if kind == "booking_status" and db.module_active(tid, "scheduling"):
        booking = db.get_booking(row["booking_id"], tid)
        if booking and booking.get("status") and booking.get("booking_date"):
            return (f"Booking {booking.get('booking_ref') or row['booking_id']} is recorded as "
                    f"{booking['status']} for {booking['booking_date']}.",
                    {"source": "bookings", "id": row["booking_id"], "status": booking["status"],
                     "date": booking["booking_date"], "updated_at": booking.get("updated_at")})
    raise InvalidCheck("I couldn't verify the booking.")


def finish(row):
    tid, uid = row["tenant_id"], row["user_id"]
    try:
        access(tid, uid)
    except InvalidCheck:
        # Do not expose business information after access has been withdrawn.
        update(tid, uid, row["id"], row["revision"], {"status": "cancelled"})
        return
    try:
        outcome, evidence = inspect(row)
        status = "completed"
    except Exception:
        log.warning("Check read unavailable (check=%s)", row["id"])
        outcome, evidence, status = ("I couldn't verify the scheduled check. Review it in the side panel.",
                                     {"error": "read_unavailable"}, "failed")
    fields = {"outcome": f"Scheduled for {display(row['due_at'])}. {outcome}",
              "evidence": {**evidence, "checked_at": now().isoformat()}, "status": status}
    if update(tid, uid, row["id"], row["revision"], fields):
        events.publish(tid, {"type": "concierge_message", "user_id": uid})


def run():
    if not enabled():
        return
    rows = (db.db().table(TABLE).select("*").eq("status", "scheduled").lte("due_at", now().isoformat())
            .order("due_at").order("id").limit(100).execute().data)
    for row in rows:
        try:
            finish(row)
        except Exception:
            # The next sweep retries only if the receipt did not commit.
            log.exception("Scheduled check interrupted (check=%s)", row["id"])
    return {"examined": len(rows)}


INSTRUCTIONS = (
    "For a single future check, propose schedule_check. The operator sets UK time on the card. "
    "scope=reminder with title (short reminder text), scope=booking_status with booking_id from "
    "list_bookings, or scope=pending_inbox for the number of pending inbox items. "
    "Only a confirmed card schedules a one-off result in this chat. Never promise a future "
    "action, repeat, outbound message or monitoring. Never substitute a reminder for an unsupported "
    "request without asking. Use list_awaiting_approval without a customer filter to inspect "
    "the scheduled_checks records. Saved times and actual outcomes are separate. "
    "Scheduled checks can be moved or cancelled in the side panel."
)
