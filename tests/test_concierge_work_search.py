"""Supported work lookup and scripted transport, never real-model selection proof."""
import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace as NS

import httpx
from postgrest import SyncPostgrestClient
import pytest

from app import concierge, concierge_data as data, concierge_work as work, db

TENANT = "00000000-0000-0000-0000-000000000001"
WORK = "00000000-0000-0000-0000-000000000002"
CONTACT = "00000000-0000-0000-0000-000000000003"
COMPANY = "00000000-0000-0000-0000-000000000004"


def execute(args, client=None, **kwargs):
    return asyncio.run(data.execute(TENANT, client, "list_deals", args, full_qa=True, **kwargs))


def row(**extra):
    return {"id": WORK, "title": "Harbour catalogue", "status": "open",
            "crm_stages": {"id": "stage", "name": "Awaiting revised vector logo"},
            "crm_contacts": {"id": CONTACT, "name": "Nico", "email": "nico@example.test"},
            "crm_companies": {"id": COMPANY, "name": "Studio group"}, **extra}


def test_real_sdk_filters_before_bounded_range_and_quotes_logic_values():
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=[row()], headers={"content-range": "0-0/1"})
    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        client = SyncPostgrestClient("https://offline.invalid", http_client=http)
        result = execute({"query": "  Harbour   catalogue ", "contact": 'Nico, (A) "quoted"',
                          "stage": "Awaiting", "company": "Studio", "status": "ALL", "limit": 500}, client)
    assert result["count"] == 1 and result["complete"]
    request, = requests
    assert request.method == "GET" and request.headers["prefer"] == "count=exact"
    p = request.url.params
    assert p["title"] == "ilike.%Harbour%catalogue%" and "status" not in p
    assert p["tenant_id"] == "eq." + TENANT
    assert p["limit"] == "50" and p["offset"] == "0"
    assert p["order"] == "status.asc,opened_at.desc,id.asc"
    assert "crm_stages!inner" in p["select"] and "custom_data" not in p["select"]
    assert p["crm_contacts.or"] == '(name.ilike."%Nico,%(A)%\\"quoted\\"%",email.ilike."%Nico,%(A)%\\"quoted\\"%")'
    for relation in ("crm_contacts", "crm_companies", "crm_stages"):
        assert p[relation+".tenant_id"] == "eq."+TENANT


@pytest.mark.parametrize("args", [{"status":"cancelled"}, {"reference":"JOB-1"}, {"deal_id":"not-an-id"},
    {"limit":True}, {"offset":-1}, {"query":"*"}, {"query":{}}, {"stale_after_days":"many"}])
def test_invalid_filters_do_not_read(monkeypatch, args):
    monkeypatch.setattr(db, "crm_search_deals", lambda *a, **k: pytest.fail("invalid filter read"))
    assert execute(args)["error"] == "invalid_arguments"


def test_empty_failure_and_partial_pages_are_distinct(monkeypatch):
    monkeypatch.setattr(db, "crm_search_deals", lambda *a, **k: ([], 0))
    empty = execute({"query":"absent"})
    assert empty["result"] == "no_matches" and empty["complete"]
    monkeypatch.setattr(db, "crm_search_deals", lambda *a, **k: ([row()], 80))
    partial = execute({"limit":20})  # a server cap below the requested size
    assert partial["result"] == "multiple_matches" and partial["has_more"]
    assert partial["next_offset"] == 1 and not partial["complete"]
    monkeypatch.setattr(db, "crm_search_deals", lambda *a, **k: ([], None))
    assert execute({})["result"] == "incomplete"
    def fail(*a, **k): raise RuntimeError("synthetic database failure")
    monkeypatch.setattr(db, "crm_search_deals", fail)
    assert execute({})["error"] == "lookup_failed"


