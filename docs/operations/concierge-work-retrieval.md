# Concierge work retrieval

Phase 1 extends the existing read-only `list_deals` contract. A CRM deal is a
business-defined work record or sales opportunity. No new tool alias, model,
prompt policy, database migration, action permission or provider call is added.

## Supported queries

| Purpose | Arguments |
| --- | --- |
| Work title | `query`: literal, case-insensitive ordered title terms; whitespace is normalised |
| Exact record | `deal_id`: UUID returned by a work lookup; defaults to all statuses |
| Primary work contact | `contact`: name/email terms, or exact `contact_id` |
| Company | `company`: name terms, or exact `company_id` |
| Pipeline stage | `stage`: stage-name terms, separate from title |
| Operational state | `status`: open (default), won, lost, dormant or all |
| Inventory/page | `limit`: default 20, maximum 50; `offset`: follow `next_offset` |
| Inactivity | `stale_after_days`: work updated/opened/created timestamp fallback |

Filters combine with AND. Multiple title terms match in order with intervening
text allowed; this is not semantic search. Percent and underscore are literal;
asterisk wildcard syntax is rejected. IDs are validated. Unknown filters return
`invalid_arguments` rather than silently widening the search. There is no
dedicated work-reference field or cancelled status in the current schema.
An embedded reference can be searched as title text only if actually stored
there. Inactivity does not establish the date of a last customer follow-up.

Examples: `{"query":"annual review"}`, `{"query":"annual review","status":"won"}`,
`{"contact":"sam@example.test","status":"all"}`. Use a returned UUID in
`{"deal_id":"00000000-0000-0000-0000-000000000040"}` to inspect that exact record.
IDs in examples are synthetic.

## Evidence and result boundaries

Search returns stable work ID, title, status, stage ID/name/type, primary contact
ID/name/email, company ID/name, value/currency and recorded dates. Text has
explicit truncation flags. Search does not fetch custom values or correspondence
for every candidate. Exact-ID inspection adds up to 20 defined, member-visible
custom fields (500-character value bound) and 10 explicitly deal-linked activity
summaries. Internal and undefined custom keys are omitted. Activity source IDs
support a separate correspondence lookup; a summary is not the complete enquiry.
These detail collections are bounded, not a complete history or checklist.
Their `more_*` flags are true when extra rows were observed, otherwise null
(unknown): the existing detail readers do not expose a total count.

`total_matches` is the database count before paging; `count` is returned rows.
`result` distinguishes no matches, matches, multiple matches and an incomplete
lookup. `has_more`, `next_offset`, `offset`, `limit` and `complete` describe the
matching work set, not evidence completeness. An unknown server count leaves
`has_more` unknown and `complete` false. A server cap below the requested page
size advances by the actual returned row count. Stable status/opened/ID ordering
avoids arbitrary ties, but offset pages can change if other users edit records.
Search never selects an arbitrary winner among plausible matches.

The existing dispatcher reports unavailable/database failures as `lookup_failed`,
plan/module restriction as `locked`, and member restrictions as `not_your_door`
or `not_your_customer`. Exact-ID mode uses the same restrictions. Server tenant
and caller client remain authoritative; model-supplied tenant identity is ignored.
Embedded relations are additionally tenant-filtered. Contact-narrowed members
retain the existing whole-book refusal. Field visibility uses the same CRM rules
as the application, including view-as members.

A work contact is not necessarily the requester or intended reply recipient.
An activity's contact establishes only that explicit activity association.
There is no generic deal-participant table, dedicated description/notes column,
stage-history table, or generic work-to-booking link. Customer requirements,
bookings, tasks, promises and correspondence remain separate supported sources;
do not manufacture a relationship from similar names.

## Query shape and compatibility

The old `db.crm_list_deals` remains unchanged for existing application callers.
The new `db.crm_search_deals` projects selected columns, filters through the Data
API before its range, and requests an exact count. Ordinary search is one Data
API request with at most 50 work rows. Exact detail is three requests (work,
field definitions, linked activity), independent of tenant work inventory size.
Existing list status/stage/inactivity/default limits and output keys remain
supported; stage terms now use the same literal normalisation as title terms.
Malformed/unsupported filters explicitly fail. Inactivity now precedes limiting.

The existing tenant index scopes searches. Substring matching and exact counting
can still scan many tenant rows; bounded transfer is not a constant-time query
guarantee. Measure production-shaped query plans before proposing composite
tenant/status/date/ID or title trigram indexes. No schema change is required for
this phase. No application caller downloads all inventory to find a title.

## Verification and limits

`tests/test_concierge_work_search.py` covers real SDK request syntax, dispatcher,
field visibility, access gates, unavailable/empty/partial results, invalid input
and a scripted two-round model transport. `test_concierge_work_search_database.py`
loads actual CRM table definitions into disposable PostgreSQL and places older
targets beyond 1,205 unrelated work records. It covers print, translation and
property records, historical/ambiguous matches, literal matching, relationship
filters, exact details, tenant filtering, response caps and inactivity. Its
transport adapter executes parameterised SQL for the emitted SDK GET; it does
not claim live PostgREST, production RLS configuration or real-model acceptance.
No existing RLS policy is changed. The CI database gate requires these tests to
execute without skips. Measurements are written only under `.cache`.

Phase 2 should track request-specific required evidence and actual tool receipts
in the existing bounded orchestration loop, allowing one targeted corrective
lookup when work evidence is missing or mismatched. Missing evidence should
remain explicit; clarification is for unresolved identity ambiguity. Reuse
existing tool dispatch, source references, iteration budgets and proposal
readiness receipts. On-demand guidance may later use the same evidence contract;
a general harness rewrite is not justified by this retrieval change alone.
