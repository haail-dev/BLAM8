# Verified behaviours — what is PROVEN to work, and what guards it

## Settings Knowledge library and repeated wording (19 December 2026)

Business topics come from enabled work and owner-selected subjects. Owners can
link current company notes to them. A changed note needs a new link. An
empty plan invites the owner to choose subjects. The optional category index
does not grade readiness. Settings scans use the plan to prioritise links
without excluding other subjects. Onboarding can target unanswered questions.

A scan reports fully read pages, unfinished pages and skipped pages separately.
After saving a batch, **Continue scan** resumes eligible same-site links and
long pages, restarting a page when its text changes. A fresh scan is available
instead. Each request retains the page, time, text and review budgets. A fully
read page does not guarantee every fact became a saved note. Skipped pages and
unreadable sections may need manual import. **Check for changes** rereads a
previously saved site.

Portal searches return complete selected passages including source qualifications.
Short searches can use distinctive literal matches in a wider scoped candidate
set. No existing note, vector or booking rule is rewritten. Guarded by
`tests/test_knowledge_floor.py`, `tests/test_settings_website.py` and
`tests/test_knowledge_context_capture.py`.

**Add knowledge** groups website
scans, writing or pasting a note, uploading a file and importing one page.
Title search and the Website and Manual filters work together. Website
requires a saved website admission for that source and mailbox. Other
direct additions, including file and single-page imports, count under Manual.
Opening a row loads its text. A content-only edit retains the underlying
source key even when the displayed title omits a generated suffix.

One repeated sentence can be shown once with its saved locations.
Keeping the full note accepts those exact comparisons but still requires
Save. Keeping only the extra wording edits the draft and requests a fresh
comparison. The shorter note needs a new review. Different figures, partial
matches and pending sources keep the individual controls. Existing saved
sources are left alone by these choices.

Covered by tests/test_settings_website.py and tests/test_knowledge_review.py.

## Knowledge review controls (19 December 2026)

In Settings and onboarding, **Mark as reviewed** turns green and shows a tick
when a note is marked to keep. Editing its wording or leaving it for later
removes that decision. Save stays disabled until each note has a decision
and the visible overlaps have been resolved. The explanation beside Save
updates as decisions change. Server validation still checks the final wording
and saved evidence. A rejected save shows its message beside the button.
Rapid manual taps in one review update the form immediately. While a check runs,
later choices share the next check using the confirmed draft version. Late
responses leave a newly opened note alone. A conflict or unrelated edit stops
the sequence without replaying decisions. Final Save is still explicit.
Covered by `tests/test_knowledge_inline_editor_browser.py`.

## Website review after setup (19 December 2026)

In Settings → Knowledge, people with permission to change settings can read
a company website. This uses the onboarding reader, its daily allowance and
the same page and text limits. The reader proposes company-wide notes.
Opening Settings does not start a crawl. Follow the draft link to inspect
sources, resolve overlaps and decide what to save. A pending batch can be
reopened later. A failed read leaves existing sources alone.

On supported browsers the website button shows a spinner during the request
and blocks a second submission. If confirmation is lost, **Check for drafts**
opens Knowledge with a fresh read. It never repeats the scan. A connection
failure does not establish whether the server completed the scan.

**Check for changes** compares the captured text of the pages read with the
last saved website capture. Only matching, complete page sets skip a new
review. A partial capture cannot establish that a website is unchanged.
Changed websites go through draft review again. Missing pages never remove
notes automatically. Checking a website does not change diary rules, enable
automatic replies or restart onboarding. **Import a single page** still
imports one URL directly. See `tests/test_settings_website.py`.

## Party size and owner review (19 December 2026)

For interchangeable units, Diary settings lets the owner turn off **Allow a larger
size if needed**. An absent setting keeps the existing fallback. With the switch
off, only units in the smallest suitable size qualify, including other pools of
the same size. If these are full, choose another start. A previously confirmed
booking remains cancellable under the business's existing cancellation policy.
Timed manual bookings ask for the number up front and recheck a selected time.

A website statement or free-text instruction does not configure capacity.
Escalation checks cover configured terms and selected word and joining variants.
An explicit instruction such as “Ask the manager before joining rooms” can
hold a draft even when the model omits its review flag. This is a bounded
language check. It cannot enforce every paraphrase.

Offline coverage in `tests/test_party_rules.py`, `tests/test_diary_settings_save.py`
and `tests/test_inbound_depth.py` uses isolated bookings and simulated mail.

## Personal brief on Today (18 December 2026)

Every plan includes **Your brief** for active members who can open Today.
The first view covers 24 hours. Opening the section acknowledges its snapshot
for that person and business across devices. A reload, a partial read, or
viewing as someone else does not move the timestamp. A late tab cannot rewind it.
The current review queue and next confirmed diary date remain visible after reading.
The mailbox, People, and delegated diary rules still apply. Only administrators
see business-wide activity log counts. These describe recorded events and can
include confirmations later cancelled. Payment failures are attempts, and
an invoice marked paid does not prove a new transfer for its full value.

The optional scheduled summary uses the last generated morning brief as its
own boundary (initially 24 hours, capped at 14 days). Good news includes
recorded automatic replies and confirmed bookings even with no pending work.
The shared device notification points to Today without showing business figures.
No extra model calls, message sends to customers, or booking changes are involved.

Apply only the additive 20261218_personal_debrief migration before release.
For rollback revert the application first, then use its paired rollback if needed.
Evidence in tests/test_personal_debrief.py and tests/test_morning_debrief.py.

## Missing work lookup recovery (4 December 2026; scripted offline evidence)

For an already guarded work request with no declared identity, a single bounded
search phrase present in the owner's current wording can initiate the existing
CRM correction. The phrase comes from a successful request-local conversation or
work search and is only a hint. Multiple phrases, ambiguous or incomplete work,
missing exact detail and restricted access cannot authorize a draft. One automatic
read and the existing model-round bounds remain unchanged; subsequent exact detail
must be requested normally. Ordinary non-work replies do not gain work retrieval.
Guards: `test_concierge_coverage.py` and `test_concierge_coverage_voice.py`.
These checks prove scripted recovery and boundaries, not independent model selection
or complete factual writing. See [coverage boundaries](operations/concierge-evidence-coverage.md).

## Concierge request evidence coverage (3 December 2026; scripted offline evidence)

Work-status turns distinguish invoked tools from matched work detail, missing,
restricted, failed, partial and ambiguous evidence. One targeted corrective work
read uses the existing scoped dispatcher and loop budget. Current work, primary
contact and intended recipient remain distinct; named-person correspondence is
required for applicable agreement questions. Concierge selects additional evidence
by temporary references to this request's permitted reads. The writer receives
the matched work record and original fields within the existing size bound.
Unsent drafts cannot establish agreements or completed actions. Streaming work
answers wait for the coverage decision. Existing approval and booking validators
are retained. Guards: `test_concierge_coverage.py`, `test_concierge_shared_reply.py`,
and the existing work/permission/booking suites. This verifies enforcement with
scripted transports, not model classification recall, factual completeness or
customer-facing quality. See [coverage boundaries](operations/concierge-evidence-coverage.md).

## Concierge work retrieval (3 December 2026; offline evidence)

`list_deals` searches CRM work by title, stable ID, primary contact, company,
stage and operational status before applying its result limit. Older matching
work survives inventories above 1,000 records. Exact-ID inspection exposes
permitted custom fields and explicitly linked activity; primary work contact
does not establish the intended reply recipient or disclosure permission.
Empty, failed, restricted and bounded lookups remain distinguishable.
Guards: `test_concierge_work_search.py`, `test_concierge_work_search_database.py`,
`test_concierge_work_evidence.py`. The database tests use disposable PostgreSQL
with a narrow SDK transport adapter, not a running PostgREST server. Scripted
orchestration verifies evidence delivery, not autonomous model tool choice or
factual completeness. See [the retrieval contract](operations/concierge-work-retrieval.md).

## Onboarding save recovery (30 November 2026; local evidence)

Cleared setup cards continue above retained history under the existing transaction
lock. Uncertain onboarding saves require the exact original operation receipt;
an unrelated later receipt cannot confirm them. Guarded request replay does not
repeat the model or settings writes, and committed acceptance advances the guide
while an uncommitted acceptance remains pending. Disposable SQL and HTTP guards:
`test_setup_save_recovery.py`. See [release prerequisites and limits](operations/setup-save-recovery.md).
Production recovery remains unverified until the preserved failed state is retested
after an approved deployment.

## Related records page reads without the assistant (24 October 2026)

The page opens on a plain question and asks for the owner's own name for what
they keep track of. Each detail is one line, its name and how long it stays true
(Ask once, Check each time, Runs out on a date). The rest folds under More:
answer type, must be collected, I approve changes, and for a detail that runs
out, the gate, proof and reminder lead. The plural is worked out from the name
unless the owner sets one. Limits appear only when reached. Field names and
saved values are unchanged. Progress levels are unchanged. Guards:
`test_requirement_groups.py`, `test_dependants_dropdown_options.py` (saved and
new rows both render the choices box) and the native Records replay in
`test_guided_setup_browser.py`.

## Records before Diary in guided setup (24 October 2026)

Later setup runs Records and workflows (step 5), Diary (6), then Charges and
payments (7). Starting the guide opens Records on the real Related records page;
Diary orientation follows Records' last section. An owner who leaves all three
Records sections for later reaches the Diary with nothing configured. Related
subjects are offered with CRM or a diary module, because CRM contacts hold them.
Guards: `test_agnostic_onboarding.py`, `test_guided_setup.py` and the native
handover replay in `test_guided_setup_browser.py`. Local evidence only.

## Guided setup presentation (24 October 2026)

Earlier Knowledge questions and recorded owner choices remain readable in the
collapsed setup history. Review buttons are never restored outside Knowledge;
source strips and navigation links collapse with their originating message.
All nine later-onboarding sections explain their purpose, and Related records
uses customer-facing language without changing record collection or booking rules.
Native guide replays restore a settled and unsettled Knowledge transcript across
Diary, Records and Charges, then verify current proposal editing and acceptance.
This is local evidence; it does not claim deployment or completion of the live rig.

## Knowledge review and Voice: local verification (23 October 2026)

Local synthetic evidence, awaiting review and deliberate migration/release. See
[Knowledge/Voice contract](operations/knowledge-voice-review.md) for semantic
limits, scoped question reuse, migration rollback and tour integration.

| Behaviour | Guard |
|---|---|
| Required Voice name, tone and sign-off share UI/server validation; stale or failed saves cannot advance | `tests/test_knowledge_voice_simplification.py`, `tests/test_voice_completion_browser.py` |
| Evidence stays separate from readable facts; critical facts and exact owner corrections survive review | `tests/test_knowledge_voice_simplification.py`, existing Knowledge source/admission/database suites |
| Scoped draft decisions and setup-question receipts survive unrelated edits; real competing writes fail | Knowledge checkpoint SQL tests and `tests/test_agnostic_onboarding.py` |


## Grouped onboarding: local verification, awaiting integration (23 October 2026)

The later setup review uses Diary, Records and workflows, and Charges and
payments with explicit substep review state. This is local synthetic evidence;
no live tenant continuation, migration execution or deployment is claimed.
See [grouped onboarding](agnostic-onboarding.md) for compatibility and limits.

