"""Customer-selected actions. Never pass a client-supplied tool name to a dispatcher."""
import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app import booking_policy, db, diary_booking, diary_config, money_policy, portal_data, scheduling, services
from app import slotgrid, wallet
from app.booking_errors import capacity_conflict
from app.config import settings
from app.security import _client_ip, rate_limit


def _private(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/portal/{slug}", dependencies=[Depends(_private)])


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Account(_Input):
    action: Literal["bookings", "quotes", "invoices", "identify"]
    session: str = Field(default="", max_length=100)
    ref: str = Field(default="", max_length=20)


def _business(slug):
    from app import portal
    tenant, cfg = portal._portal_tenant(slug.strip().lower())
    if not tenant:
        raise HTTPException(404)
    return tenant, cfg


def show_finance(cfg):
    return cfg.get("portal_show_prices") is not False and not money_policy.mode(cfg)


@router.post("/account", dependencies=[Depends(rate_limit("portal_account", 60, 3600))])
def account(slug: str, body: Account, request: Request):
    from app import portal, security
    t, cfg = _business(slug)
    tid = t["id"]
    contact = None
    if body.ref.strip():
        if security.count_hits("portal_ref_miss", request, 3600) >= 12:
            raise HTTPException(429)
        contact = portal.contact_for_code(tid, body.ref.strip().upper())
        if not contact:
            security.note_hit("portal_ref_miss", request, 3600)
    elif body.session:
        contact = portal._resolve_session(tid, body.session)
    if not contact or not contact.get("email"):
        return {"error": "verify"}
    session = portal_data.PortalSession(tid, t["name"], contact=contact)
    if body.action == "identify":
        # Only a fresh proof can extend the lifetime of a session.
        token = portal._mint_session(tid, contact["id"]) if body.ref.strip() else body.session
        return {"session": token, "name": contact.get("name") or ""}
    if body.action == "bookings":
        if "scheduling" not in db.visible_modules(tid):
            return {"error": "unavailable"}
        rows = portal_data._upcoming(session)
        keys = ("booking_ref", "date", "window", "status")
    elif not show_finance(cfg):
        return {"error": "unavailable"}
    elif body.action == "invoices":
        rows = portal_data._list_my_invoices(session, {})["invoices"]
        keys = ("ref", "status", "total", "due_date", "pay_online", "pay_url")
    else:
        rows = portal_data._list_my_quotes(session, {})["quotes"]
        keys = ("ref", "status", "total", "valid_until", "view_url")
    items = [{k: r.get(k) for k in keys if k != "pay_url" or r.get("pay_online")} for r in rows]
    if body.action == "bookings" and body.session and not body.ref.strip() and _pilot(tid):
        try:
            setup = _setup(t, cfg)
            if setup:
                ids = [r["booking_id"] for r in rows if r["status"] == "confirmed" and r["booking_id"]]
                managed = _manageable(session, cfg, setup, body.session, ids)
                for row, item in zip(rows, items):
                    selected = managed.get(row["booking_id"])
                    if selected and _same_booking(row, selected[0]):
                        item["manage"] = selected[1]
        except Exception:
            # Existing account reads must still work when a write guard is unavailable.
            for item in items:
                item.pop("manage", None)
    return {"items": items}


class Search(_Input):
    day: date
    party_size: int = Field(strict=True, ge=1, le=100000)


class Selection(Search):
    window: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    email: str = Field(max_length=254)
    name: str = Field(min_length=1, max_length=80)


class Confirmation(_Input):
    challenge: str = Field(min_length=24, max_length=64)
    code: str = Field(pattern=r"^[0-9]{6}$")


@dataclass
class _Proof:
    tenant_id: str
    choice: Selection
    revision: object
    code: str
    expires: float
    attempts: int = 5
    processing: bool = False
    completed: float = 0
    receipt: dict | None = None


# Same single-worker boundary as portal sessions. A restart loses pending proofs.
_pending: dict[str, _Proof] = {}
_lock = Lock()


def _take(tid, body, started):
    """Only one submission may write. Later retries may read its verified receipt."""
    with _lock:
        proof = _pending.get(body.challenge)
        if not proof or proof.tenant_id != tid:
            return None
        if proof.expires <= time.monotonic():
            _pending.pop(body.challenge)
            return None
        if not secrets.compare_digest(proof.code, body.code):
            proof.attempts -= 1
            if not proof.attempts:
                _pending.pop(body.challenge)
            return None
        if proof.processing or started < proof.completed:
            return {"error": "processing"}
        if not proof.receipt:
            proof.processing = True
        return proof


def _pilot(tid):
    return bool(tid and settings.portal_guest_booking_tenant_id == str(tid))


def _setup(t, cfg):
    """Only an explicit single-unit diary with supported intake may accept new guests."""
    tid = t["id"]
    if not _pilot(tid) or "scheduling" not in db.visible_modules(tid):
        return None
    schedule = db.get_scheduling_config(tid) or {}
    options = diary_config.party_services(schedule)
    if not options or services.timing(options[0]) != "time":
        return None
    profile = booking_policy.compile_profile(schedule, tenant_id=tid)
    if booking_policy.refusal(profile) or db.list_requirement_groups(tid):
        return None
    rules = diary_booking.policies(cfg.get("onboarding_state"))
    labels = [f.get("label") for f in schedule.get("intake_fields") or [] if f.get("required")]
    for rule in rules:
        labels.extend(rule.get("requirements", []))
    if (len(rules) > 1 or any(label not in ("Party size", "Customer name") for label in labels)
            or any(f.get("doc") for f in schedule.get("intake_fields") or [])):
        return None
    party = diary_config.clean_party_size(schedule["party_size"])
    limit = min(party["max_people"] or 100000, max(party["unit_limits"].values()))
    return schedule, profile, rules, limit


def guest_view(t, cfg):
    if not _pilot(t["id"]):
        return None
    try:
        setup = _setup(t, cfg)
    except Exception:
        return None
    if not setup:
        return None
    schedule, _, _, limit = setup
    today = datetime.now(scheduling.DIARY_TZ).date()
    return {"maximum": limit, "today": today.isoformat(), "last": (today + timedelta(days=180)).isoformat(),
            "minutes": diary_config.party_services(schedule)[0]["minutes"]}


def _check(slug, choice):
    t, cfg = _business(slug)
    setup = _setup(t, cfg)
    if not setup:
        raise HTTPException(404)
    return t, cfg, setup[1], setup[2], list(_slots(t["id"], setup, choice))


def _slots(tid, setup, choice, original=None):
    schedule, profile, rules, limit = setup
    today = datetime.now(scheduling.DIARY_TZ).date()
    if not today <= choice.day <= today + timedelta(days=180):
        raise HTTPException(422, detail="Choose a date within the next 180 days.")
    if choice.party_size > limit:
        raise HTTPException(422, detail="Please contact the business about a larger group.")
    execute, _ = scheduling.make_executor(tid, source="portal", service_types=schedule["service_types"],
                                          portal_reservation=original,
                                          diary_rules=rules, booking_profile=profile)
    day = choice.day.isoformat()
    out = execute("check_availability", {"date_from": day, "date_to": day, "party_size": choice.party_size})
    if "available" not in out:
        raise HTTPException(409)
    occupied = set()
    if original:
        # The same contact cannot move onto another of their bookings.
        occupied = {b.get("window") for b in db.bookings_for_contact(tid, original["contact"])
                    if b.get("booking_date") == day and b.get("status") in ("confirmed", "proposed")}
        if "day" in occupied:
            return {}
    return {s["window"]: s for s in out["available"] if s["date"] == day and not s.get("out_of_hours")
            and s["window"] not in occupied}


@router.post("/times", dependencies=[Depends(rate_limit("portal_times", 90, 3600))])
def times(slug: str, body: Search):
    # No occupancy, counts, internal resources or private diary data leave this endpoint.
    return {"times": _check(slug, body)[-1]}


@router.post("/code", dependencies=[Depends(rate_limit("portal_booking_code", 10, 3600))])
async def request_code(slug: str, body: Selection, request: Request):
    from app import mailbox, portal
    from starlette.concurrency import run_in_threadpool
    body.email = body.email.strip().lower()
    body.name = " ".join(body.name.split())
    if not body.name or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,63}", body.email):
        raise HTTPException(422)
    t, _, profile, rules, starts = await run_in_threadpool(_check, slug, body)
    if body.window not in starts:
        return {"error": "changed"}
    if not portal._verify_allowed(body.email, _client_ip(request)):
        raise HTTPException(429)
    key, code = secrets.token_urlsafe(24), f"{secrets.randbelow(1000000):06d}"
    now = time.monotonic()
    with _lock:
        for old in [k for k, p in _pending.items() if p.expires <= now]:
            _pending.pop(old)
        if len(_pending) >= 1000:
            raise HTTPException(429)
        _pending[key] = _Proof(t["id"], body, (profile.identity, rules), code, now + 600)
    try:
        await mailbox.send_mail(t["id"], body.email, f"Booking code for {t['name']}",
                                f"Your code is {code}. It expires in 10 minutes.\n\n"
                                f"{body.day:%d %B %Y} at {body.window} for {body.party_size}. "
                                "Return to the portal to confirm. No booking has been made yet. "
                                "If you did not request this, ignore this email.")
    except Exception:
        with _lock:
            _pending.pop(key, None)
        return {"error": "delivery"}
    return {"challenge": key}


