"""Decide which permission covers one inbound reply. Tool evidence can veto the model."""
import re

from app import agent, sign_off
from app.dates import pretty_date

HOLD_REVIEW = "Review this booking request before sending."
PERMISSIONS = {"new": "auto_book", "enquiry": "auto_book",
               "move": "auto_reschedule", "cancel": "auto_cancel"}
CHANGES = {"move_booking": "move", "cancel_booking": "cancel"}
_REVIEW = re.compile(r"\b(?:discounts?|refunds?|negotiate|cheaper|price match|special price|"
                     r"only if|provided that|on condition|waive|complaint)\b|\d\s*%", re.I)


def scope(result, state):
    """A tool call, hold or request can never fall through to routine auto-send."""
    state = state or {}
    intent = getattr(result, "booking_intent", "none")
    if intent != "none":
        return intent
    if state.get("bookings") and not state.get("requested_change"):
        return "unclassified"
    if state.get("calls") and all(isinstance(out, dict) and out.get("error") == "already_booked"
                                  for _, _, out in state["calls"]):
        return "unclassified"
    if (state.get("requested_change") or result.scheduling_requested
            or result.booking_details or result.thread_state == "booked"
            or any(name not in ("check_stock", "reserve_stock") for name, _, _ in state.get("calls", []))):
        return "review"
    return "none"


def _refusal(out, intent):
    if not isinstance(out, dict) or out.get("owner_review"):
        return True
    # An intake question may legitimately follow a temporary reservation.
    if intent == "enquiry" and out.get("error") == "missing_info":
        return bool(out.get("reason") or out.get("lapsed_on_record") or not out.get("missing")
                    or any("(" in str(field).replace("(s)", "").replace("(es)", "")
                           for field in out["missing"]))
    return bool(out.get("error"))


def decision(result, state, email, flags, config):
    """Return the required Diary permission and any mandatory review reason."""
    intent = scope(result, state)
    if intent == "none":
        return None, ""
    state = state or {}
    key = PERMISSIONS.get(intent)
    inbound = (email.get("subject") or "") + "\n" + agent.strip_quoted(email.get("body") or "")
    if intent == "unclassified":
        return None, HOLD_REVIEW
    if not key or _REVIEW.search(inbound) or state.get("reservations"):
        return None, "Review the whole request before acting on the booking."
    calls = state.get("calls", [])
    changes = [name for name, _, _ in calls if name in CHANGES]
    held = state.get("bookings")
    if (not any(flags.get(k) for k in ("scheduling", "transport", "field_service"))
            or state.get("booking_unsupported") or state.get("verification_unavailable")
            or any(name in ("handoff_booking_to_owner", "reserve_stock", "join_waitlist")
                   or _refusal(out, intent)
                   for name, _, out in calls)):
        return None, "Check the booking requirements and availability before replying."
    if intent in ("move", "cancel"):
        if (len(changes) != 1 or CHANGES[changes[0]] != intent or held
                or not state.get("requested_change") or not flags.get("scheduling")
                or any(name not in (*CHANGES, "check_availability", "check_appointment_availability")
                       for name, _, _ in calls)):
            return None, "Review the requested change in the Diary before replying."
    elif changes or (intent == "new" and not held):
        return None, "Check the booking in the Diary before replying."
    elif intent == "enquiry":
        if (any(b.get("status") != "offered" for b in held or [])
                or re.search(r"\b(?:booked|confirmed|cancelled|rescheduled|moved)\b", result.text, re.I)
                or not (calls or "?" in result.text)):
            return None, "Check the booking details before replying."
    if (config or {}).get(key) is not True:
        return None, (HOLD_REVIEW if key == "auto_book"
                      else "Handle this change in the Diary before replying.")
    return key, ""


def execute_change(state, cfg, channel):
    """Only a successful existing diary tool may supply a confirmation."""
    name, args, execute = state["requested_change"]
    outcome = execute(name, args)
    if not outcome or outcome.get("error") or outcome.get("late") or not outcome.get("booking_ref"):
        return ""
    ref = outcome["booking_ref"]
    if name == "cancel_booking" and outcome.get("cancelled"):
        message = f"Your booking {ref} has been cancelled."
    elif (name == "move_booking" and outcome.get("moved") and outcome.get("date")
          and outcome.get("window") and outcome.get("status") == "confirmed"):
        message = f"Your booking {ref} has been moved to {pretty_date(outcome['date'])} at {outcome['window']}."
    else:
        return ""
    return sign_off.apply(message, cfg, channel)[0]
