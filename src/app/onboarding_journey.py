"""Application-owned wizard order and action descriptions; no execution authority."""
import re
from app.onboarding_contract import GROUPS, ONBOARDING_GROUPS, group_order

STEPS = ("interview", "mailbox", "voice", "knowledge")
ORDER = (*STEPS[:3], *ONBOARDING_GROUPS, "knowledge")
LABELS = {**GROUPS, "interview": "About you", "mailbox": "Customer inbox", "voice": "Voice", "knowledge": "Knowledge"}


def describe(step, *, connected=None, saved=None, guide=None):
    step = "interview" if step == "industry" else step
    if step not in STEPS:
        return None
    order = (*STEPS[:3], *group_order(guide), "knowledge") if guide else ORDER
    index = order.index(step)
    next_step = order[index+1] if index+1 < len(order) else None
    target = ({"label": LABELS[next_step], "href": ("/app/setup/" if next_step in GROUPS else "/onboarding/")+next_step} if next_step else
              {"label": "Today", "href": "/app/"})
    return {"phase": "initial_wizard", "current": step, "current_label": LABELS[step],
            "order": [{"id": s, "label": LABELS[s]} for s in order],
            "subsequent_phase": "After Voice, review the applicable settings groups. Knowledge is the final step.",
            "saved_completion": saved or {}, "connected": connected, "next": target,
            "effect": ("Open Voice for review; do not start sent-email learning." if step == "mailbox" else
                       "Submit the reviewed form using its normal validation; this does not connect a mailbox." if step == "interview" else
                       "Save the reviewed voice choices and open the guided settings." if step == "voice" else
                       "Continue only through the existing Knowledge review and pending-draft safeguards."),
            "requires_click": True}


def settings_surface(path, method):
    from app.onboarding_contract import ROUTES
    path = path.rstrip('/')
    if method == 'GET' and path in ('/app/diary', '/app/money', '/concierge/setup-status'):
        return True
    if path in ('/app/settings/scheduling', '/app/payments/methods'):
        return True
    return any(path == root or path.startswith(root + '/') for root in
               (*ROUTES, '/app/setup', '/concierge/setup-cards'))


def is_navigation_request(message):
    text = message.casefold()
    if re.search(r"\b(fill|change|correct|rewrite|set|add|replace|remove)\b", text):
        return False
    return bool(re.search(r"\b(take me|next (step|page)|please continue|save (it|this|that)|move (on|to)|go (on|to))\b", text))


def navigation_reply(journey):
    current, target = journey["current_label"], journey["next"]["label"]
    if journey["current"] == "mailbox" and journey["connected"] is not True:
        return ("You are on Customer inbox. Voice is next after a mailbox is connected. "
                "I cannot verify an available Continue action for this connection. You can pause here without connecting.")
    return (f"You are on {current}. Next is {target}. Review this page, then use its Continue action "
            f"when you choose. {journey['effect']} Nothing is submitted by this reply.")
