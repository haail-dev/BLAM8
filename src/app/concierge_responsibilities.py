"""Explicitly delegated booking requirements. Only a committed claim may send."""
from datetime import datetime, timedelta, timezone
import logging
from uuid import uuid4

from app import concierge_checks as checks, db, events
from app.config import settings
from app import requirement_mail as mail

log = logging.getLogger(__name__)
TABLE = "concierge_responsibilities"
POLICY = "concierge_requirement_policy"
Error = checks.InvalidCheck


def enabled():
    return settings.concierge_responsibilities and checks.enabled()


def access(tid, uid):
    if not enabled() or not uid:
        raise Error("Booking responsibilities are unavailable.")
    checks.access(tid, uid)
    if not db.module_active(tid, "scheduling"):
        raise Error("Diary access is required.")


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def owned(tid, uid, ident):
    rows = (db.db().table(TABLE).select("*").eq("tenant_id", tid).eq("user_id", uid)
            .eq("id", ident).limit(1).execute().data)
    if not rows:
        raise Error("Refresh your responsibilities.")
    return rows[0]


def save(row, **changes):
    """Optimistic transition. SQL records history and private alerts in this transaction."""
    query = db.db().table(TABLE).update(changes)
    for key in ("tenant_id", "user_id", "id", "revision", "status"):
        query = query.eq(key, row[key])
    saved = query.execute().data
    if not saved:
        raise Error("This responsibility changed. Refresh and review it again.")
    if changes.get("notice"):
        events.publish(row["tenant_id"], {"type": "concierge_message", "user_id": row["user_id"]})
    return saved[0]


def stop(row, status, outcome, *, notify=True, **fields):
    # A reply or an unmatched upload stops outreach. Keep observing for
    # verified completion, cancellation or the agreed escalation deadline.
    next_at = None
    if status == "review" and row.get("rules", {}).get("anchor"):
        now = checks.now()
        start = instant(row["rules"]["anchor"] if row["rules"].get("fixed") else
                        (fields.get("evidence") or row["evidence"]).get("start",row["rules"]["anchor"]))
        _, alert = deadlines(row["rules"], start)
        if alert > now:
            next_at = min(now + timedelta(minutes=5), alert).isoformat()
    return save(row, status=status, outcome=outcome, next_at=next_at, draft=None,
                notice=message(row, outcome) if notify else None, **fields)


def message(row, text):
    return f"Booking {row['rules'].get('ref') or row['booking_id'][:8]} · {text}"


def control(row, action):
    access(row["tenant_id"], row["user_id"])
    if row["status"] in ("sending", "uncertain", "completed", "expired", "cancelled"):
        raise Error("This item cannot be changed.")
    if action == "approve" and not in_hours(row, checks.now()):
        raise Error("Approve during the configured contact hours.")
    if action == "approve":
        return send(row, auto=False)
    if action == "cancel":
        return stop(row, "cancelled", "Cancelled by you", notify=False)
    if action == "pause" and row["status"] in ("watching", "draft"):
        return stop(row, "paused", "Paused by you", notify=False)
    if action == "resume" and row["status"] == "paused" and not permission(row):
        raise Error("Use Change deadlines or permission to review the new settings.")
    if action == "resume" and row["status"] == "paused":
        return save(row, status="watching", next_at=checks.now().isoformat(), outcome="Resumed")
    raise Error("Refresh this item before changing it.")


def deadlines(rules, start):
    if rules.get("fixed"):
        if instant(rules["anchor"]) != start:
            raise Error("The booking moved. Review your fixed deadlines.")
        return instant(rules["fixed"]), instant(rules["escalate"])
    return start - timedelta(hours=rules["before"]), start - timedelta(hours=rules["alert"])