| Behaviour | Guard |
|---|---|
| Review-off/deferred completion creates no booking/payment authority or mandatory commercial data | `tests/test_agnostic_onboarding.py` |
| Stable scoped answers survive labels, reload, reuse, false/zero/empty values and superseded history | `tests/test_agnostic_onboarding.py` |
| Visible proposals use native adapters; metadata and target writes commit atomically, stale saves and retries fail safely | `tests/test_agnostic_onboarding.py` |
| Legacy settings routes, tenant isolation, migration replay and rollback preserve user-entered data | `tests/test_agnostic_onboarding.py` |
| Native disclosure/focus and longer labels fit narrow/wide light/dark layouts | `tests/test_agnostic_onboarding_browser.py` |

## Product knowledge: local offline verification (18 October 2026)

The product evidence map, discovery adapters, local versioned articles, public
commercial values and refresh preparation are checked offline. No production
index publication or feature enablement is claimed. See [product knowledge](product-knowledge.md).

| Behaviour | Guard |
|---|---|
| Evidence associations and route inventory stay accounted for | `tests/test_product_inventory.py`, `tests/test_pages_index.py` |
| Discovery preserves module, preview, permission and confirmation distinctions | `tests/test_platform_capabilities.py` |
| Typed/voice product help shares local sources and remains separate from tenant knowledge | `tests/test_platform_help.py` |
| Stable topic IDs reconcile versions; foreign, partial or changed receipts fail verification | `tests/test_platform_content.py` |
| Public values and shared help follow canonical sources | `tests/test_platform_public.py` |


## Scheduled plan: local verification, awaiting rollout (10 October 2026)

These are isolated checks, not production execution or delivery claims. See [scheduled-plan operations](scheduled-plan-operations.md).

| Behaviour | Evidence | Guard |
|---|---|---|
| Recurrence preserves local wall time, month anchors and a single autumn occurrence | Daily/weekly/monthly/custom and DST unit tests | `tests/test_scheduled_plan.py` |
| Repeated sweeps prepare one draft; inbox and voice approval use the same late gates | Fake composer/sender integration checks | `tests/test_scheduled_plan.py` |
| Reservation, draft publication, execution caps and recovery cannot duplicate an occurrence | Disposable PostgreSQL tests, including concurrent reservations | `tests/test_scheduled_plan_sql.py` |
| Plans default paused; other tenants cannot read or mutate their records | RLS and function privilege tests; CSRF route check | Both scheduled-plan test modules |
| An uncertain action requires paused, delayed, explicit reconciliation and never retries | Real PostgreSQL reconciliation checks and provider-timeout test | Both scheduled-plan test modules |

---

## Tenant outreach: local verification, awaiting rollout (10 October 2026)

These are isolated tests, not live delivery claims. See [tenant outreach operations](tenant-outreach-operations.md).

| Behaviour | Evidence | Guard |
|---|---|---|
| Tenant outreach uses the existing sequence sweep and advances only after sending; defaults to drafts | Fake-composer integration tests | `tests/test_tenant_outreach.py` |
| Manual/voice approvals cannot bypass late pauses, stops, replies, mailbox changes, working windows or shared caps | Real PostgreSQL reservation tests and the shared approval-path test | `tests/test_tenant_outreach_sql.py`, `tests/test_tenant_outreach.py` |
| Concurrent workers reserve once; uncertain outcomes hold sending; tenant references and read/write privileges are isolated | Disposable loopback-only PostgreSQL tests | `tests/test_tenant_outreach_sql.py` |
| Imports preserve evidence/stops, output escapes user data, Gmail/Graph MIME carries unsubscribe and reply headers | Unit, route and rendering checks | `tests/test_tenant_outreach.py` |
| Outreach is business-generated history, never customer permission | Existing conversation-provenance suite with the new outbound kind | `tests/test_conversation_direction.py` |

---

Kris, 2026-09-22: "we should start keeping a list of things we verify from
doing these runs. Because when we start testing other business models and
making changes to BLAM8 so they work, we have to make sure we are VERY careful
with stuff that works already in other models. Always being agnostic as
possible."

**What this list is.** Every behaviour here was watched working end to end on
a live tenant, and has at least one test that fails if it breaks. It is the
thing to check BEFORE changing shared code for a new business type.

**How to use it.**

1. Before a change for one business type, find the rows it could touch (the
   `Surface` column) and read their tests. If the change needs a row's
   behaviour to differ, that is a product decision to raise, not a test to edit.
2. A new behaviour proven on a run gets a row the same day, with the commit,
   the evidence (a film, a run doc, a thread) and the test that pins it.
3. A row whose test is `—` is a gap: proven by eye only. Close those first.
4. **Agnostic first.** Each row says what the behaviour is in the product's
   words (a *dependant*, a *stay*, a *gated date*), not the vertical's (a dog,
   a kennel, a jab). If a fix only makes sense for one vertical, it belongs in
   that tenant's settings, not in the core.

Columns: **Behaviour** (what a customer or owner sees) · **Proven on** (type,
tenant, date, evidence) · **Guard** (tests) · **Surface** (the code it lives in).

---

