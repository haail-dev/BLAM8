"""Read-only booking evidence. A missing read is never a missing answer."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json

from app import booking_policy, db, intake, intake_memory, requirement_groups, slotgrid


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def span(booking, cfg):
    day = date.fromisoformat(booking["booking_date"])
    block = booking.get("start_block")
    if block is None:
        opening = slotgrid.hours_for_day(cfg, day)[0]
        if not opening:
            raise ValueError("No diary start")
        clock = time.fromisoformat(opening)
    else:
        clock = slotgrid.time_at(block)
    local = datetime.combine(day, clock, booking_policy.business_timezone(cfg))
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise ValueError("Ambiguous booking time")
    end = local + timedelta(minutes=slotgrid.minutes_for_blocks(booking.get("length_blocks") or 0))
    return local.astimezone(timezone.utc), end.date()


def evaluate(booking, cfg, contact, definitions, groups, subjects, docs):
    start, until = span(booking, cfg)
    details = booking.get("details") or {}
    service = details.get("Service") or details.get("service")
    if not service and intake.stay_mode(cfg):
        service = intake.STAYS_SCOPE
    fields = intake.clean_fields(cfg.get("intake_fields"))
    if not service and any(f.get("services") for f in fields):
        raise ValueError("Unknown service scope")
    fields = [f for f in fields if intake.applies(f, service)]
    details = intake.satisfy_from_sender(fields, details, booking.get("contact"))
    details, _, _ = intake_memory.prefill_from_record(fields, details, contact, definitions, on=until)
    missing = intake.missing_required(fields, details, service)
    required = intake.required_labels(fields, service)
    review = []
    linked = [d for d in docs if d.get("booking_id") == booking["id"]]
    for f in fields:
        label = f["label"]
        if not f.get("doc") or label not in required:
            continue
        # A file name alone is not verified evidence. A matching stored file
        # and the booking's recorded answer together prove receipt only.
        value = next((v for k, v in details.items() if intake._norm(k) == intake._norm(label)), None)
        if label in missing and not linked:
            continue
        if label in missing or not any(d.get("filename") and d["filename"] == value for d in linked):
            review.append(label)
            if label in missing:
                missing.remove(label)
    by_group = {g["id"]: g for g in groups}
    if groups and not subjects:
        review.append("Booking subject")
    for subject in subjects:
        if (not subject or subject.get("archived_at") or not contact
                or subject["contact_id"] != contact["id"] or subject["tenant_id"] != booking["tenant_id"]):
            raise ValueError("Unverified subject")
        group = by_group[subject["group_id"]]
        files = [d for d in docs if d.get("instance_id") == subject["id"]]
        keys = {k for d in files for k in d.get("requirement_keys") or []}
        for field in group["fields"]:
            if not (field.get("required") or field.get("gate")):
                continue
            label = f"{subject['name']} · {field['label']}"
            required.append(label)
            if requirement_groups.missing_for({"fields": [field]}, subject["data"],
                                              booking["booking_date"], keys, until=until):
                needs_review = (field.get("set_by") == "owner" or field.get("ladder")
                                or (field.get("proof") and any(not d.get("requirement_keys") for d in files)))
                (review if needs_review else missing).append(label)
    result = "review" if review else "missing" if missing else "complete" if required else "empty"
    scope = digest([service, fields, sorted((g["id"], g["fields"]) for g in groups),
                    sorted(s["id"] for s in subjects)])
    return dict(result=result, missing=missing, review=review, start=start.isoformat(), scope=scope,
                fingerprint=digest([scope, booking["id"], start, until, required, missing, review,
                                    sorted(d["id"] for d in docs)]))


def read(booking):
    tid, address = booking["tenant_id"], (booking.get("contact") or "").strip().lower()
    cfg = db.get_scheduling_config(tid)
    if not cfg or "intake_fields" not in cfg:
        raise ValueError("Unavailable checklist")
    contact = db.crm_contact_by_email(tid, address) if address else None
    definitions = (db.crm_list_field_definitions(tid, entity="contact")
                   if contact and intake.remembered(cfg["intake_fields"]) else [])
    groups = db.list_requirement_groups(tid, strict=True)
    subjects = []
    if groups:
        links = (db.db().table("booking_subjects")
                 .select("requirement_instances(id,tenant_id,group_id,contact_id,name,data,archived_at)")
                 .eq("tenant_id", tid).eq("booking_id", booking["id"]).limit(101).execute().data)
        if len(links) > 100:
            raise ValueError("Incomplete subject list")
        subjects = [s["requirement_instances"] for s in links]
    docs = db.list_documents(tid, booking_id=booking["id"], strict=True)
    if contact and groups:
        docs += db.list_documents(tid, contact_id=contact["id"], strict=True)
    if len(docs) >= 100:
        raise ValueError("Review document history")
    return evaluate(booking, cfg, contact, definitions, groups, subjects, docs)