@router.post("/confirm", dependencies=[Depends(rate_limit("portal_booking_confirm", 20, 3600))])
async def confirm(slug: str, body: Confirmation, request: Request):
    from starlette.concurrency import run_in_threadpool
    started = time.monotonic()
    t, _ = await run_in_threadpool(_business, slug)
    if not _pilot(t["id"]):
        raise HTTPException(404)
    proof = _take(t["id"], body, started)
    if not proof:
        return {"error": "code"}
    if isinstance(proof, dict):
        return proof
    if proof.receipt:
        # Recheck the original row only. A moved or cancelled booking must
        # never be revived or described by an out-of-date confirmation.
        receipt = proof.receipt
        try:
            row = await run_in_threadpool(db.get_booking, receipt["booking_id"], proof.tenant_id)
        except Exception:
            return {"error": "uncertain"}
        if not row or row.get("contact") != proof.choice.email or not _same_booking(receipt, row):
            return {"error": "uncertain"}
        return _confirmation(receipt)
    try:
        result = await _book_once(slug, request, proof)
        if not result.get("booked"):
            return result
        with _lock:
            proof.receipt = result["booking"]
            proof.completed = time.monotonic()
        return _confirmation(proof.receipt)
    finally:
        with _lock:
            proof.processing = False
            if not proof.receipt:
                _pending.pop(body.challenge, None)


