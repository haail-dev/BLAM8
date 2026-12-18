"""Verified activity since a member opened their brief. No model or side effects."""
from datetime import datetime, timedelta, timezone
import logging

from app import db, job_people, money, people, scheduling

log = logging.getLogger(__name__)
UTC = timezone.utc


def stamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(UTC) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def acknowledge(ctx, value):
    """Advance only the authenticated member, never backwards across tabs."""
    end = stamp(value)
    if (not ctx.user_id or ctx.viewing_as or not end or end > datetime.now(UTC)):
        return False
    iso = end.isoformat()
    (db.db().table("tenant_members").update({"debrief_seen_at": iso})
     .eq("tenant_id", ctx.tenant_id).eq("user_id", ctx.user_id).eq("active", True)
     .or_(f"debrief_seen_at.is.null,debrief_seen_at.lt.{iso}").execute())
    return True


def activity(tenant_id, start, end, *, client=None, member=None, default_id=None,
             diary=True, ignored=()):
    """Half-open windows. Never count an outbound campaign, draft or offer as a reply."""
    counts = {}
    if people.can_open(member, "inbox"):
        # A reply can go out long after the original enquiry arrived.
        rows = db._all_rows(lambda count: (
            (client or db.db()).table("email_log")
            .select("id,mailbox_id,from_address,status,sent_via,created_at,sent_at", count=count)
            .eq("tenant_id", tenant_id).eq("kind", "inbound")
            .or_(f"created_at.gte.{start.isoformat()},sent_at.gte.{start.isoformat()}")
            .lt("created_at", end.isoformat()).order("created_at").order("id")))
        for row in rows:
            if (not people.may_read_mailbox(member, row.get("mailbox_id"), default_id)
                    or (row.get("from_address") or "").strip().lower() in ignored):
                continue
            received, sent = stamp(row.get("created_at")), stamp(row.get("sent_at"))
            if received and start <= received < end:
                counts["received"] = counts.get("received", 0) + 1
            if row.get("status") == "sent" and row.get("sent_via") == "auto" and sent and start <= sent < end:
                counts["auto"] = counts.get("auto", 0) + 1

    # Only admins can see the whole activity log. Never derive confirmations from
    # updated_at (edits and calendar sync also change it), or from a sent draft.
    if people.is_admin(member):
        kinds = ["booked", "booking_confirmed", "booking_manual"] if diary else []
        kinds.append("invoice_payment_failed")
        events = db._all_rows(lambda count: (
            (client or db.db()).table("agent_events")
            .select("id,booking_id,kind,detail,contact,email_log(tenant_id,status,sent_via,sent_at)", count=count)
            .eq("tenant_id", tenant_id).in_("kind", kinds)
            .gte("created_at", start.isoformat()).lt("created_at", end.isoformat())
            .order("created_at").order("id")))
        for event in events:
            if (event.get("contact") or "").strip().lower() in ignored:
                continue
            if event["kind"] == "invoice_payment_failed":
                counts["failed"] = counts.get("failed", 0) + 1
                continue
            if not event.get("booking_id"):
                continue
            mail = event.get("email_log") or {}
            if event["kind"] == "booked":
                key = "portal"
            elif (event["kind"] == "booking_confirmed"
                  and (event.get("detail") or {}).get("trigger") == "reply_sent"
                  and mail.get("tenant_id") == tenant_id and mail.get("status") == "sent"
                  and mail.get("sent_via") == "auto" and stamp(mail.get("sent_at"))):
                key = "booked"
            else:
                key = "confirmed"
            counts[key] = counts.get(key, 0) + 1
    return counts


def completed(counts):
    """Text and review destinations shared by Today and the optional morning brief."""
    rows = []
    for key, singular, plural, href in (
        ("received", "message received", "messages received", "/app/conversations"),
        ("auto", "reply sent automatically", "replies sent automatically", "/app/agent-log?kind=sent"),
        ("booked", "booking confirmed automatically", "bookings confirmed automatically", "/app/agent-log?kind=booking_confirmed"),
        ("portal", "portal booking", "portal bookings", "/app/agent-log?kind=portal"),
        ("confirmed", "other booking confirmed", "other bookings confirmed", "/app/agent-log"),
    ):
        n = counts.get(key)
        if n:
            rows.append((f"{n} {singular if n == 1 else plural}", href))
    return rows


