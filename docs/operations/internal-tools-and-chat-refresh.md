# Internal tools and chat refresh

This change is prepared for verification. It is not a production release receipt.

## Tenant boundary

Set `INTERNAL_TEST_TENANT_ID` to the exact authenticated test tenant UUID in the
deployment environment. The default is empty and denies every tenant. Business
names, email text supplied by a request, platform-admin status and membership
roles cannot grant this access. Existing role, subscription, provider and
explicit call/delivery approval checks still apply after the tenant gate.

Phone and tenant Outreach disappear from normal tenant menus and reject direct
page/API requests. Outreach enrollment, background preparation and its common
inbox/voice send boundary also enforce the gate. Phone carrier dispatch, inbound
voice startup and model acceptance refuse another tenant. Signed completion and
reconciliation callbacks remain available so existing calls can settle.
Neither the gate nor menu visibility enables telephone transport or outreach.

The separate operator prospecting loop defaults to disabled with
`ADMIN_OUTREACH_INTERVAL_SECONDS=0`. See [founder outreach](founder-outreach.md).
Normal Gmail, booking reminders, customer CRM sequences and billing work retain
their existing controls. No tenant data is reset or deleted.

## Refresh behavior

Concierge uses persisted-message events, stream reconnect, online, visible-tab
return and explicit opening instead of its three-second history timer. An event
arriving during a history request schedules one subsequent read. Setup checkpoint
events no longer fetch the Concierge transcript. Earlier-message reading retains
its visible anchor across merges; a reader at the bottom follows appended messages.
Explicit new replies retain their existing long-reply positioning behavior.

Workspace synchronization also removes its two-second idle timer. Pending event
reads wait for local work and coalesce while a read is in flight. A read that
finishes after local work starts retries when the editor becomes idle. Reconnect and
visibility restore durable state. The deployed event bus must remain a single
process or gain cross-process event delivery before horizontal scaling.
Active task/status and audio-session timers are separate and remain unchanged.

The configured Render `/health` endpoint remains available. It returns shallow
process information without a database call unless `deep` is explicitly requested.
The observed five-second internal requests are consistent with platform health
monitoring, not a browser chat timer.

## Verification and release

`tests/replays/concierge_history_native.mjs` runs the shipped panel controller in
isolated Chromium at desktop and phone widths with synthetic fetch responses.
It checks idle reads, repeated identical merges, appended and inserted history,
bottom following, a change during an in-flight read, and reconnect recovery.
It is native DOM/layout evidence, not a live tenant or physical-phone test.
`tests/test_internal_tools.py` covers tenant isolation, unchanged role restrictions,
menus, provider boundaries and disabled operator-job behavior.

Before release, run the offline Python runner for the new tests and affected
Outreach, telephone, device-sync and long-reply suites, then the product-change
gate and required CI. A missing Python runtime is not a passing backend check.
Configure the approved tenant UUID and zero outreach interval for the release.
After deployment, verify an ordinary tenant has no links and receives 404 for
the direct tool routes; the approved test tenant retains its existing role gates.
Check chat reading and event recovery live, and confirm no operator worker ticks.

Rollback restores the preceding release. Setting `INTERNAL_TEST_TENANT_ID` empty
also closes the unfinished tenant tools without deleting their records. Do not
re-enable background outreach as part of a rollback without an explicit decision.