def _confirmation(row):
    return {"booked": True, "date": row["date"], "window": row["window"], "ref": row["booking_ref"]}


async def _book_once(slug, request, proof):
    from app import portal
    from starlette.concurrency import run_in_threadpool
    choice = proof.choice
    t, cfg, profile, rules, starts = await run_in_threadpool(_check, slug, choice)
    if (proof.tenant_id != t["id"] or proof.revision != (profile.identity, rules)
            or choice.window not in starts):
        return {"error": "changed"}
    if not portal._booking_allowed(t["id"], _client_ip(request)):
        raise HTTPException(429)
    contact = await run_in_threadpool(db.crm_get_or_create_contact, t["id"], choice.email, name=choice.name)
    session = portal_data.PortalSession(
        t["id"], t["name"], contact=contact, scheduling_on=True, diary_rules=rules,
        max_bookings=int(cfg.get("portal_max_active_bookings") or 0),
        confirmation_on=cfg.get("portal_booking_confirmation") is not False, direct_profile=profile)
    result = await portal_data._create_booking(session, {
        "date": choice.day.isoformat(), "window": choice.window, "party_size": choice.party_size,
        "summary": f"Booking for {choice.party_size}",
        "details": {"Customer name": choice.name, "Party size": str(choice.party_size)}})
    if result.get("error") == "verification_unavailable":
        return {"error": "uncertain"}
    if result.get("error") in ("already_booked", "booking_limit"):
        return {"error": result["error"]}
    if not result.get("booked"):
        return {"error": "changed"}
    return result


def _same_booking(view, booking):
    return all(view[k] == booking.get(field) for k, field in (
        ("booking_ref", "booking_ref"), ("date", "booking_date"), ("window", "window"), ("status", "status")))


def _manageable(session, cfg, setup, token, ids):
    """A read grant (e.g. on-site contact) is not a cancellation grant."""
    if not ids:
        return {}
    tid = session.tenant_id
    schedule, profile, rules, _ = setup
    billed = db.invoiced_booking_ids(tid, ids)
    # The launch schema omits equipment hire. A failed ledger read on the
    # full schema must still prevent changes, even for an unpaid reservation.
    if not settings.launch_schema:
        billed = billed | set(db.deposits_for_bookings(tid, ids))
    credits = wallet.credits_of(schedule)
    now = datetime.now(scheduling.DIARY_TZ)
    mode = cfg.get("portal_reschedule_mode") or "auto"
    if mode not in ("approve", "auto"):
        return {}
    approval = mode == "approve"
    result = {}
    for row in db.bookings_by_ids(tid, ids):
        if (row["id"] not in ids or row.get("tenant_id") != tid or row["id"] in billed
                or row.get("status") != "confirmed" or not row.get("booking_ref")
                or (row.get("contact") or "").lower() != session.contact["email"].lower()
                or row.get("quantity") not in (None, 1) or not row.get("updated_at")
                or row.get("source") == "calendar" or row.get("deposit_amount") or row.get("quoted_amount")
                or row.get("unit_id") or row.get("hire_state")
                or row.get("recurrence_id") or row.get("engineer_id") or not row.get("details")):
            continue
        details = row["details"]
        parsed, options, error = scheduling._party_request(schedule, {"details": details}, existing=True)
        if error or not any(o["resource"] == row["resource_type"] and o["name"] == details.get("Service")
                            and not o.get("price") and slotgrid.blocks_for_minutes(o["minutes"]) == row["length_blocks"]
                            for o in options):
            continue
        start = datetime.combine(date.fromisoformat(row["booking_date"]),
                                 slotgrid.time_at(row["start_block"]), tzinfo=scheduling.DIARY_TZ)
        if start <= now or start.strftime("%H:%M") != row["window"]:
            continue
        late = start.timestamp() - now.timestamp() < credits["late_hours"] * 3600
        if late and credits["late_move_charged"]:
            continue
        # Opaque snapshot binds the confirmation to the exact account, row and policy shown.
        raw = json.dumps([tid, token, row, profile.identity, rules, credits, approval, late],
                         default=str, sort_keys=True)
        result[row["id"]] = (row, {"version": hashlib.sha256(raw.encode()).hexdigest(),
                                   "party_size": parsed["party_size"], "approval": approval,
                                   "can_cancel": not late})
    return result


