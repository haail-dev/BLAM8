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

The rollback restores the prior card revision check and removes the new read
functions without changing tenant data or history. Roll back application code
before removing the read functions. The old code remains unable to propose on a
cleared page whose history still contains revision 1.

After deployment, recover the preserved failed account before starting a new
journey. Read its state and exact receipts first. Recheck current proposals and
settings, submit only a confirmed uncommitted action, and inspect transitions,
saved fields, model request IDs and cache/token counters. No local test establishes
that this recovery has succeeded in production.

## Local evidence

`tests/test_setup_save_recovery.py` uses disposable PostgreSQL and real HTTP
handlers for retained history, racing proposals, uncommitted failures, committed
saves with lost responses, unrelated receipts, guarded replay, settings counts,
guide readiness and migration replay/rollback.
`tests/test_guided_setup_browser.py` drives native input through the real guide,
form and sync controllers. Its Diary journey drops a completed response, checks
the replay identity and model-call count, samples assistant rendering on animation
frames, checks compact Next and pending-proposal readiness, and accepts the saved
settings. Models are synthetic; production is never contacted by these tests.