def decide(row, booking, evidence, now):
    """Evaluate even before the first deadline. Expired windows never catch up by sending."""
    rules = row["rules"]
    if not booking or booking["status"] != "confirmed":
        return "cancelled", "Booking unavailable or no longer confirmed"
    if rules.get("recipient") != (booking.get("contact") or "").strip().lower():
        return "review", "Booking contact changed. Check the recipient."
    if rules.get("scope") != evidence["scope"]:
        return "review", "The requirements changed. Review the new checklist."
    start = instant(evidence["start"])
    if now >= start:
        return "expired", "Booking started. No further follow-ups."
    if evidence["result"] == "complete":
        return "completed", "All required details received"
    if evidence["result"] == "empty":
        return "cancelled", "No applicable requirements"
    try:
        due, alert = deadlines(rules, start)
    except Error as exc:
        return "review", str(exc)
    gaps = ", ".join(evidence["review"] + evidence["missing"])
    if now >= alert:
        return "escalated", "Still outstanding. Please review " + gaps
    if evidence["review"]:
        return "review", "Check the evidence for " + ", ".join(evidence["review"])
    if row.get("last_sent"):
        due = max(due, instant(row["last_sent"]) + timedelta(hours=rules["gap"]))
    if now >= due and row["sent"] < rules["maximum"] and not rules.get("notified"):
        return "due", gaps
    return "watching", "Waiting for " + gaps


def wake(row, evidence, now):
    due, alert = deadlines(row["rules"], instant(evidence["start"]))
    return min(t for t in (due, alert, now + timedelta(minutes=5)) if t > now).isoformat()


def tick(row, now):
    from app import requirement_evidence
    tid, uid = row["tenant_id"], row["user_id"]
    if row["status"] == "sending":
        try:
            access(tid, uid)
        except Error:
            return save(row, status="uncertain", next_at=None, outcome="Delivery needs reconciliation.")
        return uncertain(row)
    try:
        access(tid, uid)
    except Error:
        return stop(row, "cancelled", "Access withdrawn", notify=False)
    if not permission(row):
        return stop(row, "paused", "Automation settings changed. Review before resuming.")
    booking = db.get_booking(row["booking_id"], tid)
    evidence = (requirement_evidence.read(booking) if booking and booking["status"] == "confirmed"
                else {"result": "inactive"})
    status, reason = decide(row, booking, evidence, now)
    if row["status"] == "review" and status not in ("completed","expired","cancelled","escalated"):
        anchor = instant(evidence["start"])
        try:
            _, alert = deadlines(row["rules"], anchor)
        except Error:
            alert = instant(row["rules"]["escalate"])
        if now >= min(anchor, alert):
            return stop(row, "escalated", "Review still required. Check the booking.", evidence=evidence)
        return save(row, evidence=evidence, next_at=min(alert, now + timedelta(minutes=5)).isoformat())
    if status == "due":
        return due_action(row, booking, evidence, reason, now)
    if status == "watching":
        return save(row, status=status, draft=None, outcome=reason, evidence=evidence,
                    next_at=wake(row, evidence, now))
    notify = status != "completed" or row["rules"]["completion"]
    return stop(row, status, reason, notify=notify, evidence=evidence)


def due_action(row, booking, evidence, reason, now):
    if row["mode"] == "auto" and not settings.concierge_requirement_delivery:
        return stop(row, "paused", "Automatic delivery disabled. Review before resuming.")
    if row["mode"] == "auto" and not in_hours(row, now):
        return save(row, status="watching", draft=None, outcome="Waiting for contact hours",
                    evidence=evidence, next_at=wake(row, evidence, now))
    if row["mode"] != "notify":
        try:
            draft = mail.envelope(row, booking, evidence)
        except mail.Hold as exc:
            return stop(row, "review", str(exc), evidence=evidence)
        current = row.get("draft")
        if current and draft != without_token(current):
            return stop(row, "review", "Draft withdrawn. The booking or message changed.", evidence=evidence)
        if not current:
            if row["mode"] == "draft":
                draft = mail.personalise(row, draft, evidence)
            text = "Follow-up prepared · " + reason
            row = save(row, status="draft", draft=dict(draft, token=str(uuid4())), evidence=evidence,
                       outcome=text, notice=message(row, text) if row["mode"] == "draft" else None,
                       next_at=wake(row, evidence, now))
        else:
            row = save(row, next_at=wake(row, evidence, now))
        if row["mode"] == "auto" and settings.concierge_requirement_delivery:
            return send(row, auto=True)
        return row
    text = "Outstanding requirements · " + reason
    return save(row, status="watching", outcome=text, evidence=evidence, draft=None,
                rules={**row["rules"], "notified": True}, notice=message(row, text),
                next_at=wake(row, evidence, now))