class Reservation(_Input):
    session: str = Field(min_length=1, max_length=100)
    booking_ref: str = Field(min_length=1, max_length=64)
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class Alternatives(Reservation):
    day: date


class Change(Reservation):
    action: Literal["move", "cancel"]
    confirm: bool = Field(strict=True)
    day: date | None = None
    window: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _reservation(slug, body):
    from app import portal
    t, cfg = _business(slug)
    tid = t["id"]
    setup = _setup(t, cfg)
    if not setup:
        raise HTTPException(404)
    contact = portal._resolve_session(tid, body.session)
    if not contact or not contact.get("email"):
        return None
    session = portal_data.PortalSession(tid, t["name"], contact=contact, scheduling_on=True)
    matches = [b for b in portal_data._upcoming(session) if b["booking_ref"] == body.booking_ref]
    if len(matches) != 1:
        return None
    bid = matches[0]["booking_id"]
    selected = _manageable(session, cfg, setup, body.session, [bid]).get(bid)
    if not selected or not _same_booking(matches[0], selected[0]):
        return None
    row, permission = selected
    if not secrets.compare_digest(permission["version"], body.version):
        return None
    return session, setup, row, permission


@router.post("/alternatives", dependencies=[Depends(rate_limit("portal_alternatives", 60, 3600))])
def alternatives(slug: str, body: Alternatives):
    current = _reservation(slug, body)
    if not current:
        return {"error": "stale"}
    session, setup, row, permission = current
    search = Search(day=body.day, party_size=permission["party_size"])
    return {"times": list(_slots(session.tenant_id, setup, search, row))}


def _apply_change(slug, body, ip):
    from app import portal
    if not body.confirm or (body.action == "cancel" and (body.day or body.window)) or (
            body.action == "move" and not (body.day and body.window)):
        raise HTTPException(422)
    current = _reservation(slug, body)
    if not current:
        return {"error": "stale"}
    session, setup, row, permission = current
    tid = session.tenant_id
    if not portal._move_allowed(tid, ip):
        raise HTTPException(429)
    if body.action == "cancel":
        if not permission["can_cancel"]:
            return {"error": "stale"}
        execute, _ = scheduling.make_executor(
            tid, contact=session.contact["email"], source="portal", service_types=setup[0]["service_types"],
            diary_rules=setup[2], booking_profile=setup[1], portal_reservation=row)
        result = execute("cancel_booking", {"booking_ref": row["booking_ref"]})
        if not result.get("cancelled"):
            return {"error": "stale"}
        portal_data._notify_cancellation(session, row)
        return {"cancelled": True}
    search = Search(day=body.day, party_size=permission["party_size"])
    slot = _slots(tid, setup, search, row).get(body.window)
    if not slot:
        return {"error": "unavailable_time"}
    if permission["approval"]:
        request_id = hashlib.sha256(f"{body.version}/{body.day}/{body.window}".encode()).hexdigest()
        result = portal_data._request_reschedule(session, row, body.day, body.window, request_id=request_id)
        return {"requested": True} if result.get("requested") else {"error": "uncertain"}
    try:
        updated = db.change_portal_reservation(tid, row, target=slot)
    except Exception as exc:
        if capacity_conflict(exc):
            return {"error": "unavailable_time"}
        raise
    if not updated:
        return {"error": "stale"}
    return session, row, updated


@router.post("/change", dependencies=[Depends(rate_limit("portal_change", 20, 3600))])
async def change(slug: str, body: Change, request: Request):
    from starlette.concurrency import run_in_threadpool
    result = await run_in_threadpool(_apply_change, slug, body, _client_ip(request))
    if isinstance(result, dict):
        return result
    session, row, updated = result
    await portal_data._finish_move(session, row, updated)
    return {"moved": True, "date": updated["booking_date"], "window": updated["window"]}