def test_exact_detail_preserves_field_permission_and_explicit_links(monkeypatch):
    seen=[]
    def search(t, *, client, **filters):
        assert t == TENANT and filters["deal_id"] == WORK and filters["status"] == "all"
        seen.append(filters)
        return [row(custom_data={"blocker":"Awaiting access agreement", "gate_code":"private", "_internal":"hidden", "undefined":"hidden"})], 1
    monkeypatch.setattr(db,"crm_search_deals",search)
    monkeypatch.setattr(db,"crm_list_field_definitions",lambda *a,**k:[
        {"key":"blocker","label":"Outstanding requirement"},
        {"key":"gate_code","label":"Gate code","staff_can_see_set":True,"staff_can_see":False}])
    monkeypatch.setattr(db,"crm_activities_for_deal",lambda *a,**k:[
        {"id":"activity", "activity_type":"email", "source_id":"synthetic-message", "contact_id":CONTACT, "summary":"Resident has not agreed access"}])
    staff={"role":"staff","scopes":{"pages":["crm"]}}
    result = execute({"deal_id":WORK,"tenant_id":"untrusted"},member=staff)
    assert "error" not in result, result
    detail, = result["deals"]
    assert [f["key"] for f in detail["recorded_fields"]] == ["blocker"]
    assert detail["activities"][0]["source_id"] == "synthetic-message"
    assert detail["more_activities"] is None and detail["more_visible_fields"] is None
    assert detail["contact_id"] == CONTACT and result["scope"]["primary_contact_does_not_select_recipient"]
    assert len(seen)==1


def test_exact_detail_reports_observed_overflow_without_claiming_completeness(monkeypatch):
    monkeypatch.setattr(db,"crm_search_deals",lambda *a,**k:([row(custom_data={str(i):"value" for i in range(21)})],1))
    monkeypatch.setattr(db,"crm_list_field_definitions",lambda *a,**k:[{"key":str(i)} for i in range(21)])
    monkeypatch.setattr(db,"crm_activities_for_deal",lambda *a,**k:[{"id":str(i)} for i in range(11)])
    detail=execute({"deal_id":WORK})["deals"][0]
    assert len(detail["recorded_fields"])==20 and detail["more_visible_fields"] is True
    assert len(detail["activities"])==10 and detail["more_activities"] is True


def test_existing_access_gates_apply_before_search_or_exact_detail(monkeypatch):
    monkeypatch.setattr(db,"crm_search_deals",lambda *a,**k:pytest.fail("restricted read"))
    for args in ({}, {"deal_id":WORK}):
        assert asyncio.run(data.execute(TENANT,None,"list_deals",args,full_qa=False))["locked"]
        assert execute(args,member={"role":"staff","permissions":{}})["error"]=="not_your_door"
        # Contact narrowing is enforced on the whole-book lookup even for exact IDs.
        from app import crm_visibility
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(crm_visibility,"narrows_contacts",lambda member:True)
            member={"role":"manager"}
            assert execute(args,member=member)["error"]=="not_your_customer"
            assert "list_deals" not in {t["name"] for t in data.tools_for(True,member)}


def test_scripted_lookup_reaches_next_model_round_with_distinct_identities(monkeypatch):
    requests=[]
    monkeypatch.setattr(db,"crm_search_deals",lambda *a,**k:([row()],1))
    monkeypatch.setattr(db,"crm_list_field_definitions",lambda *a,**k:[])
    monkeypatch.setattr(db,"crm_activities_for_deal",lambda *a,**k:[])
    usage=NS(input_tokens=0,output_tokens=0,cache_read_input_tokens=0,cache_creation_input_tokens=0)
    async def model(**kwargs):
        requests.append(deepcopy({k:v for k,v in kwargs.items() if k!="client"}))
        block=(NS(type="tool_use",id="work",name="list_deals",input={"query":"Harbour catalogue"}) if len(requests)==1 else
               NS(type="tool_use",id="answer",name="answer",input={"reply":"Retrieved work evidence.","action":{"kind":"","fields":"{}"}}))
        return NS(content=[block],usage=usage,model="scripted",stop_reason="tool_use")
    monkeypatch.setattr(concierge,"client",lambda:object())
    monkeypatch.setattr(concierge.llm,"create",model)
    async def run():
        async def read(name,args):return await data.execute(TENANT,None,name,args,full_qa=True)
        return await concierge.answer_business("Please write back to Mara about where the Harbour catalogue has got to.",[],
            tools=data.tools_for(True),tool_executor=read,full_qa=True)
    assert asyncio.run(run()).action is None
    evidence=json.loads(requests[1]["messages"][-1]["content"][0]["content"])
    assert evidence["deals"][0]["deal_id"]==WORK
    assert evidence["deals"][0]["contact_email"]=="nico@example.test"
    assert evidence["deals"][0]["stage"]=="Awaiting revised vector logo"
    # Phase 2 retains the search evidence and inspects exact detail before the
    # final work-status answer; it does not silently claim search is complete.
    assert len(requests)==3
    correction=json.loads(requests[2]["messages"][-1]["content"][0]["content"])
    assert correction["coverage"]=="covered"
    assert correction["result"]["deals"][0]["recorded_fields"]==[]