## Booking and the diary

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| The agent never books a date nobody chose: every held date is one the customer named or the diary offered ("grounded") | Kennels, Little Paws, 2026-09-22 (K10 rehearsals, K4 film) | `test_grounding.py` | `src/app/grounding.py`, `scheduling.make_executor` |
| …nor a TIME nobody gave: a stay's drop-off / collection time must be the customer's (or one our sent reply stated); otherwise it's a missing detail, so the stay is reserved while the agent asks, and confirming takes the customer's times | Kennels, K11 take, 2026-09-23 (Nadia asked dates only → asked for times, reserved BK-1065; her times confirmed it in place) | `test_time_grounding.py` | `grounding.time_gaps`, `scheduling._intake_checked`, `_accept_offered_stay` |
| A full date is refused and the nearest opening is **offered, not booked** (status `offered`, held until `expires_at`) | Kennels, K4 (`q1nwnqqii-c`), 2026-09-22 | `test_grounding.py`, `test_stay_executor.py`, `test_appointments_on_stays.py` | `scheduling` offer_stay, `offer_expiry` |
| The customer saying yes flips the offer into the booking **in place** (matched by date span, not exact times) | Kennels, K4, 2026-09-22 | `test_stay_executor.py` | `scheduling._accept_offered_stay` |
| An offered slot shows its release time on the thread until confirmed, and drops when it expires | Kennels, 2026-09-22 (df29db6) | `test_thread_decision.py` | `dashboard._held_rows` |
| **Reserve while gathering:** a hold refused only for a missing DETAIL reserves the slot (`offered`, held until `expires_at`) while the agent asks, and the reply says it's held; a failed RULE reserves nothing. The reservation blocks a second customer, who is offered the nearest opening | Kennels, K11 take, 2026-09-23 (BK-1065 reserved → Daniel full for 6–8 Nov, offered 9–11 Nov as BK-1066 → Nadia's times confirmed BK-1065, no new row) | `test_reserve_while_gathering.py`, `test_agent_tools.py` (reply says it's held, 0f5a88f) | `scheduling._intake_gated`, `agent.draft_reply` |
| A follow-up that changes nothing never re-holds or re-quotes an existing booking | Kennels, 2026-09-21 (1ff3de4) | `test_already_booked_followup.py` | `pipeline` already-booked gate |
| **One email asking for an appointment AND a stay makes two bookings**: "a meet & greet and then a trial night" → a 30-minute appointment (its own pool) and a one-night stay, each with its own reference, both held then confirmed by one approval | Kennels, Little Paws, 2026-09-24 (Sophie Lane / Pepper: BK-1072 Meet & greet Wed 7 Oct 13:00–13:30 + BK-1073 Trial night 7 Oct 13:00 → 8 Oct 09:30; confirmed 18:24) | `test_appointment_and_stay.py` | `scheduling` hold_booking (per-kind hold counting) |
| **A blocked day takes no drop-off, collection or day visit — and is said to be closed, never full**: the stay/visit is refused with the nearest open days either side; a stay may still run *through* a block | Kennels, Little Paws, 2026-09-24 (Claire / Alfie daycare Fri 2 Oct inside the 1–6 Oct block: first draft booked BK-1076 and said "fully booked"; after b6b0f2b + 5769aba the redraft said "we're actually closed on Friday 2nd October", offered Wed 30 Sep / Wed 7 Oct, BK-1076 released) | `test_appointment_and_stay.py::test_a_blocked_day_refuses_a_daycare_day_and_a_stays_ends_but_not_its_middle`, `test_service_rules.py::test_a_closed_day_is_said_to_be_closed_not_full` | `scheduling._stay_rules`, `_service_check` |
| **A customer who picks one of the held slots gets it confirmed, and the slots she didn't pick are let go**: "Monday morning please" → the draft confirms the held booking by its reference, window in words with its hours, price and "paid on completion"; the unpicked holds lapse at their own hold time; with Getting paid › deposit on confirmation OFF nothing rides along | Plumber, Hartwell & Daughters, 2026-09-26 (Sarah Bennett replies Sat 11:32 → draft "Monday 28 September, morning arrival (08:00–12:00) … BK-1003 … £85 callout, paid on completion"; deposits.preview_for_log = None; approved → BK-1003 confirmed 11:35; BK-1001/1002 cancelled at their holds) | `test_service_executor.py::test_arrival_window_offer_reserves_the_half`, `test_deposit_preview.py` | `scheduling` offer_slots / hold confirm, `deposits.is_on` |
| **An arrival-window trade's same-day ask after the cut-off gets the next open windows, offered not booked**: notice + closing time rule out today, a closed day is skipped, and the customer is offered mornings/afternoons in words with the standard daytime rate (not the out-of-hours one) | Plumber, Hartwell & Daughters, 2026-09-25 film (Sarah Bennett, Fri 17:58, "could someone come today?" → 4 h notice = nothing before 21:58, past the 18:00 close → Sat am / Sat pm / Mon am offered as BK-1001–1003, Sunday skipped; "£85 for the callout… £65 each additional hour"; 1 check refused today, 1 check, 1 offer_slots). The first wording said "4-hour notice cut-off" and dated today's hold: F13 fixed 4703dbf, F14 fe8b2c9 | `test_nits_1b_6b.py::test_notice_rule_when_the_time_is_known_and_a_missed_makeup_feeds_back`, `test_service_executor.py::test_arrival_window_offer_reserves_the_half`, `test_services.py::test_arrival_window_availability_offers_halves_not_times` | `scheduling` check_availability notice_rule, offer_slots |
| **Several addresses in one email are several visits**: a letting agent's three gas safety certificates at three houses get three holds, one per job address, each with its own reference and the right weekday | Plumber, Hartwell & Daughters, 2026-09-26 (Rachel Stone, Stone & Hale Lettings: first draft held ONE and said "our diary system only allows me to hold one booking at a time per email", and named Monday 28th as "Monday 29 September"; after 9fbe02d BK-1009 Mon 28 am, BK-1010 Mon 28 pm, BK-1011 Tue 29 am, £80 each, 14-day agent terms) | `test_subject_holds.py::test_a_different_job_address_is_its_own_hold` | `scheduling` hold_booking (`_place_of`) |
| **Too soon is said as too soon, in the business's words**: a same-day ask past the cut-off reads "we're not able to get to you today at this short notice" — never "fully booked", never the hours of notice — judged by the day's LAST start (a morning/afternoon diary's is noon), and the soonest open windows are held | Plumber, Hartwell & Daughters, 2026-09-26 (Mark Ellis, gas smell, Sat 12:08, 4 h notice: first draft "today's slots are fully booked"; after 4703dbf the redraft says short notice, closed Sundays, holds Mon 28 am + pm as BK-1012/1013; the gas smell treated as urgent) | `test_working_trail.py::test_an_empty_answer_says_why_not_no_space` | `scheduling.empty_reasons` / `why_none`, notice_rule |
| **A closed day for a customer who can only do weekends offers the day the business IS open** | Plumber, Hartwell & Daughters, 2026-09-26 (Hannah Cole, "this Sunday? We're both out at work all week" → "we're closed on Sundays… we do work Saturdays", Sat 3 Oct am + pm held BK-1007/1008, £95 service on completion) | `test_service_rules.py::test_a_closed_day_is_said_to_be_closed_not_full` | `_service_check` closed_days |
| **An urgent job from a vulnerable household is flagged on Today, and after the same-day cut-off the reply says so and holds the soonest time**: "no heating… my mum is 84" on a business with an urgent service → Today "May need to come first: heating's stopped, and my mum is 84"; the reply treats it as urgent, says it's past the cut-off for today, holds the soonest standard window, states the full price and the gas emergency line | Plumber, Hartwell & Daughters, 2026-09-26 (Ann Fowler, Sat 18:34 → `vulnerable_household` 18:35; BK-1014 Mon 28 pm, £85 + £65/h + parts). Emergency callout set: same day before 14:00, 1 h notice (D1 a7ce141) | `test_service_urgency.py` | `src/app/urgency.py`, `services` same_day_until / notice_hours |
| **Out of hours, "ask me first": the reply never offers the evening or the extra day, and Today asks the owner with the price** | Plumber, Hartwell & Daughters, 2026-09-26 (Ben Carter, Sat 18:39, no heating or hot water → Mon 28 pm / Tue 29 am + pm offered; Today "Ben: emergency callout out of hours? £140 — …" before "Draft ready"). Fixed on the way: fb9a493 (the held-back slots never reached the pipeline), 81e3e9d (a held-back Sunday read as "we're closed") | `test_out_of_hours.py` | `scheduling` ooh_windows / `_ooh_allowed`, `urgency.ask_owner_ooh` |
| **Bank holidays from gov.uk close normal work; a day past the booking horizon is too far ahead, never full** | Plumber, Hartwell & Daughters, 2026-09-26 (Clare Dunn, "Christmas Day, or Boxing Day?" → "we're closed on Christmas Day… Boxing Day is beyond our booking horizon… the diary doesn't open that far ahead yet"; the first draft said Boxing Day was "fully booked" → 55c1bc4). Nation England & Wales; bank_holidays table 280 rows from gov.uk | `test_out_of_hours.py::test_bank_holidays_close_normal_work_and_open_the_callout`, `test_working_trail.py::test_a_day_beyond_the_horizon_is_too_far_ahead_not_full` | `src/app/bank_holidays.py`, `scheduling._norm`, `empty_reasons` AHEAD |
| **Out of hours, "offer automatically": the reply offers the evening/extra day at its own price beside the standard option, and the one the customer picks is booked at that price** | Plumber, Hartwell & Daughters, 2026-09-26 (Dev Patel, Sat 19:16, leak with the water off → Sun am / Sun pm "out-of-hours rate: £140 for the first hour, then £65/hr — parts extra" and Tue am "standard rate: £85", held "until midnight tonight"; "Sunday morning please" → BK-1022 confirmed, quoted £140, the other two released). Fixed on the way: 75b153f (an accepted offer had no price; "12am" → "midnight tonight"). Setting switched back to ask me first after | `test_out_of_hours.py::test_automatic_offers_it_priced_and_the_hold_carries_the_price`, `::test_an_accepted_out_of_hours_offer_is_priced_out_of_hours` | `scheduling._accept_offered`, `_ooh_allowed`, `dates.deadline_phrase` |
| **An address means the whole address**: a required address with no postcode is still missing — the reply asks for the postcode and books nothing; the reply with it books at once | Plumber, Hartwell & Daughters, 2026-09-26 (Nina Shaw, "7 Brock Street, Bath" → asked; "BA1 2LR, Thursday morning" → BK-1035) | `test_whole_address.py` | `intake.needs_postcode`, the hold gate's refusal |
| **Under the manufacturer's warranty, the customer is told to call them first**: an 18-month-old boiler gets "call Vaillant directly first", with slots offered only if they can't help | Plumber, 2026-09-26 (Priya Nair) | — (knowledge rule) | Hartwell's "Warranty rule" note |
| **A landlord's job with a tenant on site**: the tenant is kept on THAT booking as the person on site (name, phone, the sentence it came from), the certificate and invoice go to the landlord, 14-day terms quoted | Plumber, 2026-09-26 (Tom Baxter / Chloe Evans, BK-1043) | `test_job_parties*` | `party_extract` bound to the email's own booking |
| **Quote → accept online → deposit**: the quote emailed as a link; viewing, accepting (typed name) and the deposit invoice each reach Today; the 25% deposit invoice is emailed at once | Plumber, 2026-09-26 (Mark Hughes, QUO-1006 £2,960 → INV-1001 £740) | quotes tests | `quote_public`, deposit invoice on accept |
| **A customer moving their booking in time gets it moved in place**: same reference, the details kept, the reply confirms the new day | Plumber, 2026-09-26 (Tom, BK-1043 Tue → Thu) | `test_move_booking*` | `scheduling.move_booking` |
| **Out of hours, the owner says yes from the draft**: 👎 on the draft, "offer him Sunday morning out of hours at £140" → the redraft holds Sunday morning at £140, releases the standard hold, and keeps Monday as the standard alternative | Plumber, 2026-09-26 (Ben Carter, BK-1047; first try 22:30 lost the words, fixed 955e80f) | `test_concierge_fix.py::test_a_redraft_carries_the_owners_words` | fix-a-draft redraft → `owner_instruction` |

## Dependants, gates and documents

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| A gated expiry (vaccination, MOT, certificate) must cover the **whole booking**; a stay is checked to its departure, not only its arrival | Kennels, K1 (`b_1mQ36w5yg`), 2026-09-22 (f0a71e7) | `test_requirement_groups_gate_date.py`, `test_requirement_groups.py::test_a_stay_is_refused_when_the_expiry_lapses_part_way_through` | `requirement_groups.missing_for(until=)`, `scheduling.gate_until` |
| A gate refusal is explained to the customer, never booked round, never blamed on "Diary settings" | Kennels, 2026-09-21 (9d6fc9d) | `test_owner_confirms.py` | `pipeline._gate_gap`, agent rules |
| A date restated in **words** ("updated — card received") never overwrites a real date on record | Kennels, K1 take, 2026-09-22 (63c841a) | `test_requirement_groups.py::test_words_never_overwrite_a_real_date_on_record` | `scheduling._subject_gate` |
| An attached PDF is **read**: labelled ("Vaccination record"), linked to its dependant, dates taken as the day it *lapses* | Kennels, K1, 2026-09-22 (568a8bc) | `test_document_read.py` | `dependants_extract.read_documents`, `documents.document_text` |
| From a document: an **empty** field fills itself, a **different** value asks the owner, a **matching** value asks nothing | Kennels, K1, 2026-09-22 (b4931db, f2fca69) | `test_document_read.py::test_from_a_document_new_facts_fill_in_and_only_a_change_asks`, `test_document_hold.py::test_a_read_that_matches_the_record_asks_nothing` | `dependants_extract.plan(confirm_all=)` |
| An email carrying a card is **held with no draft** until the card is read, and until the owner confirms any change it asks for; one confirm writes the reply once | Kennels, K1, 2026-09-22 (d2ee0d5) | `test_document_hold.py` | `pipeline` document hold, `release_document_hold` |
| The held email shows live as a **document card** in the thread (file link, label, new version, from → to, Use it) | Kennels, K1, 2026-09-22 (ac46774, af881ac) | `test_thread_decision.py::test_a_reply_waiting_on_a_document_shows_the_document_card_not_a_draft` | `_thread.html`, `dashboard._doc_hold_for` |
| The reply written after "Use it" shows the AI-writing bubble and its steps | Kennels, K1 take, 2026-09-22 (2dfe4b3) | `test_document_hold.py::test_the_thread_shows_the_held_reply_being_written` | `pipeline._write_held_reply` |
| A progress ladder gates a service: below the level (or no level) is refused and explained | Swim school run #7, 2026-09-05; kennels ladder built 2026-09-22 (8ca157a), **not yet proven on a kennels film** | `test_ladders.py` | `src/app/ladders.py`, `scheduling` |

## Drafting and sending

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| Thumbs-up answers the moment the email is out; CRM and calendar work runs after | Kennels, 2026-09-22 (6660c3e) | `test_send_is_instant.py` | `dashboard` send route, `_after_send_bookkeeping` |
| Drafting answers after one decision turn, not a long tool loop (two-phase drafting) | Kennels, 2026-09-22: 13 turns → 3 | — **gap** | `agent.READY_TOOL` |
| Three unsent drafts pause a contact; five auto-ignore; a clear release | All types, 2026-07-26 | `test_draft_suppression.py` | `src/app/suppression.py` |
| A new tenant starts with drafting held until the owner releases it | All types, 2026-09-01 | `test_draft_hold.py` | `pipeline._cfg_draft_hold` |
| **The draft says what goes out with it**: a confirmation that will carry a deposit invoice reads "Sends with a deposit invoice: £X for BK-…" under Draft ready, before the thumbs-up; nothing is raised until the send | Kennels, Little Paws, 2026-09-24 (Ellie / BK-1074 and Jess / BK-1075: £15.25 = 25% of £61 shown on the draft, then sent with the confirmation; approved sends timed 2.7 s on the server, send_timing traces 18:52 and 19:25) | `test_deposit_preview.py` | `deposits.preview_for_log`, `_thread.html` data-sends-with |
| **The balance is billed the day before a booking ends** (Getting paid › Bill the balance = draft): the booking's price less the deposit asked for, due on its last day, raised once, the owner told | Kennels, Little Paws, 2026-09-24 (BK-1075 ending 12 Nov: INV-1025 £45.75 = £61 − £15.25, draft, due 12 Nov — run via /rig/balances) | `test_payments_settings.py` | `src/app/jobs/raise_balances.py` |
| **Only what the business told it**: no fault diagnosis, no facts about other companies, no outside recommendations unless the knowledge says so (rule 2b); a reply that slips is sent back once to take it out | Plumber, Hartwell & Daughters, 2026-09-26 (Priya Shah, Vaillant fitted last April, losing pressure: first draft "usually points to a small leak… faulty pressure relief valve", "their own engineers"; after 12b1234 + c0584bd the trail shows the guard firing and the redraft only refers her to Vaillant first, as the Warranty rule says) | `test_draft_says_only_what_it_knows.py` | `agent._unsourced_bits`, `_UNSOURCED_NUDGE`, prompt rule 2b |
| **No timing without the diary**: a reply that says when the business can come ("plenty of slots", "as soon as next week") has checked the diary in that draft, or is sent back to check or drop it (rule 2c) | Plumber, Hartwell & Daughters, 2026-09-26 (Tom Reeve, new boiler: first draft "plenty of availability… as early as next week" with no tool call; after c0584bd the redraft called check_availability, saw Mon 28 am/pm free with 2 places each, then offered a survey "as soon as next week", free, quote after, deposit on acceptance) | `test_draft_says_only_what_it_knows.py::test_a_timing_claim_without_the_diary_is_sent_back` | `agent._TIMING_CLAIM`, `_TIMING_NUDGE`, prompt rule 2c |
| **A small knowledge base is read whole**: every note reaches the draft when the business has under 25 chunks / 9K characters, so the one rule that decides the answer can't be missed by ranking; the Grounded-on pills still show only real matches | Plumber, Hartwell & Daughters, 2026-09-26 (Leanne Porter, "do you cover Swindon?": first draft retrieved only "How a first booking works" and answered from the model's geography, plus Checkatrade; after 12b1234 "we cover Bath and within 15 miles, and Swindon is beyond that") | `test_draft_says_only_what_it_knows.py::test_a_small_knowledge_base_is_read_whole_but_the_pills_show_only_matches` | `knowledge.retrieve(whole_if_small)`, `pipeline._draft_sources` |
| **A weekday paired with the wrong date is sent back**: "Monday 29 September" when the 29th is a Tuesday is corrected before the owner sees it | Plumber, Hartwell & Daughters, 2026-09-26 (Rachel Stone's first draft; the redraft on 9fbe02d names Mon 28 / Tue 29 correctly) | `test_draft_says_only_what_it_knows.py::test_a_wrong_weekday_is_sent_back` | `agent._wrong_weekdays` |
| **Full-auto holds what the owner must see, and says why**: an escalate-list word or its variant ("complaining" → complaint), an upset customer, one of the owner's own "check with me" rules, a question the knowledge can't answer — each waits with the reason on the notification ("Held — your rule: Check with Dan before agreeing to any job over £1,000"; "Held — couldn't answer: whether we install air source heat pumps…") | Plumber, Hartwell & Daughters, 2026-09-26, full-auto with test rules, nine emails twice (first run: the £6,000 refit went out promising Dan would call, heat pumps got an invented "we don't offer"; after 5fe8220 + c07d9c1 all held with reasons) | `test_full_auto_holds.py` | `pipeline` auto gate + `_why_held`, `agent` owner_check / `_unsourced_bits`, `escalation_match` variants |
| **Full-auto still sends what it should, and the owner hears about the job**: a gas smell gets the emergency line at once and Today names the alert word (the owner's own "Always tell me when an email mentions" list since 2026-09-27 — Hartwell's holds gas smell, CO alarm); a vulnerable household raises "May need to come first" and the out-of-hours question even when the reply went out; a price match refused per a Never rule leaves "your rule applied" (Never rules only) | Same run (Joe: gas → sent + `gas_smell` (now `alert_words`); Lucy: dialysis → sent + `vulnerable_household` + `out_of_hours_ask`, no "closed on Sundays"; Tara → sent + `owner_rule`) | `test_full_auto_holds.py` | `pipeline._urgency_notes`, `urgency.alert_flag` / `rule_note`, `_is_never_rule` |
| **The agent reads photos**: a photographed fault code is read from the image ("the display is showing F28") instead of "I can see the display" with nothing seen; photos are fetched before drafting and read back for a redraft | Same run (Raj, F28 photo attached; first run claimed to see it without seeing it) | `test_full_auto_holds.py::test_photos_reach_the_model_as_images` | `src/app/photos.py`, `agent.draft_reply(images)` |
| **Photos both ways**: a reply carries photos/files (ticked from the record or taken there and then) and they show on our bubble; the job page keeps photos of the job; a freelancer's job sheet sends photos and a note back to Today | Plumber, 2026-09-26 (Sam's reply with a photo → Gmail has:attachment; BK-1022 upload; Jake → BK-1003 + "Photos from the job") | `test_photos_both_ways.py` | `dashboard._reply_files`, `/diary/{id}/photos`, `/j/{token}/photos` |
| **When the AI can't be reached the email still lands**: as "Draft failed" with the reason and Redraft, never a spinner and a vanished email | Plumber, 2026-09-26 (API credit ran out mid-draft; fixed a0ade74) | `test_model_outage.py` | `pipeline._draft_or_outage` |
| **After the job: a service's tasks start when the job is done, reach Today as they come due, and the agent answers from them**: "Send the customer the job photos — 2 days; Follow-up call — 5 working days" on a service → Mark the job done → two tasks due 29th Sep / 2nd Oct (working days skip the weekend); Today's card "Send the customer the job photos — due in 2 days"; the customer asks "have you sent the photos?" → "Not yet — … due to be done by 29th September", never "done" | Plumber, Hartwell & Daughters, 2026-09-27 (Nina Shaw, BK-1035; fixes found: UTC date on the page, a card without its customer, a card body without the task — 50141b3, c8b657f) | `test_after_job_tasks.py` | `src/app/after_job.py`, `pipeline._after_job_context` |
| **A question the business's knowledge can't answer is held, not guessed**: no reply is written, the thread names the missing fact, and the owner fills it in | Kennels, Willowbrook rig, 2026-09-02 (7 owners held on the vaccination-expiry gap, no draft); first gap e2e 2026-08-31 → 765b379. (Adding the fact then redrafting is not yet quoted as proven live.) | `test_draft_hold.py`, `test_thread_decision.py` | agent `deferred`/`missing`, pipeline knowledge hold, `email_log.knowledge_gap` |
| **The agent remembers the conversation**: each reply is written from the whole back-and-forth (quoted text stripped, our sent replies included), so round two recalls what round one said | Logistics pilot, 2026-06-10, Microsoft and Gmail round trips (round 2 recalled "3 pallets, collection from Manchester") | `test_conversation_memory.py` | `agent.strip_quoted` / `thread_messages` / `draft_reply(history=)` |
| **Our reply lands in the customer's own email thread**, and a new thread starts a fresh conversation (memory follows the provider's thread; no thread id → by contact) | Logistics pilot, 2026-06-10 (Outlook and Gmail round trips stayed in one conversationId / threadId) | `test_threading.py` | `db.get_conversation(thread_id=)`, `mailbox.send_reply` |
| **The thread shows what the agent actually did and what it drew on**: each tool call as a line with its real outcome (a refused hold reads refused), flipping to "Booked a diary slot · date · ref" on approval; "Grounded on" pills name the notes used | Email booking 2026-08-31 (BK-1056); Driving 2026-09-06; Plumber 2026-09-26 (only real matches shown) | `test_concierge_transparency.py`, `test_working_trail.py` | `src/app/working.py`, `email_log.draft_sources`, `dashboard._source_pills` |

