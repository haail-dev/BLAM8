"""Real PostgreSQL predicate/range tests with a narrow Data API transport adapter.

The production SDK and dispatcher run unchanged. This is not a PostgREST server
integration test: the adapter translates the observed GET into parameterised SQL.
No supplied DSN, provider, production data or network exception is used.
"""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from time import perf_counter
from uuid import UUID

import httpx
from postgrest import SyncPostgrestClient
import pytest

from app import concierge_data, concierge_work, db
from tests.test_booking_capacity_database import cluster  # disposable loopback only

ROOT = Path(__file__).resolve().parents[1]
TENANT = str(UUID(int=1))
OTHER = str(UUID(int=2))


def uid(number):
    return str(UUID(int=number))


@pytest.fixture(scope="module")
def inventory(cluster):
    driver, dsn = cluster
    schema = (ROOT / "db/schema.sql").read_text(encoding="utf-8")
    with driver.connect(dsn, autocommit=True) as conn:
        conn.execute("create schema work_lookup; set search_path=work_lookup,public")
        conn.execute("create table tenants(id uuid primary key)")
        for name in ("companies", "contacts", "stages", "deals", "activities", "field_definitions"):
            statement = re.search(r"create table if not exists crm_" + name + r" \([\s\S]*?\n\);", schema)[0]
            conn.execute(statement)
        for name in ("crm_deals_tenant_idx", "crm_deals_stage_idx", "crm_contacts_tenant_idx",
                     "crm_companies_tenant_idx", "crm_stages_tenant_idx", "crm_activities_deal_idx",
                     "crm_field_definitions_tenant_idx"):
            conn.execute(re.search(r"create index if not exists " + name + r"\s[\s\S]*?;", schema)[0])
        conn.execute("alter table crm_field_definitions add column staff_can_see boolean")
        conn.execute("insert into tenants values (%s),(%s)", (TENANT, OTHER))
        conn.execute("insert into crm_companies(id,tenant_id,name) values (%s,%s,'Estate group')", (uid(10), TENANT))
        for number, name in ((20,"Nico"),(21,"Imani"),(22,"Resident"),(23,"Landlord"),(24,"Contractor"),(25,"Mara"),(26,"Quinn")):
            conn.execute("insert into crm_contacts(id,tenant_id,name,email) values (%s,%s,%s,%s)",
                         (uid(number),TENANT,name,name.lower()+"@example.test"))
        for number, name in ((30,"Awaiting revised vector logo"),(31,"Awaiting source tables"),(32,"Awaiting resident access confirmation"),(33,"Complete")):
            conn.execute("insert into crm_stages(id,tenant_id,name) values (%s,%s,%s)", (uid(number),TENANT,name))
        # Exceeds both the model's 50 and the usual Data API 1,000-row cap.
        conn.execute("""insert into crm_deals(tenant_id,title,opened_at,updated_at)
            select %s,'Unrelated work '||n, '2026-01-01'::timestamptz, '2026-01-01'::timestamptz
            from generate_series(1,1205) n""", (TENANT,))
        for number, title, contact, stage, status in (
            (40,"Harbour catalogue",20,30,"open"),(41,"Orchid translation",21,31,"open"),
            (42,"Willow property roof repair",22,32,"open"),
            (43,"Harbour catalogue previous",20,33,"won"),(44,"Orchid translation previous",21,33,"won"),
            (45,"Willow property roof repair previous",22,33,"won"),
            (46,"Harbour catalogue annex",20,30,"open"),(47,"Harbour catalogue cancelled opportunity",20,33,"lost"),
            (48,"Harbour catalogue parked",20,30,"dormant"),(49,"Literal 50%_ work",20,30,"open")):
            conn.execute("""insert into crm_deals(id,tenant_id,title,primary_contact_id,company_id,stage_id,status,opened_at,updated_at,custom_data)
                values (%s,%s,%s,%s,%s,%s,%s,'2000-01-01','2000-01-01',%s)""",
                (uid(number),TENANT,title,uid(contact),uid(10),uid(stage),status,
                 json.dumps({"requirement":"Awaiting written access confirmation","property":"Willow property"}) if number==42 else '{}'))
        conn.execute("""insert into crm_deals(id,tenant_id,title) values (%s,%s,'Harbour catalogue secret');
            """, (uid(90),OTHER))
        conn.execute("insert into crm_contacts(id,tenant_id,name,email) values (%s,%s,'Foreign','secret@example.test')", (uid(91),OTHER))
        # Schema permits this malformed FK; embedded tenant scope must redact it.
        conn.execute("insert into crm_deals(id,tenant_id,title,primary_contact_id) values (%s,%s,'Malformed relation',%s)", (uid(92),TENANT,uid(91)))
        for key, label in (("requirement","Outstanding requirement"),("property","Property")):
            conn.execute("insert into crm_field_definitions(tenant_id,entity,key,label) values (%s,'deal',%s,%s)", (TENANT,key,label))
        for number, contact in ((70,23),(71,24)):
            conn.execute("""insert into crm_activities(id,tenant_id,deal_id,contact_id,activity_type,source_id,summary,occurred_at)
                values (%s,%s,%s,%s,'email',%s,'Explicitly linked correspondence','2026-01-01')""",
                (uid(number),TENANT,uid(42),uid(contact),"synthetic-"+str(number)))
    return driver, dsn


