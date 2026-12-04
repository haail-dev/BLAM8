"""Read-only discovery of CRM identities by visible, configured field values."""
import re

from app import crm_visibility, db

MAX_GROUPS = 12
MAX_FIELDS = 20
MAX_RESULTS = 20
_ID = {"crm_contacts": "contact_id", "crm_companies": "company_id",
       "crm_deals": "deal_id", "requirement_instances": "instance_id"}
# Each source is filtered before paging. An embedded contact is a recorded link,
# never a role assignment or an instruction to address correspondence to them.
_BASE = (
    ("contact", "crm_contacts", ("name", "email", "phone", "reference_code")),
    ("company", "crm_companies", ("name", "domain")),
    ("work", "crm_deals", ("title",)),
)


def _pattern(query):
    literal = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return '"%' + literal.replace("\\", "\\\\").replace('"', '\\"') + '%"'


def _sources(client, tenant, kind, member, issues):
    defs = (client.table("crm_field_definitions")
            .select("entity,key,label,extraction_hint,staff_can_see", count="exact")
            .eq("tenant_id", tenant).order("id").limit(250).execute())
    groups = (client.table("requirement_groups").select("id,label,fields", count="exact")
              .eq("tenant_id", tenant).order("id").limit(100).execute())
    if any(r.count != len(r.data) for r in (defs, groups)):
        issues.add("configuration_truncated")
    for name, table, columns in _BASE:
        if not kind or kind == name:
            entity = "deal" if name == "work" else name
            fields = [d for d in defs.data if d["entity"] == entity]
            yield name, table, columns, None, crm_visibility.visible_defs(fields, member)
    matching = [g for g in groups.data if not kind or kind == g["label"].casefold()]
    if len(matching) > MAX_GROUPS:
        issues.add("narrow_record_type")
    for group in matching[:MAX_GROUPS]:
        yield (group["label"], "requirement_instances", ("name",), group["id"],
               crm_visibility.visible_group_fields(group, member))


def _lookup(client, tenant, query, source, issues):
    kind, table, columns, group_id, fields = source
    paths = {col: (col, col) for col in columns}
    data = "data" if group_id else "custom_data"
    for i, field in enumerate(fields):
        key = field.get("key") or ""
        if key.startswith("_"):
            continue
        if i >= MAX_FIELDS or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,62}", key):
            issues.add("some_fields_not_searched")
            continue
        paths[f"f{i}"] = (f"{data}->>{key}", field.get("label") or key)
    select = ["id"] + [k if k == path else f"{k}:{path}" for k, (path, _) in paths.items()]
    linked = table in ("requirement_instances", "crm_deals")
    if linked:
        select.append("contact:crm_contacts(id,name,email)")
    if table == "crm_deals":
        select.append("status")
    pattern = _pattern(query)
    filters = ",".join(f"{path}.ilike.{pattern}" for path, _ in paths.values())
    request = client.table(table).select(",".join(select), count="exact").eq("tenant_id", tenant)
    if linked:
        request = request.eq("contact.tenant_id", tenant)
    if group_id:
        request = request.eq("group_id", group_id).is_("archived_at", "null")
    response = request.or_(filters).order("id").limit(MAX_RESULTS).execute()
    if response.count != len(response.data):
        issues.add("narrow_query")
    for row in response.data:
        matches = []
        exact = False
        for alias, (_, label) in paths.items():
            value = str(row.get(alias) or "").casefold()
            if query.casefold() in value:
                matches.append(label)
                exact |= query.casefold() == value
        # Return identifiers and matched labels only. Never copy arbitrary
        # field contents into the model's context during discovery.
        hit = {"record_type": kind, _ID[table]: row["id"], "source": table,
               "name": (row.get(columns[0]) or "")[:160], "matched_fields": matches,
               "exact_value": exact}
        if group_id:
            hit["group_id"] = group_id
            hit["lookup_note"] = (
                "This is a linked record. Its instance_id cannot identify a deal. "
                "Read the linked contact by email for details. For related work, search "
                "titles by the record name too. Work can have a different primary contact.")
        if table == "crm_contacts":
            hit["email"] = row.get("email")
        if linked:
            contact = row.get("contact")
            hit["linked_contact"] = ({"contact_id": contact["id"], "name": contact.get("name"),
                                      "email": contact.get("email")} if contact else None)
        if table == "crm_deals":
            hit["status"] = row.get("status")
        yield hit


def search_records(tenant_id, client, args, member=None):
    """The dispatcher enforces the CRM tier, door and whole-book scope."""
    query = args.get("query")
    kind = args.get("record_type")
    if kind is None:
        kind = ""
    if (not isinstance(query, str) or not 2 <= len(query.strip()) <= 100
            or "*" in query or not isinstance(kind, str) or len(kind) > 100
            or set(args) - {"query", "record_type"}):
        return {"error": "Use 2 to 100 literal characters without * and an optional record type."}
    client = client or db.db()
    issues = set()
    sources = list(_sources(client, tenant_id, kind.strip().casefold(), member, issues))
    if not sources:
        issues.add("unknown_record_type")
    hits = [hit for source in sources for hit in _lookup(client, tenant_id, query.strip(), source, issues)]
    hits.sort(key=lambda r: (not r["exact_value"], r["record_type"], r[_ID[r["source"]]]))
    if len(hits) > MAX_RESULTS:
        issues.add("narrow_query")
    result = ("incomplete" if issues else "multiple_matches" if len(hits) > 1
              else "one_match" if hits else "no_matches")
    return {"result": result, "complete": not issues, "limits": sorted(issues),
            "records": hits[:MAX_RESULTS], "searched_types": [s[0] for s in sources]}
