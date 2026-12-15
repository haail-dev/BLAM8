"""Read-only release sources for the operator's own business.

This binding never looks up another business, publishes business notes or
grants a feature. The sources below are assembled from the running app.
"""
import re
from uuid import UUID

from app import db, platform_content, platform_facts, plans
from app.config import settings


def enabled(tenant_id: str) -> bool:
    selected = settings.product_knowledge_tenant_id.strip()
    if not selected or not tenant_id:
        return False
    try:
        owner = UUID(selected)
    except ValueError:
        return False
    return bool(owner.int and str(owner) != db.PLATFORM_TENANT_ID and str(owner) == str(tenant_id))


def retired_ids(tenant_id: str) -> frozenset[str]:
    """Exclude only explicitly reviewed copies. Never infer ownership by title."""
    if not enabled(tenant_id):
        return frozenset()
    return frozenset(x.strip() for x in settings.product_knowledge_retired_ids.split(",") if x.strip())


def _source(identity, title, content):
    return {"source": "BLAM8 · " + title, "content": content, "product_id": identity,
            "product_version": platform_content.digest([identity, title, content])}


def _facts(identity):
    if identity == "facts.pricing":
        return _source(identity, "Plans and pricing", plans.pricing_blurb())
    if identity == "facts.overview":
        return _source(identity, "How it works", platform_facts.overview(chat=False))
    if identity == "facts.signup":
        return _source(identity, "Sign-up and inbox access", platform_facts._signup_availability())


def _article(row):
    return _source(row["id"], row["title"], "\n\n".join(row["paragraphs"]))


def search(query, drafting):
    """Keep pricing and the overview in one-pass drafts, even on a short follow-up.
    Use only public content, never chat tools, account evidence or ticket actions.
    """
    rows = []
    commercial = re.search(
        r"\b(price[sd]?|pricing|costs?|plans?|much|free|trial|starter|pro|subscription|fees?|allowance|tiers?)\b",
        query, re.I)
    if commercial or drafting:
        price = _facts("facts.pricing")
        if not commercial:
            price["_context"] = True
        rows.append(price)
    if re.search(r"\b(gmail|google|invite|invitation|sign[ -]?up|register)\b", query, re.I):
        rows.append(_facts("facts.signup"))

    articles = platform_content.articles()
    # Public help aliases can contain a verbatim copy of a guide.
    seen = set()
    for item in platform_content.relevant(query, {"articles": articles}, limit=len(articles), matches_only=True):
        text = tuple(item["paragraphs"])
        if text not in seen:
            seen.add(text)
            rows.append(_article(item))
        if len(seen) == 6:
            break
    if drafting:
        rows.append({**_facts("facts.overview"), "_context": True})
    elif not rows and re.search(r"\bblam8\b", query, re.I):
        rows.append(_facts("facts.overview"))
    return rows


def resolve_sources(tenant_id, stored):
    """Never show a changed release as the evidence for an earlier draft."""
    wanted = {s["product_id"]: s.get("product_version") for s in stored if s.get("product_id")}
    if not wanted or not enabled(tenant_id):
        return {}
    articles = {r["id"]: r for r in platform_content.articles()}
    live = {}
    for identity, version in wanted.items():
        row = _article(articles[identity]) if identity in articles else _facts(identity)
        if row and row["product_version"] == version:
            live[identity] = row
    return live
