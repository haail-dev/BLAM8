"""Record discovery through the normal Concierge dispatcher and PostgREST SDK."""
import asyncio

import httpx
import pytest
from postgrest import SyncPostgrestClient

from app import concierge_data as tools, people


def staff(**scopes):
    return people.member({"user_id": "s", "role": "staff", "active": True,
                          "scopes": {"pages": ["crm"], "can": [], **scopes}})


def call(client=None, member=None, full=True, **args):
    return asyncio.run(tools.execute("business", client, "search_records", args,
                                     full_qa=full, member=member))


def test_catalogue_and_dispatch_apply_same_permissions():
    for member, full, refusal in [(None, False, tools.LOCKED),
                                  (staff(pages=[]), True, tools.CLOSED_DOOR),
                                  (staff(does=["assigned"]), True, tools.NOT_THEIRS)]:
        assert "search_records" not in {t["name"] for t in tools.tools_for(full, member)}
        assert call(member=member, full=full, query="Example") == refusal
    assert "search_records" in {t["name"] for t in tools.tools_for(True, staff())}


@pytest.mark.parametrize("args", [{}, {"query": " "}, {"query": "*many*"}, {"query": "a"*101},
                                  {"query": "known", "tenant_id": "elsewhere"}])
def test_invalid_input_never_broadens_search(args):
    assert "error" in call(**args)


@pytest.fixture
def api():
    tables, requests, totals = {}, [], {}

    def respond(request):
        table = request.url.path.split("/")[-1]
        params = dict(request.url.params)
        assert request.method == "GET" and params["tenant_id"] == "eq.business"
        requests.append((table, params))
        rows = tables.get(table, [])
        if rows is None:
            return httpx.Response(503, json={"message": "unavailable"})
        total = totals.get(table, len(rows))
        span = f"0-{len(rows)-1}" if rows else "*"
        return httpx.Response(200, json=rows, headers={"content-range": f"{span}/{total}"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        yield SyncPostgrestClient("https://offline.invalid", http_client=http), tables, requests, totals


@pytest.mark.parametrize("kind,key,value", [
    ("Property", "address", "17 Example Square"),
    ("Session", "venue", "Oak Hall"),
    ("Equipment", "serial", "AB-124"),
])
def test_reverse_lookup_preserves_ids_and_filters_before_matching(api, kind, key, value):
    client, tables, requests, _ = api
    tables["requirement_groups"] = [{"id": "g", "label": kind, "fields": [
        {"key": key, "label": "Lookup"}, {"key": "private", "label": "Access code"}]}]
    linked = {"id": "c", "name": "Alex", "email": "alex@example.test"}
    tables["requirement_instances"] = [{"id": "r", "name": "Another name", "contact": linked, "f0": value}]
    out = call(client, staff(), query=value.lower(), record_type=kind.upper())
    assert out["result"] == "one_match" and out["complete"]
    hit, = out["records"]
    assert hit["record_type"] == kind and hit["source"] == "requirement_instances"
    assert hit["instance_id"] == "r" and hit["group_id"] == "g"
    assert "deal_id" not in hit and "id" not in hit
    assert hit["linked_contact"] == {"contact_id": "c", "name": "Alex", "email": "alex@example.test"}
    assert hit["matched_fields"] == ["Lookup"] and hit["exact_value"]
    _, params = requests[-1]
    assert params["group_id"] == "eq.g" and params["archived_at"] == "is.null"
    assert params["contact.tenant_id"] == "eq.business"
    assert f"data->>{key}.ilike" in params["or"] and "private" not in str(params)
    call(client, query=value)
    assert "data->>private.ilike" in requests[-1][1]["or"]


def test_ambiguous_incomplete_and_unavailable_are_distinct(api):
    client, tables, _, totals = api
    assert call(client, query="Alex")["result"] == "no_matches"
    assert call(client, query="Alex", record_type="Unknown")["result"] == "incomplete"
    tables["crm_contacts"] = [{"id": str(i), "name": "Alex"} for i in range(2)]
    assert call(client, query="Alex")["result"] == "multiple_matches"
    totals["crm_contacts"] = 51
    out = call(client, query="Alex")
    assert out["result"] == "incomplete" and not out["complete"]
    tables["requirement_groups"] = None
    assert call(client, query="Alex")["error"] == "lookup_failed"


def test_work_fields_are_scoped_and_hidden_values_never_participate(api):
    client, tables, requests, _ = api
    tables["crm_field_definitions"] = [
        {"entity": "deal", "key": "tag", "label": "Reference"},
        {"entity": "deal", "key": "hidden", "staff_can_see": False},
        {"entity": "contact", "key": "other"}]
    tables["crm_deals"] = [{"id": "w", "title": "Service", "status": "won", "f0": "AB_50%"}]
    out = call(client, staff(), query="AB_50%", record_type="work")
    assert out["records"][0]["matched_fields"] == ["Reference"]
    assert out["records"][0]["status"] == "won"
    assert out["records"][0]["deal_id"] == "w"
    assert "AB_50%" not in str(out)
    table, params = requests[-1]
    assert table == "crm_deals" and "custom_data->>tag" in params["or"]
    assert "hidden" not in str(params) and "other" not in str(params)
    assert r'AB\\_50\\%' in params["or"]
