# Setup save recovery

Clearing active setup cards must not reset the immutable revision sequence. A
retained revision with the same tenant and page would otherwise reject the next
proposal, even though the model request completed successfully.

`20261130_setup_save_recovery.sql` adds read-only revision anchors for pages with
history but no active card. Anchors contain no proposal lines or saved settings.
The existing card writer checks the history revision under its tenant lock before
inserting the next revision. Competing proposals cannot both claim that revision.
The migration changes functions only; it neither resets accounts nor rewrites
history, pending answers, settings or operation receipts.

An uncertain onboarding transaction is confirmed only by its original immutable
receipt: tenant, revision, action ID and complete expected state must match.
A later unrelated save is not evidence of success. A matching receipt recovers
the response without repeating the write; no match preserves the failure.
Linked card acceptance records its own action identity.

Guided POST requests use the existing device-sync operation guard when enabled.
One transport recovery attempt reuses the same operation, body and revision,
including when the response body is lost. The guard returns the original response
or an unresolved-claim error without running the model or settings writer again.
Application errors are not automatically retried. A persistently unavailable
receipt remains an uncertain outcome; preserve the page and inspect the original
operation before considering a new submission.

## Release and rollback

Apply the forward migration before deploying the application that uses its read
functions. Device-sync protection also requires its existing migrations and
`DEVICE_SYNC_ENABLED`; this change does not enable it. Keep deployment separate
from source review. Run the database function check after an approved release.

Then apply `20261130_setup_save_recovery_permissions.sql`. This carries the
released ACL correction into source: Supabase defaults can grant EXECUTE directly
to `anon` and `authenticated`, which a PUBLIC-only revoke does not remove.
Receipt reads must allow only `service_role`; card reads allow `authenticated`
and `service_role`, with tenant RLS and SECURITY INVOKER retained. The correction
changes no global defaults, function bodies, tenant settings or history and can
be reapplied. Verify actual role privileges as well as function body comparisons.

Keep this permission correction when rolling back application code. Reversing
it would restore unintended access, so it deliberately has no grant-restoring
rollback. The full recovery rollback below removes the functions themselves.

The rollback restores the prior card revision check and removes the new read
functions without changing tenant data or history. Roll back application code
before removing the read functions. The old code remains unable to propose on a
cleared page whose history still contains revision 1.

After deployment, recover the preserved failed account before starting a new
journey. Read its state and exact receipts first. Recheck current proposals and
settings, submit only a confirmed uncommitted action, and inspect transitions,
saved fields, model request IDs and cache/token counters. No local test establishes
that this recovery has succeeded in production.

`tests/test_setup_save_recovery_permissions.py` recreates the read functions
under both ordinary PostgreSQL and Supabase-style direct role defaults, reproduces
the prior excess grants, then verifies the additive correction, repeated applies,
original migration replay, real role calls, tenant isolation, unchanged data and
unchanged default privileges in disposable PostgreSQL.

## Local evidence

### Durable field suggestions

Apply `20261130172502_setup_field_suggestions.sql` before deploying the
field-options reuse change. This additive migration creates a private,
tenant-scoped suggestion store; it changes no answers, settings, cards or
existing operation receipts. Its table has RLS and its SECURITY INVOKER functions
and table privileges allow only service_role, including under direct browser-role
default grants. No feature activation is required.

Successful field options, including empty results, are reused for the same
scoped question and relevant model input. The identity includes the record,
trusted/truncated signals actually supplied to the model, existing fields,
prompt, model and validation version. UI/workspace revisions are not inputs;
their existing stale-request checks still run before reuse. Selecting, editing
and accepting fields continue through their existing settings save.

A unique database claim precedes generation across requests/processes. Another
request sees an unavailable/still-preparing result while that claim is pending;
after success it reuses the result. Failed or unconfirmed claims are not taken
over automatically, so reload cannot repeat uncertain paid work. Manual field
entry remains available. Do not delete a claim to retry an uncertain generation.
A lost result-write response is checked against the original claim and exact
result before returning success. Input changes create a different identity.

Roll back application code before the paired rollback SQL. Removing this store
discards suggestion reuse and may permit future regeneration, but preserves
accepted fields and operation receipts. Results/claims remain until tenant
deletion (cascade); there is no automatic expiry or retry.

Local guards: `test_setup_field_suggestions.py` and the native field-picker
reload/navigation/selection and empty/failure replays. Record-type and progress
option routes still have document-local reuse only; they are outside this
field-options fix. No live recovery or deployment is claimed here.

Record types can be accepted with no details, matching the native record picker.
Names, cardinality, stable identities and limits are still validated; existing
fields are preserved and new details remain a separate review. A legacy pending
card is previewed under the current rules without regenerating its suggestions.

Automatic first drafts require an untouched question. Retained card history,
confirmed answers and scoped owner turns in the saved conversation suppress a
fresh draft after recovery. Independently reviewed later questions can still get
their own first suggestion. If the saved conversation cannot be checked, the
draft route fails before contacting a model. This is not a claim that an earlier
save committed: exact operation receipts remain the only recovery authority.

Active setup renders its Setup header and a loading state before client scripts
hydrate the guide. Native forms wait for guide/card attachment; an unavailable
guide leaves an explicit reload message rather than exposing an older interface.
These changes require local regression proof and separate deployment; they do
not modify or reset the preserved live tenant.

`tests/test_guided_setup_recovery.py` covers group-only acceptance, replay,
uncommitted/committed response loss with and without history, and unavailable
conversation reads. Native recovery tests delay the guide load and sample first
paint, submission and acceptance, including restored transcripts and load failure.

`tests/test_setup_save_recovery.py` uses disposable PostgreSQL and real HTTP
handlers for retained history, racing proposals, uncommitted failures, committed
saves with lost responses, unrelated receipts, guarded replay, settings counts,
guide readiness and migration replay/rollback.
`tests/test_guided_setup_browser.py` drives native input through the real guide,
form and sync controllers. Its Diary journey drops a completed response, checks
the replay identity and model-call count, samples assistant rendering on animation
frames, checks compact Next and pending-proposal readiness, and accepts the saved
settings. Models are synthetic; production is never contacted by these tests.


## Current record field review

A conversational field card can be linked to dependants/field while the guide
remains on the information picker. That link is now projected onto the current
verified saved record, including historical held cards. The card preview and
acceptance still validate saved groups and exact settings/card/answer revisions.
Read recovery changes neither card status nor settings. Pending review suppresses
field-option generation and competing picker saves; explicit deferral retains
the card. Acceptance and record-round advancement share the existing atomic writer.
No migration, feature activation or production repair is required. Verify the
preserved proposal after application deployment before further live answers.
Local SQL and browser coverage is in tests/test_guided_field_review.py and the
field_review cases of tests/test_guided_setup_browser.py. Synthetic tests do not
establish live model wording or real-device keyboard behavior.