## The Concierge (the owner's assistant, typed and voice)

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| Asking by a **dependant's name** finds its owner: "when does Mabel's vaccination run out?" → the owner's record → the answer from it | Kennels, Willowbrook rig, 2026-09-23 iOS voice (13:21 UTC: search "Mabel" → Daniel → record → "valid until 1 July 2027"), efb99ce | `test_voice_mishearing.py::test_search_contacts_finds_an_owner_by_dependant_name` | `concierge_data._search_contacts`, `db.crm_contacts_by_dependant_name` |
| "Let me check…" is **always followed by the check and the answer** in the same turn — never a promise left hanging. A reply that only announces a lookup is sent back once to make it | Kennels, Willowbrook rig, 2026-09-23 iOS voice (13:23 UTC: "Is everything okay with Meg Ashworth?" → contact + inbox → record → her invoices → "Mostly yes… INV-1008 £30.50 13 days overdue… other invoice paid Monday"). The send-back then FIRED live at 13:46 UTC: "Let me check the diary for Laura's meet and greet." with no lookup → sent back → search_contacts + list_bookings in the next round | `test_concierge_promise_and_memory.py` | `concierge.answer_business` (both loops), `_ANNOUNCE_NUDGE`, `portal_chat.announces_an_action` |
| **Every lookup serves the newest message**: when the owner changes subject, the earlier topic's lookups (and any offer they didn't take up) are dropped, and nothing already reported is re-fetched | Kennels, Willowbrook rig, 2026-09-23 iOS voice (13:24–13:25 UTC: "Who do I need to chase?" → then "Can you email Dan… vaccination card?" → only Dan's record / search / thread, no invoice list; this morning the same request pulled overdue invoices). Replay vs the real model: 2/4 → 0/8, 4bfada6 | `test_voice_mishearing.py::test_prompt_drops_an_untaken_offer_when_the_subject_moves` | prompt rule 12 `build_business_prompt` |
| **Interrupting with a new question drops the old one**: a question that got no answer before the next (the owner cut in with "Actually…") is marked abandoned in history, and only the new question is answered | Kennels, Willowbrook rig, 2026-09-23 iOS voice (14:19 UTC: "What quotes have I still got out?" → "Actually, can you tell me about Laura Finch's meet and greet?" → history carried the quotes question as abandoned → lookups and reply about Laura only). Before (13:34): both answered, invoices first. Replay vs the real model 3/4 → 0/6, 004f15e | `test_concierge_promise_and_memory.py::test_a_question_cut_off_before_its_answer_is_marked_abandoned` | `concierge.sanitize_history` (`ABANDONED_NOTE`) |
| A **full name finds a contact saved under part of it** (name "Laura", email laura.finch@… ← "Laura Finch") — each word may match the name or the email | Kennels, Willowbrook rig, 2026-09-23 iOS voice (13:59 and 14:13 UTC: "Laura Finch" → found → "meet and greet for Otis, Wed 30 Sept 1pm"; at 13:56 it said "I can't find anyone called Laura Finch"), 7f1b765 | `test_voice_mishearing.py::test_search_contacts_matches_a_full_name_across_name_and_email` | `concierge_data._search_contacts` |
| **Voice hears the business's own names**: the transcription is told the trade, the business and its customers' and dependants' names, so a question naming them comes through spelled right and is answered from the record | Kennels, Willowbrook rig, 2026-09-23 iOS voice (14:21 UTC: "What do we have on file for Daniel's dog Mabel?" exact → record → "seven-year-old Labrador… vaccinations to July 2027… Royal Canin senior… Metacam"), a584234. **Not a guarantee**: at 13:17 "Mabel" came through as "Fable" once (the owner's correction was heard) | `test_voice_mishearing.py` (hint content, captions carry none, a refused hint retries without) | `concierge_routes._transcription_hint`, `_mint_realtime_token` |
| **Mute is the mic in the orb and only mutes**: tap it → struck-through mic + ring pulse red, nothing new is heard; what was already said is still answered; tap again → green and listening. Nothing else is cleared or interrupted | Kennels, Willowbrook rig, 2026-09-23 iOS voice, used throughout the session's turns — observed by the owner (Kris: "it works fine"); mute is client-only, so there is no server trace | `test_voice_live_client.py::test_mute_silences_the_mic_and_keeps_the_conversation` | `voice-live.js` `setMuted` (track.enabled only), `.vl-mic` |
| An answer it looked up **stays grounded on the next turn**: each reply's lookups ride along in history, so "great, thank you" gets a plain acknowledgement — never "I haven't actually looked anything up" | Kennels, Willowbrook rig, 2026-09-23 iOS voice (13:22 UTC: history carried 1 lookup note → "You're welcome!"), 5fc0204 | `test_concierge_promise_and_memory.py` (history note + prompt rule) | `concierge_panel.js` `lookupsOf`, `concierge.sanitize_history`, prompt "EARLIER TURNS" |
| A **stay is in on every day it covers**: "which dogs are in on the 13th?" finds stays that began earlier and are still running, with when each arrives and leaves — never "nothing booked" because the stay started on another day | Kennels, Willowbrook rig, 2026-09-23 iOS voice (17:31 BST: "Which dogs are with us on the 13th?" → "Rufus… it's his last day, he leaves that afternoon… and Bella… through to the 26th"). Before (17:23): "Nothing is booked in the diary for the 13th", 918a2e0 | `test_concierge_stays_in.py` | `concierge_data._list_bookings`, `db.stays_running_into` |
| A **pet's details change on the pet**, through the same save as the contact card's form: "update Bella's feeding to 350g a day" → a card naming the dog, the owner and old → new, keeping the rest of the text → Confirm → only that detail changes, and the owner's timeline says what changed | Kennels, Willowbrook rig, 2026-09-23 iOS voice (18:15 BST: card "Update Bella (Hannah) — Feeding instructions: …300g… → …350g…" → Yes → Done; Bella's breed and jab date untouched; timeline "Bella: Feeding instructions set to … (was …) — by you, from the Concierge"). Before (17:42): it aimed the change at a customer field and promised a card that didn't exist, 5e78588 | `test_update_dependant.py` | `record_edits.save_dependant`, `plan_dependant_field`, `concierge_actions._stage_update_dependant` |
| A **card nobody answered waits as a chip** and comes back **rebuilt against today's data**: a card set aside by the next question shows as ⏳ …; a tap stages it afresh (one live card still), and a spoken yes runs it and **says the result straight back** | Kennels, Willowbrook rig, 2026-09-23 iOS voice (18:47 BST: "Put Bella's food back to 300g" → card → "what have I got to do tomorrow?" set it aside → chip → 18:56 tap → fresh card → Yes → "Done — …300g…" spoken; the old card marked resurfaced, the new one executed; Bella back to 300g, timeline line). b64c41c + fcb6967 | `test_concierge_waiting.py`, `test_voice_live_client.py::test_a_spoken_yes_is_answered_on_the_spot` | `db.list_waiting_proposals`, `/concierge/business/resurface`, `concierge_panel.js` waiting chips |
| A **spoken yes to the card or draft on screen always goes through**: it is checked against the card BEFORE any loudness or stray-word rule, so a quick or quiet "Yes." sends — and the exchange is saved, so the next question isn't read as still answering the old one | Kennels, Little Paws, 2026-09-24 voice test run 1.1 ("Email Daniel to say we're open bank holiday Monday" → draft → "Yes." heard 12:32:00, `voice_heard` sent/answer, email sent 12:32:01). 4b3ed47 + 77461f7 | `test_voice_live_client.py::test_nothing_heard_is_ever_thrown_away_in_silence`, `test_llm_hedge.py::test_an_exchange_the_phone_answered_is_saved`, `tests/replays/voice_replay.mjs` (one-word yes) | `voice-live.js` heardUtterance, `voice-turns.js`, `/concierge/voice/local` |
| A **plain thank-you is answered on the phone**: "Thank you." → "You're welcome." with **no model call**, and the exchange is saved to the chat | Kennels, Little Paws, 2026-09-24 test run 1.3 (12:51:09 `voice_heard` sent/courtesy; no `llm_calls` row; both lines in `concierge_messages`). d8522fa + 77461f7 | `test_llm_hedge.py::test_a_thank_you_is_answered_without_the_model` | `voice-live.js` isCourtesy / sayLocally |
| A **pause mid-question is one turn, never two and never doubled**: speech is put together by the speech service's own item ids, so a sentence split by a breath arrives whole, in the order spoken, and a late transcript can't be added twice | Kennels, Little Paws, 2026-09-24 test run 1.4 ("Which dogs are in? … On the 14th of October." — 2 segments, one turn, no salvage; answered from the diary: Bella, 12–26 Oct). 4b3ed47 | `tests/replays/voice_replay.mjs` (run by `test_voice_live_client.py::test_the_turn_replays_pass`) | `voice-turns.js`, `voice-live.js` socket events |
| **"Email [customer] to say…" by voice**: the Drafting agent writes it in the business's voice, it lands as a draft card on the voice screen and in the customer's thread, and she asks "Shall I send it?" — nothing sends until the owner's yes or 👍 | Kennels, Little Paws, 2026-09-24 test run 2.1 ("Email Hannah to say that Bella's stay is confirmed" → search_contacts → draft_email → "…shall I send it?"; 1.1 the same for Daniel). 8b45c8a | `test_concierge_voice_draft.py` (`test_a_new_email_is_composed_and_lands_as_an_owner_message`, `test_the_voice_screen_sends_through_the_threads_own_endpoints`) | `concierge_draft.py` draft_email, `concierge_panel.js` draft card |
| **"Send the email to [customer]" brings the waiting draft straight back**: the drafts already waiting ride along with the question (name, address, subject), so show_draft is called at once — no contact search — and the same card returns unchanged for a yes | Kennels, Little Paws, 2026-09-24 test run 2.3 (Hannah's draft set aside by "Has Meg paid?" → "Send the email to Hannah." → show_draft in round 1, 5.2 s → "Yes, send it." → sent 13:07:16). 972f20a + d8522fa | `test_concierge_voice_draft.py::test_an_existing_draft_comes_back_on_screen_unchanged`, `test_llm_hedge.py::test_the_voice_note_names_the_drafts_already_waiting` | `concierge_routes._voice_note`, `concierge_draft.show` |
| **"[Owner] asked to keep [pet] one more night" extends the stay by voice**: a card with the new collection, the nights, the room checked and the price; the owner's yes changes the booking in place and, when the stay was already invoiced, raises a **draft** invoice for the extra night only — the original invoice is never touched — and a note to the customer goes to approvals | Kennels, Little Paws, 2026-09-24 test run 3.1 ("Hannah asked to keep Bella one more night" → change_stay card BK-1038 26 → 27 Oct → "Yes." → "Done — … 15 nights. A draft invoice for the extra £30.50 is ready (INV-1019)."). 0777a42 + b7202e0 (owner side) | `test_stay_date_changes.py`, `test_llm_hedge.py::test_a_confirmed_stay_change_does_not_wait_for_the_customer_note` | `record_edits.plan_stay_change` / `apply_stay_change`, `concierge_actions` change_stay |
| **"Actually she's going home on the original day" shortens the stay back, and the extra night's draft invoice is cancelled**: a card back to the original collection; yes → the stay's price follows (£457.50 → £427), the extra-night DRAFT the extension raised is cancelled and "Done" says so; the note about the extension that was never sent is retired, and **no new note is written** — the customer still has these dates | Kennels, Little Paws, 2026-09-24 test run 3.1→3.2 (13:34 extend → INV-1020 £30.50 draft → 13:35 back → INV-1020 cancelled; re-run 13:45–13:47 with 1ce82ed: "The stay is now £457.50" + INV-1021 → back to the 26th → INV-1021 cancelled, the waiting note retired, none written, £427). 6eda8fa + 1ce82ed | `test_stay_date_changes.py::test_apply_writes_the_span_the_words_the_price_and_the_lines`, `test_concierge_waiting.py::test_a_newer_stay_note_retires_the_one_still_waiting` | `record_edits.apply_stay_change`, `db.extra_night_drafts`, `db.retire_pending_owner_messages` |
| **"Whose vaccinations run out in the next six months?"** lists every dependant whose expiring document runs out in that window, soonest first, each with its owner, and says whether any blocks an upcoming booking | Kennels, Little Paws, 2026-09-24 test run 4.1 (list_expiring → Bramble (Graham) 1 Jan, Bean & Lola (Priya) 1 Feb, Otis (Emma) and Pepper (Ellen) March; "none of them block an upcoming booking"). 850c801 | `test_concierge_expiring.py` | `concierge_reads.list_expiring` |
| **"Ask [owner] for [pet]'s new vaccination card"** puts a renewal card up on the first ask — the email to the owner written in, "Shall I?" — and the owner's yes **sends it from the business's mailbox** (the card is the approval); it checks the record first and says so when the document on file is still current | Kennels, Little Paws, 2026-09-24 test run 4.2 / 4.2b (Bella valid to Sep 2027 → it asked before chasing; Bramble → card on the first ask → "Yes, please." → "Sent — asked Graham Pryce for Bramble's up-to-date Vaccinations", 13:10:28). 850c801 + 81f98a8 | `test_concierge_expiring.py::test_the_card_asks_the_owner_and_says_whats_on_file`, `test_llm_hedge.py::test_a_change_comes_with_its_card_in_voice` | `concierge_actions` request_renewal |
| **"Block [day]" closes the diary by voice, and the card lists what's already on it** — including a stay that began earlier and runs through the day; those bookings stay as they are. **"Unblock [day]" reopens it** with its own card, saying which of the days asked for were blocked | Kennels, Little Paws, 2026-09-24 test run 5.1 ("Block Sunday the 11th" → card listed BK-1017 Rufus, staying from the 9th → yes → blocked, "1 booking … still needs moving or cancelling"; "Unblock the 11th" → Diary reopen card → yes → open again). ed26278 + cdd58e6 | `test_llm_hedge.py::test_a_block_card_lists_a_stay_already_running_through_the_day`, `::test_unblock_reopens_only_the_days_that_were_blocked`, `test_concierge_pass1_batch.py::test_stage_block_lists_the_bookings_it_strands` | `concierge_actions` block_date / unblock_date, `db.stays_running_into` |
| **"Which invoices are overdue?"** answers from the invoices themselves: who, how much, how late, and how many reminders have gone — and offers to chase | Kennels, Little Paws, 2026-09-24 test run 5.2 ("Just one overdue invoice — Meg Ashworth owes £30.50, due 10 September, 14 days overdue. One reminder has already been sent. Want me to chase her again?" — matches the rig: INV-1008 the only overdue of nine open). | `test_llm_hedge.py::test_overdue_invoices_are_the_late_ones_with_how_late_and_reminders` | `concierge_data._list_invoices` |
| **"Delegate the next meet & greet to Em"** puts a person from the team on a job, by voice: one diary lookup, the "On the job" card, 👍, and the job is theirs. It matched on the booking's description when its kind said otherwise, and said so | Kennels, Little Paws, 2026-09-24 (17:37: "Delegate the next meet and greet to Em." → list_bookings → card "Put Em on Meet & greet and trial night for Rufus (BK-1010), 28th Sep 26", 7.1 s, schema warm → 👍 17:41 → booking_people row; Em's Diary and her Concierge lookup for the 28th both return BK-1010, which is booked as a stay and so wasn't hers by kind). 3520768 → 62eec28 | `test_job_people.py` (card, confirm, owns_booking, list_bookings `person`, the parser keeps `person`) | `concierge_actions._stage_assign_person`, `job_people`, `people.on_booking` |
| **A card outlives the app being closed and the phone locked** (test run 6.1): reopened on the Concierge as Ended, the card still on screen, 👍 ran it | Kennels, Little Paws, 2026-09-24 (the assign_person card above: staged 17:38, the app closed + phone locked, reopened, 👍 → executed 17:41) | — (live proof; the card is the server's pending proposal, re-read on open) | `concierge_panel.js` waiting/stage, `concierge_proposals` |
| **The morning brief scrolls on Today, and a tap opens the Concierge with the brief as her latest message and a "Yes please" chip for the question she ended on** (Pro + Concierge; without the tier the tap goes to the Inbox's waiting drafts) | Kennels, Little Paws, 2026-09-25 on Kris's iPhone (a /rig/brief send, "Afternoon. While you were out, Jess has a balance ready to send, and Jess, Ellie and Sophie Lane have quotes drafted … Want me to start with the drafts?" → the tap opened the Concierge with "Yes please"). 233d761 + b1ae595 + 6def665 | `test_today_header_row.py`, `test_morning_debrief.py::test_concierge_page_answers_the_question_she_ended_on` | `dashboard._todays_brief`, `home.html` data-brief-strip, `debrief.brief_ask` |
| **What the brief tells you is the owner's choice**: the cog on the newest brief's bubble saves the topic list, and the next brief says only those topics (her own work, "What I've prepared", is off until chosen) | Kennels, Little Paws, 2026-09-25 on Kris's iPhone (cog → What I've prepared on → "Saved ✓" → tenant_config.debrief_topics gained 'prepared' → the next /rig/brief added "Jess has a balance ready to send, and Jess, Ellie and Sophie Lane have quotes drafted", absent from the brief before it). 7ac8b1c + 113eda6 | `test_morning_debrief.py::test_topics_filter_what_she_says`, `::test_the_cog_saves_only_known_topics_in_order` | `debrief.TOPICS` / `apply_topics`, `dashboard.save_brief_topics`, `_concierge_panel.html` data-cz-brief-cog |
| **A brief that lands while the Concierge is open appears by itself**: the live stream's morning_debrief notification makes the open panel check for a newer brief and reload its conversation (also on coming back to the front; never under the voice screen) | Kennels, Little Paws, 2026-09-25 on Kris's iPhone (the Concierge open, a /rig/brief at 14:53:49 UK appeared without a touch; the attempt before this fix, open-only, did not). 113eda6 + 2e0c103 | `test_morning_debrief.py::test_an_open_concierge_picks_up_a_newer_brief_and_buttons_sit_tight` | `live.js` 'notification' → 'blam8:brief', `concierge_panel.js` checkForNewBrief |
| **The Concierge talks to the person asking, not about them, and refuses what isn't theirs before looking anything up** | Kennels, Little Paws, 2026-09-24 View as Em (staff, no "add and move bookings"): "Block the 12th" → no lookups, no card, 5.8 s (was 3.0 s and a card, then refused) | `test_view_as.py::test_the_concierge_talks_to_the_person_and_knows_what_they_may_do` | `concierge_actions.asker_note` |
| **A new business is walked through setup by the assistant**: it fills the real sign-up form from the conversation, then announces the next settings page one step at a time; nothing is saved until the owner's own Save | Fresh sign-up 2026-08-02 driven through the co-pilot (onboarding e2e) + the settings hand-off watched e2e | `test_setup_handoff.py`, `test_settings_recommend.py` | `concierge_routes` /onboard /setup-status, `setup_handoff.py`, `settings_recommend.py` |
| **Several separate jobs in one message become a task list worked in the background**: "on it" at once, each job its own turn, a change that needs a yes waits as a card without replacing the one on screen | Kennels, Little Paws, 2026-09-25 (typed and voice: 4 tasks → 1 done, 3 waiting; voice turn 4.2–6.5 s; 12/12 lists in the phrasing test) | `test_concierge_tasks.py` | `src/app/concierge_tasks.py`, Concierge rule 10 |

## People and jobs

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| **A freelancer or helper put on a confirmed job is sent the job sheet at once**: no login, an email on their People row → an email from the business's mailbox with when (an arrival window as its window), what, where, who's there, the notes and a private link; the job page shows where the sheet has got to | Plumber, Hartwell & Daughters, 2026-09-26 (voice Concierge "put Jake on Sarah's job" 11:36:33 → job sheet emailed to Jake Morris 11:36:34, `job_sheet` event; the rig's own copy filed as automated, never answered). Wording fix 07ce34e: "08:00–10:00" → "morning (arrive 08:00–12:00)" without a false CHANGED | `test_job_sheets.py` | `job_sheets.reconcile` / `soon`, `concierge_actions._exec_assign_person` |
| **From the job sheet, On my way tells the customer and the owner, and Done tells the owner — one tap, once**: On my way sends the customer the on-my-way message with the arrival time and the person's name, and the owner gets "Jake Morris is on the way"; Done gives "Jake Morris has finished"; the owner's job page reads "sheet sent by email 11:36 · opened · on the way 11:41 · done 11:46". Repeats are refused (the tap claims before it sends) and the buttons grey out | Plumber, Hartwell & Daughters, 2026-09-26 on Kris's phone (/j/… opened 11:40; On my way → Sarah emailed "arriving in about 30 minutes (around 12:11)"; Done 11:46 tapped several times → ONE team_job_done). ⚠ Before 1c52cdd six taps on On my way sent six emails; the claim fix is proven on Done, and on On my way by test only | `test_job_sheets.py::test_a_second_tap_sends_nothing`, `::test_the_link_shows_the_job_and_the_taps_tell_the_office` | `job_sheet_public`, `db.claim_job_sheet`, `on_my_way.send` |
| **A person joins by invitation link and gets only the doors their role gives**: the invite shows business, role and doors before sign-in; they sign in with their own Google and are bound at that role | Kennels, Little Paws, 2026-09-13 (Em accepted → "Em · Staff · Today, Diary"; a6a8f44) | `test_people.py` | `/join/{token}`, `db.accept_member_invite`, `require_page` |
| **The Agent Log names who did a thing by hand, and never names a person for the agent's own work**; it can be filtered by person | Kennels, Little Paws, 2026-09-14 (an invite row carried the owner's chip; `?who=` both ways) | `test_actor.py` | `src/app/actor.py`, `db.log_agent_event` |

## Filming and publishing (the tooling, not the product)

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| Every export is OCR-scanned for real names/addresses before it goes up | K4, K1, 2026-09-22 | — **gap** (tool, used by hand) | `tools/video/redact_check.py`, `publish.py --dry-run` |
| Covers show the trade + hook, fit any width, and keep everything inside the Shorts grid tile | K4, K1, 2026-09-22 | — **gap** | `tools/video/thumb.py` |

---

## Older proofs: logistics and modules (June–July 2026, not re-run since the 2026-09-05 core-only rule)

| Behaviour | Proven where / when | Guard test | Code |
|---|---|---|---|
| **A business with several mailboxes gives each its own voice and knowledge, and replies from the mailbox that received the email**; mail between its own addresses is drafted, never auto-sent | Logistics pilot, 2026-06-10 (Orders desk on Gmail full-auto + Consultancy desk on Outlook draft-only; approvals sent from the right mailbox; downgrade blocked with 2 mailboxes). Not proven: auto-send to an external sender, per-mailbox disconnect | `test_multi_mailbox.py`, `test_inbox_by_mailbox.py` | `db.effective_config`, `pipeline.draft_for_email(mailbox_id)` |
| **When a cancellation frees a vehicle, the planner proposes the move and nothing changes until approved** (auto-applies only same-day swaps when the setting is on) | Logistics pilot demo week, 2026-06-11 (cancel → "Frees the 7.5t box" proposed → approved atomically; auto-apply applied itself) | `test_planner.py`, `test_diary_split.py` | `src/app/planner.py` |

## Proven 2026-09-29 (Hartwell rig re-checks of the 27–28 Sep builds)

Added as its own section so the line-numbered VB references above stay put.

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| **A Concierge draft to a customer can't word a held/proposed booking as booked**: it is held for owner review with the reason ("status is proposed, not confirmed… say it is pencilled in"), nothing queued; a confirmed booking's draft queues normally | Plumber, Hartwell rig, 2026-09-29 (typed Concierge: Ann Fowler BK-1015 proposed → held with reason; Nina Shaw BK-1035 confirmed → reminder drafted and queued). The mid-draft cancellation case is not proven live | `test_concierge_booking_claims.py` | `concierge_booking_claims`, one corrective rewrite then hold |
| ⚠ **Accepting the Concierge's own "pencilled in" offer never dead-ends**: a held (booked-wording) draft is reworded once to provisional wording by `show_draft`, or the hold tells the model to call `draft_email` again with pencilled-in wording and names the diary as the way to confirm; a held NEW email leaves no empty pending row on Today. Built 2026-09-30 from Kris's Ann Fowler transcript; NOT yet re-proven live on the rig | — (not yet run live) | `test_concierge_booking_claims.py::test_a_hold_offers_both_ways_forward_not_a_dead_end`, `::test_show_draft_rewords_a_held_draft_instead_of_dead_ending`, `::test_show_draft_that_cannot_be_reworded_holds_with_the_way_forward` | `concierge_draft.show`, `concierge_draft._hold_result` |
| ⚠ **Confirm first, then the email**: asking the Concierge to tell a customer they're booked when the booking is only `proposed` (a held time, waiting on the business) offers ONE card "Confirm BK-xxxx and email …" (typed and voice); yes confirms it through the Diary's own confirm, then drafts/queues the email for approval, and a failed confirm queues no email. A past date is a move-first hold, an offered slot keeps the pick-a-time wording, and `show_draft` never resurfaces an older draft after a hold. Built 2026-09-30 (docs/plan-concierge-confirm-first.md); NOT yet proven live on the rig | — (not yet run live) | `test_concierge_confirm_first.py`, `test_concierge_booking_claims.py` | `booking_confirm.confirm`, `concierge_actions._stage/_exec_confirm_booking`, `concierge_booking_claims.classify_hold/repair_action`, `concierge_draft._hold_result` |
| **A customer can't add a service to an existing booking through the portal**: it says so plainly and offers an owner hand-off; no success claim, no write | Plumber, Hartwell rig, 2026-09-29 (portal as Nina, BK-1035 confirmed: "I can't add a service to an existing booking through this system… I can pass the request to the business"; booking identical before/after, total bookings unchanged) | `test_portal_subjects_guard.py::test_add_request_is_unsupported_through_real_dispatch_without_writes`, `::test_portal_loop_relays_unsupported_add_and_corrects_false_success` | `portal_data.execute`, `portal_chat.answer_portal` (add tool removed) |
| **A stale settings save is refused, not applied**: saving the diary settings with an out-of-date revision returns "These settings changed. Reload before applying your changes" and writes nothing | Plumber, Hartwell rig, 2026-09-29 (POST `/app/settings/scheduling` with `booking_revision` 0 against revision 1 → 422; revision and `updated_at` unchanged) | `test_no_defaults.py::test_stale_confirmation_is_refused`, `test_booking_profile.py` | `booking_policy.apply_settings`, `dashboard.save_scheduling_settings` |
| **Picking one of two offered slots books it and releases the other**: "Wednesday morning works" → BK-1080 proposed with the right date, window and price; BK-1081 cancelled | Plumber, Hartwell rig, 2026-09-29 (Priya, leaking valve, configured diary) | `test_booking_profile.py` | typed booking profile → office hold executor |
| **Owner out-of-hours redraft via the Concierge** (re-proof of the row at line 58): "out-of-hours visit Wed 30 Sep at 6:30pm for £120, keep the daytime option" → the redraft carried the time and price, kept both offered holds (BK-1080/1081) unchanged with no duplicates, and did not claim the evening slot was reserved | Plumber, Hartwell rig, 2026-09-29 | `test_concierge_fix.py::test_a_redraft_carries_the_owners_words` | fix-a-draft redraft → `owner_instruction` |
| **A diary-checked availability summary names only days the diary returned** (re-proof of line 85): "what availability this week?" → diary returned Wed–Sat only (Tue past cut-off); the draft named exactly Wed–Sat, Sunday closed, no Monday/Tuesday claim. An absent interior day was not tested live | Plumber, Hartwell rig, 2026-09-29 (Tom Reeve) | `test_draft_says_only_what_it_knows.py`, S1b-fix availability tests | `agent._unsupported_availability_days` |
| A **full name finds a contact saved under part of it** (re-proof of line 107, live data): contacts saved as "Joe", "Tara", "Mark" are found by "Joe Knight", "Tara Moss", "Mark Ellis" | Plumber, Hartwell rig, 2026-09-29 | `test_voice_mishearing.py::test_search_contacts_matches_a_full_name_across_name_and_email` | `db.crm_contacts_by_known_name` via `concierge_data._search_contacts` |
| ⚠ **A question the knowledge can't answer** (line 94) — 2026-09-29 rig re-check is PARTIAL: the gap was named (`knowledge_gap`, "Deferred") and no refusal invented, but a holding reply ("I'll flag your question for one of the team") was still written, where line 94 says no reply is written. Work-present and work-excluded variants not run. Open decision: accept the honest holding reply or hold strictly | Plumber, Hartwell rig, 2026-09-29 (Ruth Allen, wet underfloor heating) | — | agent `deferred`/`missing`, pipeline knowledge hold |

Not yet proven live from these builds: the document "Use it" reply (no rig tenant has a document-gated requirement), S2a's unresolved-setup handoff and second-worker-on-old-revision, the Concierge voice picker (needs a real device), and a cancellation landing mid-Concierge-draft.


## Proven 2026-09-30 (film 3 "Getting started": a first sign-up on a clean rig, one sitting)

Evidence for every row: the real take `gs-take` (21:27–22:07 UTC) on a business created by the real Google sign-in (tenant `a16ab77c`, no prior data), watched and reported by the BLAM8 thread; the rehearsal before it on tenant `2055fb28` found the defects the guards below pin. Rows say what the owner saw; product words only.

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| **A new business goes from first sign-in to its first confirmed booking in one sitting** (re-proof of line 131 end to end): sign-in, a four-turn interview that fills the real form, the inbox connected, the voice learned from sent mail, knowledge 8 of 8 from four plain messages, the diary card applied, the checklist saved, sending mode chosen, then the first enquiry drafted in 46 s with the price from the note and the parking rule, details asked for, the postcode asked for, and "BK-1001, tomorrow morning" confirmed on the Diary | Plumber, fresh tenant `a16ab77c`, 2026-09-30, film 3 real take | `test_setup_handoff.py`, `test_onboarding_review_0930.py` (the first-enquiry rules), `test_settings_recommend.py` | onboarding wizard, `concierge_routes` /onboard, `pipeline`, `scheduling._missing_info`, `agent.py` reserve nudge |
| **"Use recommended settings" then Save leaves a diary that can book**: the card sets each gated booking setting it fills (capacity, working days, opening hours) to "Apply value" and ticks its confirm, and fills the only timezone offered; Save applies them and the page reads ready. Rehearsal: the same steps left all four "Not set yet" and the diary unable to book | Plumber, `a16ab77c`, 2026-09-30 (`compile_policy` ready True after the owner's Save; rehearsal `2055fb28` ready False) | `test_settings_recommend.py::test_the_card_opens_the_booking_gates_it_fills`, `test_diary_settings_save.py` | `concierge.js` pfOpenGates, `booking_policy.apply_settings` |
| **A pre-filled first-run checklist can be accepted as it is**: the booking-details page keeps its save button in view until saved once ("Looks right — save & activate scheduling"); after that the bar appears only on a change | Plumber, `a16ab77c`, 2026-09-30 (step 6 done without a pointless edit) | `test_intake.py::test_fresh_intake_page_keeps_its_save_bar_in_view` | `diary_intake.html`, `dirty_save.js` data-save-always |
| During guided Diary setup the native checklist saves inline and returns to the same question. Saving the checklist preserves scheduling activation and booking mode. | Guided Diary onboarding | `test_guided_setup_browser.py`, `test_setup_forms.py` | `diary_settings.html`, `dashboard.py` |
| **The voice preview never says when the business is free**: the "here's how I'll sound" sample answers an availability ask by saying it will check the diary and come back (re-proof of line 85 on the one reply written before any diary exists) | Plumber, `a16ab77c`, 2026-09-30 (learned from 65 sent emails; rehearsal sample said "next week is looking reasonable") | `test_voice_learning.py::test_generate_sample_never_claims_availability`; agnostic render `model-voice-sample` | `voice_learning.generate_sample` |
| **Set-up cards and "Kept for later" lines read in the owner's words, not stored codes**: "Working days: Monday to Saturday", "Bookings: morning and afternoon windows", "Repeat bookings: yes / monthly, every six weeks and quarterly", an out-of-hours row as a sentence with its prices, a diary row named by its kind ("service Emergency"); a value with no words prints as before | Plumber, `a16ab77c`, 2026-09-30 (the card applied as shown; rehearsal printed "Windows: ampm", "Recurring enabled: 1", pipe rows) | `test_settings_recommend.py::test_display_says_a_diary_code_in_words`, `::test_display_says_a_pipe_row_as_a_sentence`, `test_setup_held.py::test_describe_says_a_stored_code_in_words` | `settings_recommend.words/display`, `setup_held.describe`, `concierge.js` readLine |
| **The set-up assistant opens on its latest message's first line**: a long welcome reads from the top; a live reply pins the same way; a pending reply still scrolls to the bottom | Plumber, `a16ab77c`, 2026-09-30 (BLAM8 measured scrollTop 66 → 4 on the live page) | — gap (widget behaviour, by eye) | `concierge.js` renderAll/pinToTop |
| **The Knowledge step carries no third-party pointer** (the "Coming from Xero?" card lives under Settings → Bring your data) | Plumber, `a16ab77c`, 2026-09-30 | `test_onboarding_clarity.py::test_knowledge_step_carries_no_switcher_pointer` | `onboarding/knowledge.html` |

Built from the real take's footage but NOT yet watched live (guards only): Today's "Out of hours?" ask settles for a customer the moment an approved reply confirms their booking (`test_out_of_hours.py::test_a_confirmed_booking_settles_todays_out_of_hours_ask`, `db.settle_out_of_hours_ask`); the walk-through return pill rides under the header on a thread instead of over the draft (`test_inbox_tour.py`); dependants, same-day and pipeline-stage rows in words (`test_display_says_a_pipe_row_as_a_sentence`). Open: the "three more to go: payment terms, safety conditions" copy slip is model prose, unfixed.


## Proven 2026-10-01 (MOT and service garage: a joint walk and two headless rounds on fresh sign-ups)

Evidence for every row: `docs/e2e-run-garage-2026-10-01.md` (BLAM8 thread: the walk, the re-run on rev 2f04fbd, round three on revs c56ff93 → 7471262, tenants `0db65136`, `e5aa2561`, `c25efdc3`), each row read by Master from `llm_calls`, `agent_events` and the saved rows. Product words only. What the rounds found and did NOT fix is in `docs/plan-setup-assistant-fixes.md`.

| Behaviour | Proven on | Guard | Surface |
|---|---|---|---|
| **A deposit that depends on the value, taken of the ticked lines only**: Getting paid holds "over X ask N%, of the ticked lines"; a quote with one ticked line (280.00), an unticked line and an optional line read "Deposit on acceptance: 50% of £280.00"; the customer unticked the optional line and the base stayed 280.00; acceptance minted a deposit invoice of £140.00; converting netted it off ("Less deposit invoiced" −140.00) leaving £252.50, with the optional line absent | Garage, `c25efdc3`, 2026-10-01 (QUO-1004 → INV-1001 paid → INV-1002; rows read: quote 327.08 / 65.42 / 392.50, base 280.00) | `test_deposit_by_value.py` (40) | `invoice_config.deposit_percent_for`, `deposit_rules`, `quotes.deposit_base`, `quote_lines.counts_to_deposit_rule`, `quoting.deposit_net_amount` |
| **A business whose prices already include VAT is never charged VAT on top**: with "My prices already include VAT" chosen, a document's total equals its lines and VAT is carved out ("Total £45.00 (includes VAT £7.50)"; £392.50 includes £65.42; a £140.00 deposit includes £23.33); a quote made before the choice keeps the basis it was made under | Garage, `c25efdc3`, 2026-10-01 (QUO-1002 37.50 / 7.50 / 45.00; QUO-1004; INV-1001 116.67 / 23.33 / 140.00; INV-1002 210.42 / 42.08 / 252.50; QUO-1001 left at its old basis) | `test_prices_include_vat.py` (35) | `invoice_config.split_vat`, `prices_include_vat` on settings, quotes and invoices, `quoting.amount_as_written` |
| **A date that lapses reminds and never refuses** (first live proof of the recall): a subject with a dated field due within its recall window and nothing booked raised ONE Today card ("Nothing booked for … yet"); a subject already booked and one outside the window raised none; once slots were offered the card did not come back | Garage, `c25efdc3`, 2026-10-01 (three vehicles on two customers; sweep for the rig tenant only) | `test_dependant_recall.py` | dependants expiry sweep, Today |
| **Several subjects on one customer, each with its own dated record**: two vehicles read from one email onto one customer, each with its own due date; a symptom said in a later email was saved onto the right vehicle | Garage, `c25efdc3`, 2026-10-01 (LM19 FOX and TM17 FOX; "known faults" on the first) | `test_run10_batch.py`, `test_settings_recommend_dependants_fields.py` | `requirement_groups`, `dependant_extract` |
| **A first enquiry that lacks details gets questions, not times**: no day, time or slot is offered until the booking details are in, on the first draft with no redraft loop (re-proof of line 85 on a new business type) | Garage, `c25efdc3`, 2026-10-01 (9544f7d2) | `test_onboarding_review_0930.py` | `scheduling._missing_info`, `agent.py` reserve nudge |
| **An email that needs a fact the business hasn't given is held for the owner**, with what is missing named, and no price invented | Garage, `c25efdc3`, 2026-10-01 (be51d8f3: "Waiting on: tyre price…") | `test_draft_says_only_what_it_knows.py`, `test_draft_hold.py` | drafting gates, knowledge gap hold |
| **The website reader reads every distinct page and keeps every rule**: a nav link to the home page's index file no longer costs a page; the notes carried the payer/authoriser rule, the extra-work rule, the road-test rule and the service intervals that earlier rounds lost | Garage, `c25efdc3`, 2026-10-01 (8 pages → 16 notes; rounds 1 and 2 lost a page and three rules) | `test_kb_website_canonical.py`, `test_setup_prompt_wording.py` | `kb_website.discover_links`, the reader prompt |
| **Applying a recommendation keeps every scoped service and a "one of" field's options**: a checklist row scoped to several services lands with all of them and its remember setting; a field typed as a list lands as "One of" with its options, which survive a page save | Garage, `e5aa2561` and `c25efdc3`, 2026-10-01 (DOM read after apply; saved rows) | `test_walk_fixes_fill.py`, `test_dependants_dropdown_options.py` | `concierge.js` fill, `requirement_groups.parse_editor_form` |
| **Set-up resumes at the furthest step reached**: opening an app page from the Knowledge step returns to Knowledge, and the hand-offs are not re-announced | Garage, `c25efdc3`, 2026-10-01 | `test_onboarding_resume_step.py` | `onboarding.home` |
| **The voice step sorts what it hears**: writing instructions land one per line in the voice notes, the tone is a few words, and an "every reply must…" rule is held for Knowledge with the reason said; the interview does not ask for a website already on the page | Garage, `c25efdc3`, 2026-10-01 | `test_setup_prompt_wording.py` (wording; the behaviour is the model's) | onboarding prompts |
| **No payment terms are printed for a business that set none**, and mail the provider sends because of the connect is not counted as "from before BLAM8" | Garage, `c25efdc3`, 2026-10-01 (terms box empty; "Brought in 0 of 1") | `test_no_default_payment_terms.py`, `test_backlog_counts_real_mail.py` | `invoice_config` defaults, `backlog.count_rows` |
| **A quote with nothing on it cannot be sent, and a quote mixing ticked and unticked lines saves its lines** (found live the same day: the first such quote lost its lines and was sent with a total and no rows) | Garage, `c25efdc3`, 2026-10-01 (QUO-1003 broken on rev 9335731; QUO-1004 whole on 7471262, rows read) | `test_deposit_by_value.py::test_a_bulk_insert_of_lines_always_has_uniform_keys`, `test_quote_send_needs_lines.py` | `db._quote_line_rows`, `quote_send.send_quote_email` |

Built on 1 Oct from these rounds but NOT yet watched live (guards only): the owner's words carried on every fix and fix mode staying with the draft's page (`test_fix_mode_direction.py`); a redraft withdrawing the stale auto-drafted quote (`test_stale_auto_quote.py`); the card cleaner rejecting an over-long row instead of cutting it (`test_card_cleaner_stopgaps.py`); whole-address redaction in the recorder (`test_recorder_redaction.py`).

Seen and NOT fixed (do not assume): the assistant's first diary card starts from a keyword recipe and varies run to run; its prose can claim what the card does not hold; a redo can drop or change a setting it was not asked to; a reply can tell a customer a held day is wrong while the hold stays; two subjects in one email share per-booking details, and a payer named for one job was offered on another; the invoice due date falls back to 14 days whatever the terms say; a date that should remind was proposed as "confirm" rather than "expires".


## Known gaps and open edges (not yet proven — do not assume)

- **Built, tested, never run live (confirmed 2026-09-27 clean-up pass — guard tests all pass):**
  - **SMS channel + missed-call text-back** (3455940): locked until Twilio credentials + a UK number exist; shows "Coming soon". Guard `test_sms_channel.py`.
  - **The five OSes** — Assets (A–D), Events (A–C), Practice (P0–P4), Storefront (P1–P4), Wholesale (W1–W5): deployed, no live tenant run (runs test the core only since 2026-09-05). Guards `test_assets.py`, `test_events_*.py`, `test_practice.py`, `test_storefront.py`, `test_wholesale.py`.
  - **Field OS · Trades and Transport surfaces, specialist hand-off**: live-by-script June 2026 only (logistics side has no recorded run); tracking is simulated. Guards `test_fsm_*.py`, `test_tms*.py`, `test_tms_agent.py`.
  - **Manifests out / order-book import and the per-vehicle route map**: unit-tested only; split orders not built.
  - **Card payments panel** (fbff0a8): never run against a connected Stripe account — needs the Connect keys on Render and a £1 pay-and-refund on the rig.
  - **Pro + Concierge tier gate** (b1ae595): no person icon / refused routes below the tier — tested, not seen live on a tenant without it.
  - **Partner settlement**: wiring built (8c29003) but nothing calls the monthly credit, gated OFF (`partner_credit_enabled`); prod migration unverified.
  - **Flag a wrong fact → find its note → fix it** (`/app/drafts/{id}/flag`, `/app/knowledge/chunk/{id}`).
  - **Concierge proactive bubble** (badge / glow / "While you were away" digest, de3b8b2).
  - **Smart-booking Phase 3 nudge** (one reminder before an offer releases).
  - **The party-aware portal** (each party sees only their part; on-site may reschedule).
  - **Service-rule refusals** (hours / days / max a day) and **the diary filter chips**.
  - **When it's full — other dates offer/off and the waiting list** (67e9808 + card 8b10250); prove with K12 ("Only that weekend"). Supersedes the older "no settings card yet" note below.
  - **Moving a stay by the Concierge, and a refusal because a night is full**; customers can't change a stay's dates at all yet (the agent hands it to the business).
  - **People leftovers**: hand-off notes, staff CRM narrowing with hidden fields, a staff member's own mailbox, a person's own calendar receiving jobs. Not built: staff push by kind; a dependant-field visibility override.
  - **Task list**: a row ticking after its card is confirmed, and the fold on the phone.
  - **GPT-Live hold to talk and the volume line** (15 October 2026, `docs/gptlive.md` "Hold to talk and the volume line"): two per-device settings, built and replay-tested (node replays, and two hand-run real-Chrome scripts), never run against a real provider session or an iPhone. Not yet proven: that hold to talk keeps a television out, including on iOS 18.0/18.1 where Safari published a disabled track; that the line helps at all, and how many first syllables it costs; that an iPhone home-screen app can read a copy of the mic track while the original is on a peer connection. Guards `tests/test_gptlive_input.py`, `tests/replays/gptlive_input_replay.mjs`, `tests/replays/gptlive_talk_replay.mjs`, `tests/replays/gptlive_line_replay.mjs`.
  - **Urgent services**: an urgent ask BEFORE the same-day cut-off held for today as a window; the "existing customers only" out-of-hours mode; a bank holiday open for the callout at its out-of-hours price; the Diary card reading urgency rules from the notes.
  - **A booking draft that never calls a hold tool** has no deterministic missing-fields check (no pre-draft checklist, no punt-phrase check).

- **Heard-but-held ("Tap to send") can't catch speech from across a room**
  (2026-09-24 test run 1.2): an iPhone mic hears a voice across the room at
  peak 0.23 against a line of 0.05, so it counts as close speech and is sent.
  Loudness can't tell distance; the hold only catches genuinely quiet sound.
  Built and replay-tested (4b3ed47), not proven live. Background talk that
  becomes a turn is handled by the owner: tap the words to strike them, or
  **New task** (77461f7) to set the earlier chat aside.
- Reserve while gathering covers stays, daily windows AND appointments / services
  since 8b10250 (2026-09-23), and is a setting: Diary settings → When it's full →
  "Hold it while details come in" (default on).
- **Service rules + appointment beside stay** (built 2026-09-23, b2d6307 / 04df60a /
  fc28bf5, NOT yet proven live): a service's hours, days, fixed start times and max a
  day; one email booking a meet & greet AND a trial night for the same dog; a stays
  diary's appointment pools kept out of the space count. Two bugs fixed on the way
  (active bookings never carried `resource_type`, so "at once" counted nothing; a lone
  appointment pool captured every stay). The rig has a real Meet & greet appointment
  since 2026-09-23 (at 11:00, 13:00 or 15:00, per its knowledge). Guards:
  `test_service_rules.py`, `test_appointment_and_stay.py`, `test_when_full_card.py`.
  **Partly proven live 2026-09-23** (8b10250, the Ellen Marsh email): one new-dog email
  held BOTH the 1pm meet & greet (BK-1068, its own pool) and the trial night (BK-1069,
  the kennels) while Pepper's vaccination date was asked for; her reply with the date
  turned BOTH into bookings in place (proposed, same refs, no new rows). ⚠ The meet & greet hold
  was placed before the dog was named, and the named retry was refused `already_offered`
  instead of updating it — the hold carries no dependant. Still to prove: hours / max a
  day refusals, the waiting list for an appointment. The stay's required details used
  to gate an APPOINTMENT too (the meet & greet was refused for a missing "Collection
  date and time"); fixed 054ee66 — "Stays" is a scope beside the appointments, and
  the rig's Service type / Drop-off / Collection / Food details are scoped to Stays.
  The same request again now updates its reservation (the retry naming Pepper).
  Guard: `test_stay_and_appointment_details.py`. **Proven live 2026-09-23** (Ellen Shaw):
  the meet & greet asked only which dog (no collection time), the retry naming Pepper
  returned the same hold BK-1070 (no second row), and the trial night BK-1071 was held
  beside it. Also live (Ellen Hart): with BK-1068 confirmed at 13:00 and the meet & greet
  at 1 at a time, 13:00 on 13 Oct was NOT offered — "at once" counts real bookings now.
  ⚠ A reservation carries no dependant until it is confirmed (both kinds). ⚠ One draft
  (Ellen Hart) asked an OPTIONAL dog field ("Is she neutered?") as if required, and
  used offer_stay for the requested stay when the requested meet & greet time was taken.
- **When it's full** (built 2026-09-23, 67e9808, NOT yet proven live):
  `other_dates` hold / offer / off, a waiting list for a stay's exact span, and a
  lapsed hold offered to the list every half hour. No tenant has it switched on
  and there's no settings card yet (plan item 4). Guard: `test_when_its_full.py`.
  Prove it with K12 ("Only that weekend"), then move it up.
- A trial night whose collection day comes from the business's rule (not the
  customer) is refused by grounding — see K2 staging; fix planned, not built.

- The **Shorts grid tile** is NOT set by the API. Settled 2026-09-23: K1's cover,
  set through `thumbnails.set` at 23:43, still showed a video frame in the grid
  nine hours later; K4's tile changed only after an upload in the YouTube phone
  app. The API cover shows in search and on the watch page only. Every short's
  tile = the cover PNG uploaded in the phone app (it's on Drive under covers/).
- `thumbnails.set` is rate-limited: after ~6 sets in an evening it returned 429
  "uploaded too many thumbnails recently" until the next morning.
- The agent's "Grounded dates" panel lists bare weekday words ("25 Sep ←
  'Friday'") as dates: cosmetic, seen on K1.
- A **photographed** card (no PDF text layer) is not read — OCR is out of scope.
- The expiry **sweep** (warning before a date lapses) still reads only a
  booking's first day, not a stay's departure.

### Booking permissions for incoming messages

Settings > Automation groups routine replies and bookings with independent saves.
Diary settings links directly to the booking controls under Booking type.
Routine auto-send follows the mailbox. New bookings, rescheduling and cancellation
are separate Diary opt-ins, all initially off. An enabled action includes its own
messages while drafting is active. Mixed requests, missing evidence, charged
changes and existing review rules require a person. Proposals retain capacity
pending approval, rejection or expiry. Offering times never confirms them.
A manual draft, duplicate delivery or Concierge rewrite cannot commit a move or
cancellation. Portal permissions remain independent. See tests/test_booking_automation.py
and tests/test_scheduling_pipeline.py. Apply 20261218_diary_automation.sql before
release. Rolling back the migration discards the three opt-ins.

### Optional booking responsibilities

An explicit single-booking confirmation or a standing opt-in permits monitoring
confirmed bookings. Follow-up permission is independent of routine replies and
booking actions. A successful email leaves the watch open until the requirements
are satisfied or the work is escalated. A changed conversation blocks stale
approval. Interrupted sends require reconciliation. See
[release and verification](operations/booking-responsibilities.md) and
tests/test_responsibilities_database.py, tests/test_responsibilities.py and
tests/test_responsibilities_routes.py. Both rollout switches default off.