def run():
    if not enabled():
        return
    now = checks.now()
    rows = (db.db().table(TABLE).select("*").lte("next_at", now.isoformat())
            .order("next_at").order("id").limit(100).execute().data)
    for row in rows:
        try:
            tick(row, checks.now())
        except Error:
            # Someone else updated it between the read and the guarded write.
            continue
        except Exception:
            log.exception("Responsibility check interrupted (id=%s)", row["id"])
            try:
                stop(row, "review", "Evidence unavailable. Please check the booking.")
            except Exception:
                log.warning("Responsibility will be checked again (id=%s)", row["id"])
    return {"examined": len(rows)}


def without_token(draft):
    return {k: v for k, v in draft.items() if k != "token"}


def uncertain(row):
    text = "Delivery uncertain. Check Sent before resolving. No automatic retry."
    return save(row, status="uncertain", outcome=text, next_at=None, notice=message(row, text))


def verify(row, auto):
    from app import requirement_evidence
    access(row["tenant_id"], row["user_id"])
    if not permission(row) or not in_hours(row, checks.now()):
        raise mail.Hold("Check automation permissions and contact hours.")
    if not settings.concierge_requirement_delivery:
        raise mail.Hold("Email delivery is disabled.")
    if row["mode"] != ("auto" if auto else "draft"):
        raise mail.Hold("This message does not have permission to send.")
    booking = db.get_booking(row["booking_id"], row["tenant_id"])
    if not booking or booking["status"] != "confirmed":
        raise mail.Hold("Booking changed.")
    evidence = requirement_evidence.read(booking)
    status, reason = decide(row, booking, evidence, checks.now())
    if status != "due":
        raise mail.Hold(reason)
    if mail.envelope(row, booking, evidence) != without_token(row["draft"]):
        raise mail.Hold("Draft withdrawn. Review the current requirements.")


def send(row, *, auto):
    if row["status"] != "draft" or not row.get("draft"):
        raise Error("There is no current draft to approve.")
    if not settings.concierge_requirement_delivery:
        raise Error("Delivery is disabled. The draft is still available.")
    try:
        verify(row, auto)
    except mail.Hold as exc:
        return stop(row, "review", str(exc))
    except Error:
        raise
    except Exception:
        return stop(row, "review", "Could not recheck the booking. Draft withdrawn.")
    claimed = save(row, status="sending", outcome="Checking before delivery",
                   next_at=(checks.now() + timedelta(minutes=10)).isoformat())
    try:
        if not reserve(row["tenant_id"], row["booking_id"], "requirement"):
            return stop(claimed, "review", "Another reminder is already scheduled nearby.")
        verify(claimed, auto)
    except Exception:
        return stop(claimed, "review", "Final checks changed. No message sent.")
    try:
        receipt = mail.deliver(row["tenant_id"], claimed["draft"], auto)
    except mail.mailbox.MailNotSentBeforeRequest:
        return stop(claimed, "review", "Mailbox unavailable. No message sent.")
    except Exception:
        return uncertain(claimed)
    rules = claimed["rules"]
    rules = dict(rules, receipts=rules.get("receipts", []) + [receipt["id"]])
    return save(claimed, status="watching", draft=None, sent=claimed["sent"] + 1,
                rules=rules, last_sent=receipt["sent_at"], outcome="Follow-up sent. Still monitoring.",
                next_at=checks.now().isoformat())


DEFAULTS = dict(before=48, alert=24, gap=24, maximum=1, opening=9, closing=17, completion=True)
MODES = ("off", "notify", "draft", "auto")


def policy(tid):
    rows = db.db().table(POLICY).select("*").eq("tenant_id", tid).limit(1).execute().data
    return rows[0] if rows else dict(mode="off", revision=0, standing=False, rules=DEFAULTS)


