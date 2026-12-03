"""Bounded CRM work evidence; identity and recorded facts never imply consent."""
from datetime import datetime, timedelta, timezone
import json
from uuid import UUID

from app import crm_visibility, db

_TEXT = ("query", "contact", "company", "stage")
_IDS = ("deal_id", "contact_id", "company_id")
_ALLOWED = {*_TEXT, *_IDS, "status", "stale_after_days", "limit", "offset", "tenant_id"}


def _arguments(args):
    """Reject malformed filters rather than silently broadening a lookup."""
    if not isinstance(args, dict) or set(args) - _ALLOWED:
        raise ValueError("Use only the advertised work filters; references have no dedicated field.")
    out = {}
    for key in _TEXT + _IDS:
        value = args.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str) or len(value) > 200 or "*" in value:
            raise ValueError(f"{key} must be text of at most 200 characters, without wildcard syntax.")
        value = " ".join(value.split())
        if not value:
            continue
        if key in _IDS:
            try:
                value = str(UUID(value))
            except ValueError:
                raise ValueError(f"{key} must be a work/contact/company UUID from a record.") from None
        out[key] = value
    status = args.get("status") or ("all" if out.get("deal_id") else "open")
    if not isinstance(status, str) or status.strip().lower() not in ("open", "won", "lost", "dormant", "all"):
        raise ValueError("status must be open, won, lost, dormant or all.")
    out["status"] = status.strip().lower()
    for key, default, maximum in (("limit", 20, 50), ("offset", 0, 1000000), ("stale_after_days", 0, 36500)):
        value = args.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{key} must be a non-negative integer.")
        out[key] = min(value, maximum)
    out["limit"] = max(1, out["limit"])
    if out.get("deal_id"):
        if out["offset"]:
            raise ValueError("An exact work ID cannot use a page offset.")
        out["limit"] = 1
    return out


def _summary(row, now):
    contact, company, stage = (row.get(k) or {} for k in ("crm_contacts", "crm_companies", "crm_stages"))
    last = row.get("updated_at") or row.get("opened_at") or row.get("created_at")
    days = None
    if last:
        try:
            days = (now - datetime.fromisoformat(str(last).replace("Z", "+00:00"))).days
        except (ValueError, TypeError):
            pass
    result = {"deal_id": row.get("id"), "title": row.get("title"), "stage": stage.get("name"),
            "stage_id": stage.get("id"), "stage_type": stage.get("stage_type"), "status": row.get("status"),
            "value": row.get("value_estimate"), "currency": row.get("currency"),
            "contact_id": contact.get("id"), "contact_name": contact.get("name"), "contact_email": contact.get("email"),
            "company": company.get("name"), "company_id": company.get("id"),
            "opened": row.get("opened_at"), "closed": row.get("closed_at"), "updated": row.get("updated_at"),
            "days_since_activity": days}
    result["text_truncated"] = False
    for key, cap in (("title", 400), ("stage", 400), ("contact_name", 200),
                     ("contact_email", 254), ("company", 200)):
        if isinstance(result[key], str) and len(result[key]) > cap:
            result[key] = result[key][:cap]
            result["text_truncated"] = True
    return result


def _details(tenant_id, client, row, member):
    definitions = db.crm_list_field_definitions(tenant_id, entity="deal", client=client)
    values = row.get("custom_data") or {}
    fields, omitted = [], False
    for definition in definitions or []:
        key = definition.get("key")
        if not key or str(key).startswith("_") or key not in values or not crm_visibility.can_see_field(member, definition):
            continue
        if len(fields) == 20:
            omitted = True
            break
        value = values[key]
        text = json.dumps(value, ensure_ascii=False)
        truncated = len(text) > 500
        fields.append({"key": str(key)[:100], "label": str(definition.get("label") or "")[:200],
                       "value": text[:500] if truncated else value, "truncated": truncated})
    activities = db.crm_activities_for_deal(row["id"], tenant_id, limit=11, client=client)
    # These existing detail readers have no total count. Absence of an overflow
    # row cannot prove completeness when the API itself may cap the response.
    return {"recorded_fields": fields, "fields_bounded": True, "more_visible_fields": True if omitted else None,
            "activities": [{"activity_id": a.get("id"), "type": a.get("activity_type"),
                            "source_id": a.get("source_id"), "contact_id": a.get("contact_id"),
                            "occurred_at": a.get("occurred_at"), "direction": a.get("direction"),
                            "subject": str(a.get("subject") or "")[:200],
                            "summary": str(a.get("summary") or "")[:400],
                            "truncated": len(str(a.get("subject") or "")) > 200 or len(str(a.get("summary") or "")) > 400}
                           for a in activities[:10]],
            "activities_bounded": True, "more_activities": True if len(activities) > 10 else None}


def lookup(tenant_id, client, args, member=None):
    """Search or inspect one work ID through the same existing CRM access gate."""
    try:
        filters = _arguments(args)
    except ValueError as exc:
        return {"error": "invalid_arguments", "message": str(exc)}
    now = datetime.now(timezone.utc)
    stale = filters.pop("stale_after_days")
    if stale:
        filters["inactive_before"] = (now - timedelta(days=stale)).isoformat()
    rows, total = db.crm_search_deals(tenant_id, client=client, **filters)
    limit, offset = filters["limit"], filters["offset"]
    out = [_summary(row, now) for row in rows[:limit]]
    has_more = offset + len(out) < total if total is not None else None
    if filters.get("deal_id") and rows:
        out[0].update(_details(tenant_id, client, rows[0], member))
    return {"deals": out, "count": len(out), "total_matches": total,
            "result": "no_matches" if total == 0 else "multiple_matches" if total is not None and total > 1 else "matches" if out else "incomplete",
            "limit": limit, "offset": offset, "has_more": has_more,
            "next_offset": offset + len(out) if has_more and out else None,
            "complete": total is not None and offset == 0 and len(out) == total,
            "scope": {"status": filters["status"], "primary_contact_does_not_select_recipient": True,
                      "activity_age_basis": "work updated/opened/created timestamp"}}
