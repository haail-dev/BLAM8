# Scheduled Concierge checks

Phase 1 is optional and off by default. It supports a one-off reminder in
Concierge chat, a fresh status read of one diary booking, or an exact count
of pending inbox rows. A reminder delivers the saved words. It does not
perform the work in those words. No check sends a customer message, invokes
a model on wake-up, changes a booking, or contacts a device through web push.

## Operator experience

An active owner or manager with Concierge access requests one check in the
typed business chat. The confirmation card is a proposal. The app can prefill
one explicit day (today, tomorrow or YYYY-MM-DD) and clock from the operator's
own message. The person can choose or correct the UK time before tapping
Confirm. No model-supplied timestamp is accepted. A past, skipped or repeated
clock time needs correction. The proposal ID identifies one schedule.

The existing right-hand panel lists upcoming checks and the five latest
outcomes under **What I’m looking after**. Open a scheduled item to change
its time or cancel it. The time and controls belong to the requester.
To change the purpose, cancel and create a new check. The existing work
lookup includes up to ten checks for the requester in typed business chat.
A scheduled receipt proves registration only. Results appear separately in
the requester's chat. Scheduling from voice and task batches is outside this
release.

## Operation and verification

After a separate release decision, apply only the additive
`db/migrations/20261215_concierge_checks.sql` to a database with the existing
tenants and Concierge chat tables. Verify the new table has RLS enabled and
no direct anonymous or signed-in grants. Verify the service role can read,
insert and update checks and insert messages. The optional table and trigger
function extend the initial launch inventory. Do not replay the historical
schema on the launch database.

Set `CONCIERGE_CHECKS=true` on the application process running background
jobs and restart it. The scheduled plan and outreach features remain separate.
Each sweep reads at most 100 due checks, oldest first, and sleeps 60 seconds
after the sweep. This is a due time, not a precise delivery guarantee. Late
checks use current records. Downtime and an uncommitted write leave the check
eligible for a later sweep. A failed source read yields an explicit failed
outcome. A revoked membership or entitlement cancels the check without
publishing business data. A revision guard prevents a stale worker overwriting
a moved or cancelled check. The database commits the outcome and chat entry
together. Active checks remain in storage while the switch is off.

Before release, run the offline checks and rehearse against an isolated
tenant. Confirm an inbox check, restart before its due time, change the queue
and verify a single current result. Move a second check and cancel a third.
Check the requesting account and a second account separately. Review pending
rows and timestamps if delivery appears delayed. The offline browser tests
substitute transport and the SQL tests use disposable PostgreSQL. Neither
certifies provider selection or production delivery.

## Rollback

Disable the feature and restart the job process first. Reverting the app
can leave the table intact. The rollback SQL refuses to remove stored checks.
Only after an authorised archive and removal of rows, run
`db/migrations/20261215_concierge_checks_rollback.sql` if the table must
be removed. Existing chat history remains.