def configure(tid, uid, revision, mode, standing, rules):
    from postgrest.exceptions import APIError
    access(tid, uid)
    if (revision < 0 or mode not in MODES or set(rules) != set(DEFAULTS) or type(rules["completion"]) is not bool
            or any(type(rules[k]) is not int for k in rules if k != "completion")
            or not 0 <= rules["opening"] < rules["closing"] <= 24
            or not 1 <= rules["alert"] < rules["before"] <= 8760
            or not 1 <= rules["gap"] <= 720 or not 1 <= rules["maximum"] <= 3
            or (standing and mode == "off")):
        raise Error("Check follow-up times, limits and permissions.")
    if mode == "auto" and not settings.concierge_requirement_delivery:
        raise Error("Automatic delivery is unavailable.")
    rules = dict(rules, since=checks.now().isoformat())
    values = dict(user_id=uid, mode=mode, standing=standing, revision=revision+1, rules=rules)
    table = db.db().table(POLICY)
    try:
        result = (table.update(values).eq("tenant_id", tid).eq("revision", revision)
                  if revision else table.insert(dict(values, tenant_id=tid))).execute().data
    except APIError as exc:
        if exc.code != "23505":
            raise
        result = []
    if not result:
        raise Error("Settings changed. Reload before saving.")


def permission(row):
    p = policy(row["tenant_id"])
    return (p["mode"] != "off" and row["rules"]["revision"] == p["revision"]
            and MODES.index(row["mode"]) <= MODES.index(p["mode"])
            and (not row.get("standing") or (p["standing"] and row["user_id"] == p["user_id"])))


def in_hours(row, now):
    return row["rules"]["opening"] <= now.astimezone(checks.UK).hour < row["rules"]["closing"]


def prepare(tid, booking, p, mode=None, fixed=None, escalate=None, *, standing=False):
    from app import requirement_evidence
    if not booking or booking["tenant_id"] != tid or booking["status"] != "confirmed":
        raise Error("Choose a confirmed booking in this diary.")
    mode = mode or p["mode"]
    if mode not in MODES[1:] or MODES.index(mode) > MODES.index(p["mode"]):
        raise Error("Choose a permitted follow-up in Settings → Automation.")
    ev = requirement_evidence.read(booking)
    if ev["result"] in ("empty", "complete"):
        raise Error("There are no outstanding requirements.")
    start = instant(ev["start"])
    address = (booking.get("contact") or "").strip().lower()
    rules = dict(p["rules"], revision=p["revision"], scope=ev["scope"], anchor=ev["start"],
                 ref=booking.get("booking_ref") or booking["id"][:8], recipient=address,
                 reminder=booking.get("reminder_queued_at"))
    if fixed or escalate:
        if not fixed or not escalate:
            raise Error("Choose both UK times or leave both relative to the booking.")
        rules.update(fixed=checks.due_time(fixed).isoformat(), escalate=checks.due_time(escalate).isoformat())
    due, alert = deadlines(rules, start)
    if not due < alert < start or start <= checks.now():
        raise Error("Follow up first, then escalate before the booking starts.")
    if not standing and due <= checks.now():
        raise Error("Choose a future follow-up and escalation time.")
    if mode != "notify":
        if not settings.concierge_requirement_delivery and mode == "auto":
            raise Error("Automatic delivery is unavailable.")
        try:
            mail.contact_ok(tid, address)
            rules["box"], rules["sender"] = mail.sender(tid, booking)
        except ValueError as exc:
            if not standing:
                raise Error("Check contact permissions and mailbox, or choose notify only.") from exc
            mode = "notify"
    return dict(booking_id=booking["id"], mode=mode, evidence=ev, rules=rules, standing=standing)


