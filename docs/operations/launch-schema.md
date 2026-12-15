# Launch database compatibility

The deployment setting `LAUNCH_SCHEMA` defaults to false. Keep that default with the existing database. Use true only with the separate, empty 84-table database and restart every application process together. This setting selects application behaviour. It never creates tables, copies users, transfers credentials or changes the connection.

## What changes

- Trial, Starter, Pro and Pro + Concierge keep the shared diary, email, CRM, team, portal and finance paths. The only managed subscription keys are scheduling, crm, crm_sequences and concierge. Pro follow-ups continue to use CRM sequences.
- Industry is descriptive. Setup skips the OS picker and writes no OS entitlement. Retired OS, preview, access approval, depot pricing, SMS, phone, inventory, partner, outreach and scheduled-plan routes and jobs are unavailable. Operator visit and marketing-source tracking are off. Home, CRM tasks and booking reminders remain independent of the scheduled-plan feature.
- The status endpoint reads mailbox metadata. Mailbox edits request a minimal response because authenticated users cannot read the token columns.
- Public guides and app discovery omit unavailable capabilities. Account-level permissions and existing rollout flags still apply. The setting alone does not enable voice, device sync or knowledge review.

## Before a cutover

1. Rehearse with isolated provider accounts and side effects disabled. Confirm the launch baseline and permissions migrations, 84 public tables under row security, 54 application functions, vector search and five voice configuration rows with rollout off. The historical schema and full migration chain target a different inventory. Do not replay them against this database.
2. Check Auth providers, callback URLs, user access, private storage policies, mailbox sync and disconnect, customer portal links, payments, invoice and job attachments and Stripe webhook delivery. Use synthetic businesses to verify owner, restricted staff and cross-business access. Check signup, onboarding, knowledge, hold, approval, booking, invoice and downgrade with the actual hosted API.
3. Reconcile paid commitments, partner balances, outbound opt-outs and external queue consumers. Keep sending disabled until applicable suppressions have been preserved. Decide how returning users and in-flight messages will be handled on a fresh start.
4. Verify the private archive and recovery path before switching. Stop workers, provider deliveries and billing callbacks before changing the connection, auth keys and profile together. Do not run two consumers against one mailbox. Bring side effects back only after a release decision and validation.
5. For rollback before new writes, restore the original connection, provider configuration and profile together. If writes have occurred, stop both sides and reconcile first. No reset of either project is needed.

## Adding a feature later

Review the feature's tables, functions, grants, UI, routes, workers and any consent history together. Exercise the feature on an isolated copy before enabling it. Stock control can be restored without the old Storefront entitlement. Scheduled sends depend on campaign suppression checks. Keep those safeguards in place. Never turn off the profile on a reduced database to activate just one feature.

Run the repository offline test runner with tests/test_launch_schema.py for route, worker, billing, permissions and discovery regression checks. The tests use simulated clients and do not establish hosted provider readiness.

## Release-specific help and consent

The agent reads product facts, guides and articles from the running version. The launch profile uses an explicit capability list and separate articles. Do not copy legacy product vectors into business Knowledge. To bring back a feature, review the capability, account gates, supporting articles, tool descriptions and navigation together. The full source inventory is retained for change review.

Google sign-in and mailbox connection are separate. The launch Gmail connection requests read and send. Choosing calendar sync in Diary requests those two scopes plus calendar events for the same mailbox, since one refresh token serves both. A plan change never starts consent. Existing grants are not revoked. Personal calendar consent remains separate. Test the provider's actual consent screens, partial refusal, reconnect and refresh in an isolated account before cutover. Use Diary settings to reconnect an already synced inbox.
