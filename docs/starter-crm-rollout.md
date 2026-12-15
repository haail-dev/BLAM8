# Starter CRM rollout

Starter (billing key `email`) includes the CRM and manual tasks. Pro (`starter`) adds automated sequences. Pro + Concierge and the full trial include both. Existing People permissions still apply.

## Release

1. Drain old web and background workers and pause billing reconciliation. Older workers infer sequence access from CRM alone.
2. Take a private snapshot of CRM and sequence subscription rows and active enrolment IDs. Check plan exceptions, complimentary access and intentional pauses. Resolve duplicate rows. Check that the migration's trial duration and email cap match the running configuration.
3. Apply `db/migrations/20261210_starter_crm.sql` once. It activates Starter CRM, preserves existing eligible sequence access and ends active Starter enrolments. A later downgrade ends scheduled enrolments in the same transaction. Sequence definitions, history and existing drafts remain. Review any pending drafts separately.
4. Start the matching application and workers, resume billing, and refresh hosted help content using the existing knowledge publishing process. Check Starter access, manual tasks, blocked sequence requests, Pro sequences and full trial conversion with synthetic accounts before enabling sends.

## Rollback

Drain workers again. Compare the saved subscription snapshot with current rows and intervening billing events. Restore the previous CRM states, remove only newly added grants and apply the matching rollback SQL before starting the previous version. The older app treats active CRM as permission to send sequences, so verify this for every affected account before resuming workers. Leave exited enrolments stopped until the owner reviews and re-enrols them. No customer records need deleting.