def register(tid, uid, plan, ident=None):
    from postgrest.exceptions import APIError
    access(tid, uid)
    row = dict(plan, tenant_id=tid, user_id=uid)
    if not permission(row):
        raise Error("Automation settings changed. Review again.")
    if ident:
        row["id"] = ident
    try:
        saved = db.db().table(TABLE).insert(row).execute().data
    except APIError as exc:
        if exc.code == "23505":
            raise Error("This booking already has a responsibility.") from exc
        raise
    if not saved or saved[0]["booking_id"] != row["booking_id"]:
        raise RuntimeError("Missing responsibility receipt")
    return saved[0]


def enrol():
    """Only bookings created after the standing permission. Unique per booking, even after cancellation."""
    if not enabled():
        return
    policies = db._all_rows(lambda count: db.db().table(POLICY).select("*", count=count)
                            .eq("standing", True).order("tenant_id"))
    for p in policies:
        tid, uid = p["tenant_id"], p["user_id"]
        try:
            access(tid, uid)
            known = {r["booking_id"] for r in db._all_rows(lambda count:
                     db.db().table(TABLE).select("booking_id", count=count).eq("tenant_id", tid).order("id"))}
            bookings = db._all_rows(lambda count: db.db().table("bookings").select("*", count=count)
                                    .eq("tenant_id", tid).eq("status", "confirmed")
                                    .gte("created_at", p["rules"]["since"])
                                    .gte("booking_date", checks.now().astimezone(checks.UK).date().isoformat())
                                    .order("booking_date").order("id"))
            for b in bookings:
                if b["id"] in known:
                    continue
                try:
                    plan = prepare(tid, b, p, standing=True)
                    register(tid, uid, plan)
                except Error:
                    continue
                except Exception:
                    log.warning("Standing booking unavailable (id=%s)", b["id"])
        except Error:
            continue
        except Exception:
            log.warning("Standing responsibility scan unavailable (tenant=%s)", tid)


def resolve(row, sent):
    """An operator reconciles an ambiguous send against the connected mailbox."""
    access(row["tenant_id"], row["user_id"])
    if row["status"] != "uncertain":
        raise Error("Delivery is no longer awaiting reconciliation.")
    return stop(row, "review" if sent else "cancelled",
                "You verified delivery in Sent." if sent else "You closed the uncertain delivery without retry.",
                sent=row["sent"] + int(sent), last_sent=checks.now().isoformat() if sent else row["last_sent"],
                notify=False)


def reserve(tid, bid, kind):
    return db.db().rpc("reserve_requirement_contact", {
        "p_tenant": tid, "p_booking": bid, "p_kind": kind}).execute().data is True


INSTRUCTIONS = (
    "To monitor one confirmed booking's requirements, propose schedule_check with scope "
    "booking_requirements and the exact booking_id from list_bookings. The operator picks "
    "deadlines and permissions on the card. Never claim monitoring has started before confirmation. "
    "For all new bookings direct the owner to Settings → Automation → Booking requirements."
)