class SQLTransport:
    """Only the read-only GET grammar exercised here; fail on unknown syntax."""
    def __init__(self, conn, cap=1000):
        self.conn, self.cap, self.requests, self.rows = conn, cap, [], []

    def __call__(self, request):
        assert request.method == "GET"
        p = dict(request.url.params)
        self.requests.append(p)
        table = request.url.path.strip("/")
        assert table in {"crm_deals","crm_activities","crm_field_definitions"}
        joins, where, values = [], [], []
        selected = p.pop("select")
        aliases = {"crm_stages":("s","stage_id"),"crm_contacts":("c","primary_contact_id"),"crm_companies":("o","company_id")}
        projections = ["to_jsonb(d)"]
        if table == "crm_deals":
            for relation,(alias,fk) in aliases.items():
                embedded, params = [], []
                for key in list(p):
                    if not key.startswith(relation+"."):
                        continue
                    expression=p.pop(key)
                    column=key.split(".",1)[1]
                    if column=="or":
                        # Parse both quoted PostgREST values using JSON escaping.
                        match=re.fullmatch(r'\(name\.ilike\.("(?:[^"\\]|\\.)*"),email\.ilike\.("(?:[^"\\]|\\.)*")\)',expression)
                        assert match, expression
                        embedded.append(f"({alias}.name ilike %s or {alias}.email ilike %s)")
                        params.extend(json.loads(v) for v in match.groups())
                    else:
                        op,value=expression.split(".",1)
                        assert column in {"tenant_id","name"} and op in {"eq","ilike"}
                        embedded.append(f"{alias}.{column} {'=' if op=='eq' else 'ilike'} %s")
                        params.append(value)
                joins.append(f"{'join' if relation+'!inner' in selected else 'left join'} {relation} {alias} on {alias}.id=d.{fk}" +
                             (" and " + " and ".join(embedded) if embedded else ""))
                values.extend(params)
                projections.append(f"jsonb_build_object('{relation}',to_jsonb({alias}))")
        limit=min(int(p.pop("limit",self.cap)),self.cap)
        offset=int(p.pop("offset",0))
        ordering=[]
        for term in p.pop("order","").split(","):
            if not term: continue
            column,direction=term.split(".")
            assert column in {"status","opened_at","id","occurred_at","display_order","created_at"}
            assert direction in {"asc","desc"}
            ordering.append(f"d.{column} {direction}")
        for column,expression in p.items():
            if column=="or":
                # Assert the full fallback expression, then use SQL COALESCE's
                # independently equivalent predicate (including NULL handling).
                cutoff=expression.split("updated_at.lte.",1)[1].split(",",1)[0]
                assert expression == f"(updated_at.lte.{cutoff},and(updated_at.is.null,opened_at.lte.{cutoff}),and(updated_at.is.null,opened_at.is.null,created_at.lte.{cutoff}))"
                where.append("coalesce(d.updated_at,d.opened_at,d.created_at)<=%s")
                values.append(cutoff)
                continue
            op,value=expression.split(".",1)
            assert column in {"tenant_id","id","status","title","primary_contact_id","company_id","deal_id","entity"}
            assert op in {"eq","ilike"}
            where.append(f"d.{column} {'=' if op=='eq' else 'ilike'} %s")
            values.append(value)
        source=f" from {table} d " + " ".join(joins)+(" where "+" and ".join(where) if where else "")
        total=self.conn.execute("select count(*)"+source,values).fetchone()[0]
        self.last_sql="select "+" || ".join(projections)+source+(
            " order by "+",".join(ordering) if ordering else "")+" limit %s offset %s"
        self.last_values=[*values,limit,offset]
        rows=self.conn.execute(self.last_sql,self.last_values).fetchall()
        records=[r[0] for r in rows]
        self.rows.append(len(records))
        return httpx.Response(200,json=records,headers={"content-range":f"{offset}-{offset+len(records)-1}/{total}"})


@pytest.fixture
def lookup(inventory,monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls,tz=None):
            return datetime(2026,12,3,tzinfo=timezone.utc)
    monkeypatch.setattr(concierge_work,"datetime",FixedDateTime)
    driver,dsn=inventory
    with driver.connect(dsn,autocommit=True) as conn:
        conn.execute("set search_path=work_lookup,public")
        transport=SQLTransport(conn)
        with httpx.Client(transport=httpx.MockTransport(transport)) as http:
            client=SyncPostgrestClient("https://offline.invalid",http_client=http)
            def call(**args):
                return asyncio.run(concierge_data.execute(TENANT,client,"list_deals",args,full_qa=True))
            yield call,transport,client


