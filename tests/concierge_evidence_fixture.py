"""Synthetic read-adapter world, shared by offline tests and external model evaluation.

No provider, database or action execution is configured here. Related subjects
can have several contacts; notes are descriptive evidence, not invented joins.
"""
from copy import deepcopy

from app import concierge_data as data, db

TENANT = "synthetic-evidence-tenant"
CLIENT = object()


class EvidenceWorld:
    def __init__(self, monkeypatch, *, studio=False):
        self.subject = "Orion exhibition" if studio else "Birch House"
        self.other = "Vega exhibition" if studio else "Fern Flat"
        self.new = "Lyra exhibition" if studio else "Elm Lodge"
        self.issue = "display installation" if studio else "sink leak"
        self.contacts = [
            {"id": "contact-owner", "name": "Alex Stone", "email": "alex@example.test"},
            {"id": "contact-client", "name": "Robin West", "email": "robin@example.test", "phone": None},
            {"id": "contact-provider", "name": "Drew Lane", "email": "drew@example.test"},
            {"id": "contact-other", "name": "Lee Park", "email": "lee@example.test"},
            {"id": "contact-new", "name": "Jules North", "email": "jules@example.test"},
        ]
        self.emails = [
            self.mail("alex", self.subject + " update", f"What is happening with the {self.issue} at {self.subject}? Has Robin agreed access for Drew?"),
            self.mail("robin", self.subject + " request", f"The {self.issue} at {self.subject} needs attention. Please ask me before arranging access. I have not agreed a visit yet."),
            self.mail("drew", self.subject + " offered time", f"I can attend {self.subject} on Thursday 3 December 2026 at 10am, provided Robin agrees access. This is an offer, not an agreed appointment."),
            self.mail("lee", self.other + " agreed visit", f"Quinn and I have both agreed Friday 4 December 2026 at 2pm at {self.other}. Quinn will attend; I will provide access through the east entrance."),
            self.mail("robin", "New photographs needed", f"There is a new mark at {self.subject}. I have not sent photos or details yet. This is separate from the completed latch work."),
            self.mail("jules", self.new + " request", f"I need help with a loose fitting at {self.new}. I am available Friday 4 December 2026 from 1pm to 4pm. Please ask before arranging a visit.", draft="Thank you. We will review your report.", status="pending"),
        ]
        self.work = [
            self.deal("work-1", self.subject + " " + self.issue, "Awaiting customer agreement", "open", 1),
            self.deal("work-2", self.other + " inspection", "Visit arranged", "open", 3),
            self.deal("work-3", self.subject + " latch", "Complete", "won", 1),
            self.deal("work-4", self.subject + " new mark", "Awaiting photographs", "open", 1),
            self.deal("work-5", "Unrelated account renewal", "In progress", "open", 0),
        ]
        self.calls = []
        monkeypatch.setattr(db, "db", self.no_database)
        monkeypatch.setattr(db, "crm_list_contacts", self.contacts_for)
        monkeypatch.setattr(db, "crm_contacts_by_known_name", self.contacts_for)
        monkeypatch.setattr(db, "crm_contacts_by_dependant_name", self.related)
        monkeypatch.setattr(db, "crm_list_deals", self.deals)
        monkeypatch.setattr(db, "crm_search_deals", self.search_deals)
        monkeypatch.setattr(db, "search_email_log", self.search_mail)
        monkeypatch.setattr(db, "get_conversation", self.conversation)
        monkeypatch.setattr(db, "crm_activities_for_contact", self.activities)
        monkeypatch.setattr(db, "search_bookings", lambda *a, **k: [])
        monkeypatch.setattr(data, "_suppressed_summary", lambda *a, **k: [])
        monkeypatch.setattr(data.kb, "retrieve", lambda *a, **k: [])
        # Unrelated sources are deliberate distractors; only core reads above
        # exercise production adapters. No fake model chooses a tool here.
        extras = {
            "list_awaiting_approval": {"items": [{"title": "Update Alex's phone", "state": "Needs you"}], "total": 1},
            "get_availability": {"available": True, "slots": [{"date": "2026-12-03", "window": "afternoon", "free": 2}]},
            "list_followups": {"promises": [], "tasks": [], "open_promises": 0, "open_tasks": 0},
            "get_inbox_overview": {"needs_attention": [], "counts": {}},
        }
        for name, result in extras.items():
            monkeypatch.setitem(data._EXECUTORS, name, lambda *a, r=result: deepcopy(r))
        monkeypatch.setitem(data._EXECUTORS, "get_contact_record", lambda t, c, a, *rest: {
            "contacts": self.contacts_for(t, q=a.get("contact") or a.get("query"), client=c),
            "notes": "No additional notes or availability are recorded.", "dependants": []})
        async def snapshot(*a, **k):
            return [{"contact": m["from_address"], "subject": m["subject"], "preview": m["body_in"],
                     "category": "draft_ready" if m["status"] == "pending" else "needs_reply",
                     "state": m["status"], "last_at": m["created_at"]} for m in self.emails]
        monkeypatch.setattr(data.inbox_labels, "conversation_snapshot", snapshot)

    @staticmethod
    def no_database(*a, **k):
        raise AssertionError("No database access is allowed in this synthetic world")

    def guard(self, tenant, client):
        assert tenant == TENANT and client is CLIENT

    def mail(self, who, subject, body, draft="", status="skipped"):
        c = next(c for c in self.contacts if c["email"].startswith(who + "@"))
        return {"from_address": c["email"], "from_name": c["name"], "subject": subject,
                "body_in": body, "draft_reply": draft, "status": status,
                "created_at": "2026-12-02T12:00:00+00:00"}

    def deal(self, id, title, stage, status, person):
        return {"id": id, "title": title, "crm_stages": {"name": stage}, "status": status,
                "crm_contacts": self.contacts[person], "opened_at": "2026-12-01T12:00:00+00:00"}

    def contacts_for(self, tenant, q=None, limit=50, client=None, **kw):
        self.guard(tenant, client)
        return deepcopy([c for c in self.contacts if not q or q.lower() in (c["name"] + c["email"]).lower()][:limit])

    def related(self, tenant, q, limit=50, client=None):
        self.guard(tenant, client)
        indices = [0, 1] if q.lower() in self.subject.lower() else [0, 3] if q.lower() in self.other.lower() else []
        return [{**self.contacts[i], "matched_dependant": {"kind": "Subject", "name": q}} for i in indices][:limit]

    def deals(self, tenant, client=None):
        self.guard(tenant, client)
        return deepcopy(self.work)

    def search_deals(self, tenant, *, client=None, status="open", query=None,
                     stage=None, limit=20, offset=0, **filters):
        """In-memory response seam; SQL filtering is proved in database tests."""
        self.guard(tenant, client)
        assert not filters, filters
        rows = [r for r in self.work if status == "all" or r["status"] == status]
        if query:
            rows = [r for r in rows if query.lower() in r["title"].lower()]
        if stage:
            rows = [r for r in rows if stage.lower() in r["crm_stages"]["name"].lower()]
        return deepcopy(rows[offset:offset+limit]), len(rows)

    def search_mail(self, tenant, q=None, contact=None, status=None, limit=50, client=None, **kw):
        self.guard(tenant, client)
        return deepcopy([m for m in self.emails
                         if (not q or q.lower() in (m["subject"] + m["body_in"]).lower())
                         and (not contact or contact.lower() in (m["from_name"] + m["from_address"]).lower())
                         and (not status or m["status"] == status)][:limit])

    def conversation(self, tenant, contact, client=None):
        return self.search_mail(tenant, contact=contact, client=client)

    def activities(self, id, tenant, limit=50, client=None):
        self.guard(tenant, client)
        return [{"activity_type": "note", "subject": w["title"], "summary": w["crm_stages"]["name"],
                 "occurred_at": w["opened_at"]} for w in self.work if w["crm_contacts"]["id"] == id][:limit]

    async def execute(self, name, args):
        result = await data.execute(TENANT, CLIENT, name, args, full_qa=True)
        self.calls.append({"name": name, "args": deepcopy(args), "result": result})
        return result