def stage(tid, client, action):
    from app import concierge_actions
    import re
    if not enabled():
        raise Error("Booking responsibilities are disabled.")
    key = str(action.get("booking_id") or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", key):
        raise Error("Choose one booking reference.")
    b = concierge_actions._resolve_booking(tid, client, key)
    p = policy(tid)
    plan = prepare(tid, b, p, standing=True)
    rules = plan["rules"]
    choices = list(MODES[1:MODES.index(plan["mode"])+1])
    if "auto" in choices and not settings.concierge_requirement_delivery:
        choices.remove("auto")
    due, alert = deadlines(rules, instant(rules["anchor"]))
    title = f"Monitor requirements · {rules['ref']} · {b['booking_date']}"
    card = dict(modes=choices, recipient=rules["recipient"], sender=rules.get("sender"),
                follow=checks.display(due.isoformat()), alert=checks.display(alert.isoformat()),
                before=rules["before"], hours=rules["alert"], maximum=rules["maximum"],
                gap=rules["gap"], opening=rules["opening"], closing=rules["closing"],
                missing=plan["evidence"]["missing"] + plan["evidence"]["review"])
    payload = dict(kind="booking_requirements", booking_id=b["id"], rules=rules, card=card,
                   fingerprint=plan["evidence"]["fingerprint"])
    return title, payload, ["Stops on completion or cancellation. Never changes the booking."], None


def confirm_plan(tid, uid, proposal, choice):
    access(tid, uid)
    payload = proposal["payload"]
    if (proposal.get("user_id") != uid or proposal.get("tenant_id") != tid or not choice
            or choice.get("mode") not in payload["card"]["modes"]):
        raise Error("Review the booking and select a permitted action.")
    b = db.get_booking(payload["booking_id"], tid)
    plan = prepare(tid, b, policy(tid), choice["mode"], choice.get("follow"), choice.get("alert"))
    if (plan["evidence"]["fingerprint"] != payload["fingerprint"]
            or any(payload["rules"].get(k) != v for k,v in plan["rules"].items()
                   if k not in ("fixed","escalate"))):
        raise Error("This booking or its permissions changed. Request a new card.")
    return plan


def change(tid, uid, ident, revision, action, choice):
    access(tid, uid)
    row = owned(tid, uid, ident)
    if row["revision"] != revision:
        raise Error("This item changed. Refresh and review it again.")
    if action in ("verified", "close"):
        return resolve(row, action == "verified")
    if action != "change":
        return control(row, action)
    if row["status"] not in ("watching","draft","paused","review","escalated"):
        raise Error("This item cannot be changed.")
    if not choice:
        raise Error("Choose a new follow-up.")
    b = db.get_booking(row["booking_id"], tid)
    p = policy(tid)
    plan = prepare(tid, b, p, choice["mode"], choice.get("follow"), choice.get("alert"))
    if plan["rules"]["recipient"] != row["rules"]["recipient"]:
        raise Error("The booking contact changed. Resolve it manually.")
    if row.get("standing") and (not p["standing"] or p["user_id"] != uid):
        raise Error("This standing permission is no longer current.")
    plan["rules"].update(baseline=checks.now().isoformat(), receipts=row["rules"].get("receipts", []))
    return save(row, status="watching", draft=None, rules=plan["rules"], mode=plan["mode"],
                next_at=checks.now().isoformat(), evidence=plan["evidence"], outcome="Updated by you")


def records(tid, uid):
    access(tid, uid)
    p = policy(tid)
    def query():
        return db.db().table(TABLE).select("*").eq("tenant_id",tid).eq("user_id",uid)
    active = query().in_("status", ["watching","draft","review","paused","uncertain","sending","escalated"])
    rows = active.order("updated_at",desc=True).limit(101).execute().data
    recent = (query().in_("status", ["cancelled","completed","expired"])
              .order("updated_at",desc=True).limit(5).execute().data)
    items = []
    for row in rows[:100]+recent:
        rules = row["rules"]
        due, alert = deadlines(rules, instant(row["evidence"].get("start",rules["anchor"]))
                               if not rules.get("fixed") else instant(rules["anchor"]))
        item = {k:row[k] for k in ("id","revision","mode","status","outcome","sent","standing")}
        item.update(ref=rules["ref"], contact=rules["recipient"], follow=checks.display(due.isoformat()),
                    alert=checks.display(alert.isoformat()), maximum=rules["maximum"],
                    history=row["history"][-8:])
        if row["status"] in ("draft","uncertain") and row.get("draft"):
            item["draft"] = {k:row["draft"][k] for k in ("subject","body","to","sender")}
        items.append(item)
    return dict(items=items, more=len(rows)>100, modes=list(MODES[1:MODES.index(p["mode"])+1]),
                delivery=settings.concierge_requirement_delivery)


def brief(tid, uid, start, end):
    access(tid, uid)
    rows = db._all_rows(lambda count: db.db().table(TABLE).select("status,updated_at,last_sent", count=count)
                        .eq("tenant_id",tid).eq("user_id",uid).order("id"))
    completed = sum(r["status"] == "completed" and start <= instant(r["updated_at"]) < end for r in rows)
    waiting = sum(r["status"] in ("review","escalated","draft","uncertain") for r in rows)
    sent = sum(bool(r["last_sent"]) and start <= instant(r["last_sent"]) < end for r in rows)
    return completed, waiting, sent