def morning(tenant_id, end, replay_since=None, client=None):
    """Independent of every member's read position. The daily due stamp is
    written even on closed days, so use the last composed brief instead."""
    conn = client or db.db()
    start = stamp(replay_since)
    if not start:
        last = (conn.table("agent_events").select("created_at,detail")
                .eq("tenant_id", tenant_id).eq("kind", "morning_debrief")
                .order("created_at", desc=True).limit(1).execute().data or [])
        if last:
            start = stamp((last[0].get("detail") or {}).get("through")) or stamp(last[0]["created_at"])
    start = max(start or end - timedelta(days=1), end - timedelta(days=14))
    counts = activity(tenant_id, start, end, client=conn)
    counts.pop("received", None)  # the morning queue already covers incoming work
    counts.pop("portal", None)    # the existing notification names these customers
    return completed(counts)


def personal(ctx, member, end, *, waiting, bookings, invoices, cfg, default_id, diary, ignored):
    if not member or not people.can_open(member, "today"):
        return None
    start = stamp(member.get("debrief_seen_at"))
    first = start is None
    start = start or end - timedelta(days=1)
    today = end.astimezone(scheduling.DIARY_TZ).date()
    done, review, ahead = [], [], []
    partial = invoices is None and people.can_open(member, "money")
    try:
        counts = activity(ctx.tenant_id, start, end, client=ctx.client, member=member,
                          default_id=default_id, diary=diary, ignored=ignored)
        if failed := counts.get("failed"):
            review.append((f"{failed} failed payment attempt{'s' if failed != 1 else ''}", "/app/agent-log"))
        done = [(line, href if people.is_admin(member) else "/app/conversations")
                for line, href in completed(counts)]
    except Exception:
        log.warning("Today activity unavailable", exc_info=True)
        partial = True

    from app import concierge_responsibilities as work
    if work.enabled() and diary and ctx.user_id and not ctx.viewing_as and people.is_admin(member):
        try:
            received, waiting_count, contacted = work.brief(ctx.tenant_id, ctx.user_id, start, end)
            for count, label, section in ((received, "with all requirements received", done),
                                          (contacted, "followed up", done),
                                          (waiting_count, "needing your attention", review)):
                if count:
                    section.append((f"{count} booking{'s' if count != 1 else ''} {label}", "/app/concierge"))
        except work.Error:
            pass
        except Exception:
            partial = True
    if people.can_open(member, "inbox"):
        n = sum(1 for c in waiting if people.may_read_mailbox(member, c.get("mailbox_id"), default_id)
                and (c.get("contact") or "").strip().lower() not in ignored)
        if n:
            review.append((f"{n} {'reply' if n == 1 else 'replies'} awaiting review",
                           "/app/conversations?cat=waiting"))
    if diary and people.can_open(member, "diary"):
        if people.does(member):
            job_people.annotate(ctx.tenant_id, bookings)
        mine = [b for b in bookings if people.owns_booking(member, b, cfg)
                and (b.get("contact") or "").strip().lower() not in ignored]
        proposed = sum(b.get("status") == "proposed" for b in mine)
        if proposed:
            review.append((f"{proposed} proposed booking{'s' if proposed != 1 else ''}", "/app/diary"))
        confirmed = [b for b in mine if b.get("status") == "confirmed"]
        if confirmed:
            day = min(b["booking_date"] for b in confirmed)
            n = sum(b["booking_date"] == day for b in confirmed)
            when = "today" if day == today.isoformat() else "on " + datetime.fromisoformat(day).strftime("%a %d %b")
            ahead.append((f"{n} confirmed booking{'s' if n != 1 else ''} {when}", "/app/diary"))
    if people.can_open(member, "money") and invoices is not None:
        invoices = [i for i in invoices if (i.get("customer_email") or "").strip().lower() not in ignored]
        paid = [i for i in invoices if i.get("status") == "paid"
                and (at := stamp(i.get("paid_at"))) and start <= at < end]
        if paid:
            n = len(paid)
            done.append((f"{n} invoice{'s' if n != 1 else ''} marked paid", "/app/invoices"))
        late = len(money.overdue_rows(invoices, today))
        if late:
            review.append((f"{late} overdue invoice{'s' if late != 1 else ''}", "/app/money"))
    return {"since": "Last 24 hours" if first else start.astimezone(scheduling.DIARY_TZ).strftime("Since %d %b, %H:%M"),
            "through": end.isoformat() if ctx.user_id and not ctx.viewing_as and not partial else None,
            "partial": partial, "done": done, "review": review, "ahead": ahead}