@pytest.mark.parametrize("query,expected,blocker",[
    ("  HARBOUR   catalogue ",40,"Awaiting revised vector logo"),
    ("orchid translation",41,"Awaiting source tables"),
    ("Willow property roof",42,"Awaiting resident access confirmation")])
def test_old_work_beyond_api_window_is_discoverable(lookup,query,expected,blocker):
    call,transport,_=lookup
    result=call(query=query)
    assert "error" not in result,result
    assert uid(expected) in {r["deal_id"] for r in result["deals"]}
    assert result["deals"][0]["stage"]==blocker
    assert all(r["status"]=="open" for r in result["deals"])
    assert transport.rows==[result["count"]] and len(transport.requests)==1
    assert result["count"]<=2


def test_statuses_ambiguity_paging_and_literal_matching(lookup):
    call,transport,_=lookup
    assert call(query="Harbour")["result"]=="multiple_matches"
    assert call(query="Harbour",status="won")["deals"][0]["deal_id"]==uid(43)
    assert call(query="Harbour",status="lost")["deals"][0]["deal_id"]==uid(47)
    assert call(query="Harbour",status="dormant")["deals"][0]["deal_id"]==uid(48)
    assert call(query="Harbour",status="all")["total_matches"]==5
    assert call(query="50%_")["deals"][0]["deal_id"]==uid(49)
    transport.cap=2
    first=call(query="Harbour",status="all",limit=50)
    second=call(query="Harbour",status="all",offset=first["next_offset"],limit=50)
    assert first["has_more"] and not first["complete"] and first["next_offset"]==2
    assert {d["deal_id"] for d in first["deals"]}.isdisjoint(d["deal_id"] for d in second["deals"])


def test_relationship_filters_and_exact_property_evidence(lookup):
    call,transport,_=lookup
    assert call(query="Orchid",contact="IMANI@example",company="estate")["count"]==1
    assert call(contact_id=uid(21),company_id=uid(10))["count"]==1
    assert call(query="Orchid",contact="Quinn")["result"]=="no_matches"  # recipient is not primary contact
    result=call(deal_id=uid(42))
    detail=result["deals"][0]
    assert detail["contact_id"]==uid(22)  # resident; not landlord or contractor
    assert {a["contact_id"] for a in detail["activities"]}=={uid(23),uid(24)}
    assert {f["key"] for f in detail["recorded_fields"]}=={"property","requirement"}
    assert len(transport.requests[-3:])==3 and transport.rows[-3:]==[1,2,2]
    assert call(deal_id=uid(45))["deals"][0]["status"]=="won"
    assert call(deal_id=uid(90))["result"]=="no_matches"
    assert call(deal_id=uid(92))["deals"][0]["contact_email"] is None


def test_stage_is_not_title_and_inactivity_precedes_limit(lookup):
    call,transport,_=lookup
    assert call(stage="Harbour catalogue")["result"]=="no_matches"
    assert call(stage="source TABLES")["deals"][0]["deal_id"]==uid(41)
    result=call(stale_after_days=3650,limit=2)
    assert result["count"]==2 and result["total_matches"]==5 and result["has_more"]
    assert all(d["opened"].startswith("2000-") for d in result["deals"])
    assert "or" in transport.requests[-1]


def test_bounded_transfer_measurements_and_legacy_caller(lookup):
    call,transport,client=lookup
    before=db.crm_list_deals(TENANT,client=client)
    assert len(before)==1000 and not any(r["id"]==uid(41) for r in before)
    assert "limit" not in transport.requests[-1] and "title" not in transport.requests[-1]
    metrics=[]
    for args in ({},{"query":"Orchid"},{"query":"Harbour","status":"all"},{"deal_id":uid(42)}):
        start=len(transport.requests)
        began=perf_counter()
        response=call(**args)
        metrics.append({"args":args,"data_api_requests":len(transport.requests)-start,
            "adapter_sql_statements":2*(len(transport.requests)-start),
            "model_rows":response["count"],"candidate_matches":response["total_matches"],
            "serialized_bytes":len(json.dumps(response).encode()),"elapsed_ms":round((perf_counter()-began)*1000,3),
            "response":response})
        if args=={"query":"Orchid"}:
            # Separate diagnostic query, excluded from the timed tool call.
            metrics[-1]["adapter_select_explain"]=transport.conn.execute(
                "explain (analyze,format json) "+transport.last_sql,transport.last_values).fetchone()[0]
    assert metrics[0]["model_rows"]==20 and metrics[1]["model_rows"]==1
    assert metrics[1]["data_api_requests"]==1 and metrics[3]["data_api_requests"]==3
    assert all(m["serialized_bytes"]<25000 for m in metrics)
    output=ROOT/".cache/work-search-measurements.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps({"inventory":1217,"legacy_api_rows":len(before),
        "method":"Disposable PostgreSQL with SDK transport adapter; timings are local, not production PostgREST latency", "requests":metrics},indent=2),encoding="utf-8")
