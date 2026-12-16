# WhatsApp test number

This branch contains an opt-in FastAPI entry point for testing a single
WhatsApp Cloud API number and one consenting tester. The normal BLAM8 server
does not load it. The default mode only answers a ping. An optional, time-limited
mode answers typed questions and voice notes through BLAM8's public website Concierge.
A separate switch enables incoming test calls. The ordinary pilot has no owner
credentials, CRM tools or inbox access.

## What the pilot can access

The tester acts as a customer. The business side is the Meta test sender.
Verifying a recipient gives this app no permission to access the recipient's
inbox, groups or drafts. The webhook can receive messages sent to the business
number. By default, only a recent direct text **ping** from the approved
tester qualifies. The pilot never calls the email drafter.
A sample message from Meta establishes outbound delivery only.

## Connect a development app

1. Follow [Meta's quickstart](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started).
   Use a dedicated development app and its **public test number**. Select
   the tester as the recipient and complete the device check. Keep the
   personal WhatsApp number as the recipient only. Do not register it as
   the business sender. No live customer number or payment setup is needed
   for this test.
2. Use the API Setup test message to establish the chat on the tester's
   phone. Complete any prompted verification directly with Meta.
3. Supply the following environment values to the isolated process through
   secret storage. Never paste tokens into source, logs, tickets or chat.

| Variable | Source |
| --- | --- |
| `INTERNAL_TEST_TENANT_ID` | Required private UUID of the permitted BLAM8 test tenant. The pilot refuses launch-schema mode. |
| `WHATSAPP_APP_SECRET` | Meta app secret used for webhook signatures |
| `WHATSAPP_VERIFY_TOKEN` | Separate random secret of at least 24 characters shared with the webhook configuration |
| `WHATSAPP_ACCESS_TOKEN` | Temporary test access token with WhatsApp messaging permission |
| `WHATSAPP_WABA_ID` | Test account ID matching the webhook entry ID |
| `WHATSAPP_PHONE_NUMBER_ID` | Test sender's Graph phone number ID, distinct from its display number |
| `WHATSAPP_TESTER` | Consenting recipient's WhatsApp number, international digits only |

4. With the project requirements installed, run from the repository root
   with a private writable working directory and a single instance.

```sh
python -m uvicorn app.whatsapp_pilot:create_app --factory --app-dir src --host 127.0.0.1 --port 8091 --no-access-log
```

5. Route only `/webhook/whatsapp` through a test HTTPS endpoint to that
   listener. Disable request body and query logging at every hop. The GET
   verification request carries the verification token. In the app's
   WhatsApp configuration enter that HTTPS callback and the same verify
   token. Subscribe to the `messages` field and check the app subscription
   on the test account. See [Meta's webhook guide](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint).
6. From the approved phone send **ping** in the test chat. Expect exactly
   one reply referencing that message. Confirm receipt on the phone.
   A dashboard sample, HTTP 200 or Graph acceptance alone does not prove
   delivery. Ordinary text, audio, status updates and unknown senders
   should produce no reply. Stop the listener and remove the test webhook
   and temporary credentials after the session.

## Failure boundaries

Only recent signed direct messages from the approved tester qualify. A message without a matching sender
number is ignored, including an identifier-only event. Bodies above 1 MiB
are rejected. An in-process task sends the fixed reply after acknowledgement.
The optional chat uses the same task and delivery safeguards. A process crash can lose a task. A timeout or rejection consumes the
attempt, so check the device and token before sending a fresh ping.

The ignored `data/whatsapp-pilot.sqlite3` file stores hashes of tenant and
message identifiers plus timestamps. Use one persistent working directory.
Outside private demo mode each tenant gets 20 attempts per rolling 24 hours across its numbers. A replay
on the same tenant and receiving line counts once. The scoped claims table
starts empty, so allow 24 hours after any earlier unscoped pilot run before
switching versions. Expired entries are cleaned on subsequent attempts.
Events more than 15 minutes old are ignored. Do not reset the ledger while
testing or share this endpoint with production numbers.

## Repeat demos for the verified tester

Only enable this on the isolated hosted pilot with one worker, shared Redis,
a dedicated live key and approval for ongoing usage charges. Set
`WHATSAPP_PRIVATE_DEMO_SINCE` to the current Unix time in seconds and keep it
fixed across restarts. Zero or unset selects the original trial settings.
Remove the two trial timestamps as well to return to ping only.

This mode supersedes the trial windows, the 20-event cap, the five chat
questions and the single call allowance. It skips paid startup probes.
Only fresh signed events for the configured tester and line are eligible.
Shared duplicate checks still apply. Only one call can run at a time, with
114 seconds of live audio plus shutdown and at most three public answers
per call. The worker rejects the optional CRM and receipt integration.

Type **stop** to pause AI chat and clear history. A flag under a hashed
tenant key persists across restarts until the tester types **start**.
**reset** clears chat history without resuming paused chat. A new chat
after reset or inactivity gets a new anonymous session. Website limits
and provider budgets still apply. Calls remain available on request.

On sleeping hosts open `/healthz` and wait for `configured` to be true
before calling. A call offer expires after 30 seconds. Check **ping**
for actual message delivery. Health checks cannot verify the expiry of
temporary Meta or voice credentials. Renew those in secret storage.

## Optional five-question Concierge test

Use the hosted pilot with one worker. First confirm a successful **ping**.
With consent for paid model calls and temporary chat history, set
`WHATSAPP_CONCIERGE_SINCE` to the current Unix timestamp in seconds and
deploy the approved branch. Keep the timestamp fixed. Check the startup
log for five attempts left. A prior ping must still be in the shared ledger
when enabling this mode. An empty store cannot initialise the allowance.
Remove this variable and redeploy to return to ping only.

* The same tester can now ask a normal question of up to 1,000 characters.
  Wait for each reply before following up. Use synthetic enquiries only.
  **ping** checks transport. **reset** clears the local conversation.
  **stop** clears it and disables further AI questions for this test.
  These commands use no AI. The transport's rolling 20-attempt limit still applies.
* After reserving an AI attempt, the pilot requests a read receipt and the
  WhatsApp typing indicator together, immediately before calling Concierge.
  Commands, duplicates and rejected questions skip this step. A failed indicator
  request does not block the answer. The pilot sends no extra chat message.
  Confirm both indicators on the phone with an ordinary question.
* Up to five requests can reach the public Concierge in the 24 hours from
  activation, subject to the temporary messaging credential expiring earlier.
  Redis reserves each attempt before dispatch. Failures consume attempts.
  Restarts and resets do not replenish the budget. Timeouts are never retried.
* The fixed HTTPS destination is BLAM8's anonymous `POST /concierge/ask`.
  Its existing public product facts, guides, Anthropic processing, metering
  and website limits apply. Only the question and recent text pairs are sent,
  without WhatsApp identifiers or credentials. Content typed into messages
  is forwarded as written. The website may perform its normal public support
  status check. Ticket cards and status data are suppressed, and the pilot
  cannot submit a ticket. It does not use the signed-in owner assistant.
* Each in-process chat binds to a single test grant and sender. Only answers
  accepted by Graph enter history. The last four exchanges expire individually
  after 30 minutes. Restarting or spinning down the worker loses history.
  The Redis ledger holds hashes, timestamps and an allowance, never chat text.
  These limits do not delete messages from the phone or WhatsApp.

Verify by asking what BLAM8 does for a particular business, then refer to
that business indirectly in the next question. Check both received replies.
Test the paid limit with a substitute transport before activation.

## Incoming voice notes

Build this pilot with `bash deploy/whatsapp/build.sh` from the repository root.
The script installs the pilot's Python dependencies and fetches a specific
Whisper.cpp Tiny English model from the ggerganov repository. It checks the
SHA-256 digest and loads the model and Opus decoder before releasing the build.
The model stays in ignored storage. No speech API key is required.

Voice notes use the same optional Concierge window, approved tester, conversation
and remaining questions as text. Record directly in WhatsApp in English for
up to 30 seconds (mono Ogg Opus, maximum 1 MiB). Other audio attachments are
ignored. Type control commands. Only written replies are enabled.

The worker checks the allowance before retrieving media. It requests a fresh
download URL from Graph for the receiving phone ID and verifies the audio
against both hashes. It passes bytes in memory to a short-lived local CPU
process. Only the transcript and recent text history go to public Concierge.
The pilot writes no audio files. Transcription can be slow or inaccurate.
If it fails, the tester can retry without using an AI question. Transport
attempts still count. Read and typing indicators begin after transcription
when the answer starts. Check the logs for transcription, Graph acknowledgement
and reply acceptance. Verify the actual result in the test chat.

## Incoming WhatsApp calls

The pilot accepts a [user-initiated audio call](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/user-initiated-calls)
from the approved tester to the test number only. It cannot dial out.
Use one worker and the isolated build above. Keep the existing
`WHATSAPP_CALLS_SINCE` timestamp fixed. The 24-hour window and the same
three paid public Concierge attempts apply across deployments. The temporary
Meta credential may expire earlier. There is no automatic renewal.

* With approval for live audio processing, supply a dedicated OpenAI project
  key in `WHATSAPP_LIVE_API_KEY` on the isolated service only. Use a project
  with GPT-Live access. The restricted key needs Live and Responses write
  for session startup even with client delegation. Never share a production key. Without this key the
  pilot ignores calls. Voice notes still use local transcription. Subscribe
  the app to `calls`, enable calls on the test line only and leave callbacks off.
* A fresh signed offer must match the tester, business and receiving line.
  One successful WebRTC negotiation reserves the single live attempt before
  acceptance. Failed startup, hang-up or network errors do not refund it.
  For the failed startup caused by missing permission, the explicitly
  approved `WHATSAPP_LIVE_PROBE=true` check sends only silence. The existing
  failed-attempt marker and three untouched answers are required. Only
  receipt of non-silent output releases one replacement. No automatic retry.
  The normal 20-event transport limit also applies. No reconnects. The live
  session runs for at most 114 seconds plus a short shutdown allowance.
* The worker exchanges 24 kHz PCM audio with [GPT-Live](https://developers.openai.com/api/docs/guides/live)
  using a server WebSocket, Marin and client delegation. Only caller speech
  and the current call's recent questions and public answers go to the
  anonymous Concierge. No owner session, signed-in tools, transcript archive
  or account access. The pilot holds audio and text in memory, logs timings
  and counts, and requests `store: false`. Review [provider retention](https://developers.openai.com/api/docs/guides/your-data)
  separately. Provider abuse monitoring can retain content.
* The per-call `end_call` action can only close the active incoming call.
  The bridge recognises direct English sign-offs such as “that’ll do”.
  Plain thanks keep the line open. A farewell needs both a spoken goodbye
  in the assistant transcript and outgoing speech on the media track.
  Wait three quiet seconds after playback. New caller speech cancels the
  close, and pending Concierge work holds the line open. The bridge sends
  one reminder if the assistant just acknowledges the sign-off.
* After 20 seconds of inactivity, prompt once to check the caller is there.
  After the check plays, allow 12 seconds for a response before prompting
  for a goodbye. Missing farewell evidence leaves the call open. A caller
  hang-up or the pilot time limit always takes precedence.
* Open `/healthz` to wake a free worker before testing. Confirm the greeting,
  a spoken product answer and the ability to interrupt. Check the live start,
  first audio, reservation, answer timing and closure in logs. Only the actual
  phone verifies playback. Remove the pilot key and redeploy to disable,
  then turn off voice calls and unsubscribe from `calls` when finished.

## Optional post-call review test

This mode is off. Neither the normal app nor the hosted pilot starts it.
Use a separate isolated integration worker with synthetic BLAM8 data, the
application dependencies and the pilot media dependencies. Never put a
production database credential on the pilot. Recaps alone require no migration.

The separate factory is `app.whatsapp_receipts:review_app`. It requires
the existing call pilot setup, a shared Redis store, a test business with
active Concierge, Diary and CRM, and these additional settings.

| Setting | Purpose |
| --- | --- |
| `WHATSAPP_CALL_RECEIPTS` | Explicitly set to `true` only for the authorised review test |
| `WHATSAPP_REVIEW_OPERATOR` | UUID of an active owner or manager for that test tenant |
| `WHATSAPP_RECEIPTS_OPTED_IN_AT` | Unix time of the tester’s explicit agreement to receive recaps |

The tester and business number stay fixed. Do not transfer consent to a
different person or grant. A typed **stop** blocks future receipts on that
grant. Keep the hashed stop marker until a new opt-in is verified. Removing
the review worker disables this workflow. Existing records need separate
retention handling. The normal pilot has no private CRM access.

* Ask for one request at a time. Examples include “Confirm my booking”,
  “Move my appointment to tomorrow at 3pm”, “Cancel my visit” and
  “Book an appointment tomorrow at 2pm”. Supported dates are today,
  tomorrow and ISO dates, with UK quarter-hour times or future morning
  and afternoon windows. No guessing between multiple live bookings.
* An existing booking must have the tester’s exact international phone
  number as its contact. At most one existing booking proposal goes to the
  operator’s waiting list per call. One new appointment request can go to
  CRM Tasks. It holds no slot. Caller audio cannot approve either.
* On disconnect, including a dropped call, recheck membership, consent,
  the receiving line and the records. A completed change needs a matching
  Concierge execution receipt and the current diary state. Pending requests
  have their own section. An information-only call sends nothing. An owner
  decision made after the recap does not trigger another message.
* The [Meta calling window](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/pricing#how-calling-changes-the-24-hour-customer-service-window)
  starts with the inbound call. Send at most once during that window.
  Never use the call ID as a reply message ID. A Redis claim precedes the
  Graph request. Provider acceptance does not establish delivery. There is
  no automatic retry on an uncertain send or recovery after a process crash.
* Quote the recap to submit a correction. A clear unquoted correction can
  also match one recent recap. Multiple recent calls need manual matching.
  The team gets a CRM task with the reply and record references. Review
  it against any waiting card before acting. A reply never grants approval.
  Redis retains opaque references for one day. Audio, transcripts and
  customer-facing summary text are not written to the receipt cache.
  No customer messaging runs from the private scheduled-check worker.

## Optional caller recognition and enquiry capture

This is a separate opt-in on the isolated review worker. It stays off on
the normal webhook. Keep setup hidden. Use one synthetic business and
one invited tester per worker. The receiving line fixes the tenant. The
signed caller number is only a matching hint and grants no access to
account details or bookings.

1. In a disposable test database with the CRM, SMS and sequence schema,
   apply `db/migrations/20261216_whatsapp_crm.sql`. This allows a phone
   instead of email and installs two service-only functions. Check the
   database and role grants against the local migration test first.
2. Set up an active Concierge and CRM, an authorised review operator,
   shared Redis and the existing incoming call limits. Only enable
   `WHATSAPP_CALLER_CRM=true` after the business agrees to capture and
   the tester understands the notice and retention period. Set
   `WHATSAPP_CALLER_CRM_OPTED_IN_AT` to that tester’s agreement time
   in Unix seconds. Never reuse consent across lines or people.
   The separate Diary, call receipt flag and consent are only required
   for booking review and recaps. CRM capture alone sends no messages.
3. Use fictional enquiries. Check the CRM logbook and Recent activity.
   A recognised question about pricing, services, availability, location,
   hours, quotes, a booking or product details can qualify on its own.
   Only the matched topics, optional first name, phone, time and hashed
   call reference go into the contact and activity. New contacts are
   excluded from sequences. Review requests can link to that contact.
   No deal, follow-up campaign, recording or transcript is created.
4. Repeat the call. A single matching phone reuses the contact without
   speaking its name or history. The voice assistant may ask once for a
   first name on a new or unnamed returning enquiry. A greeting or name
   alone is insufficient. Check wrong numbers, duplicate phone formats,
   conflicting names, a spoken “don’t save this”, typed STOP and abrupt
   disconnect. Changed or ambiguous matches at recheck skip the write.
   Fixed English phrases are conservative and can miss paraphrases.
   Monitor the pilot with synthetic calls before any wider use.
5. Disable the flag and restart to stop matching. Retain the STOP marker
   and review any existing test records for deletion at the agreed end
   of the trial. Resetting the chat does not remove a contact. The optional
   rollback `db/migrations/20261216_whatsapp_crm_rollback.sql` refuses to
   restore a required email while phone-only contacts remain. Never
   fabricate addresses or remove unrelated records to force a rollback.

## Connecting customer businesses later

The test process loads one connection from the environment. The reusable
transport in `src/app/whatsapp.py` accepts a server-side lookup. It routes
each signed change using the receiving phone number ID and Messaging account
ID (`waba_id`). A sender's mobile number can appear in several businesses.
Never use it as a tenant identifier. Unknown, inactive, ambiguous and mismatched
routes fail closed. Credentials stay out of the routed message. A queued reply
must still match the same tenant, connection, account and number at dispatch.

Keep customer connection controls hidden and the following flow disabled
until BLAM8 has launched and obtained the required Meta verification and approvals.

1. An authorised owner starts **Connect WhatsApp** from their signed-in
   BLAM8 account. Bind a single-use signup session to that owner and tenant.
   Recheck authorisation on completion. Use Meta's [Embedded Signup v4](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview)
   with a production app under the approved business portfolio. Offer
   [Coexistence](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users)
   for eligible WhatsApp Business app users. Keep history import optional.
2. Exchange the code on the server and verify the account and phone against
   Meta with the customer-scoped token. Encrypt credentials at rest. Register
   standard Cloud API numbers where required, skip registration for Coexistence
   and confirm the webhook subscription before activating the line.
3. Store one connection per line with a unique active owner per phone number
   ID. Assign a new connection UUID and activation time on each new grant.
   The pilot's deterministic identity and zero start time apply only to its
   fixed test assets. Do not overwrite another tenant's binding or reuse
   the SMS helper that selects one row per tenant and channel.
4. Use durable claims and a queue before acknowledging production messages.
   Scope conversations, drafts, permissions and delivery receipts by tenant
   and connection. Start in draft review. Recheck sending permissions and the
   service window at dispatch. Disconnect must deactivate the grant, cancel
   pending sends and retire its credentials.

Before launch complete [Tech Provider verification and App Review](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers)
and the applicable [customer onboarding steps](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-customers-as-a-tech-provider),
including billing setup. Never reuse pilot tokens for a customer.

## Offline verification

```sh
python tests/run_offline.py tests/test_whatsapp_pilot.py tests/test_whatsapp_calls.py tests/test_whatsapp_live.py tests/test_whatsapp_call_ending.py tests/test_whatsapp_receipts.py tests/test_whatsapp_crm.py tests/test_whatsapp_crm_database.py tests/test_whatsapp_isolation.py -q
```

The tests use synthetic signed payloads and a substituted Graph transport.

## Isolated hosted test

Run `app.whatsapp_pilot:hosted_app` with one worker and access logs disabled.
Use the isolated build command above for this service. Set `WHATSAPP_CLAIMS_URL`
to the private address of a dedicated Key Value instance. No production
configuration or database credentials are needed. Use a dedicated synthetic
tenant UUID for a standalone test with no BLAM8 data connection.

Until any of the three Meta secrets is set, only `/healthz` is exposed and
reports `configured: false`. Set all remaining variables in one deployment.
A true value means configuration loaded. Verify delivery separately. A store
outage returns 503 for qualifying messages. The atomic rolling limit and
duplicate checks survive web process restarts. Free Key Value has no disk
persistence and restarting that store can clear the claims. The hosted
service is suitable only for the single tester. Keep automatic deploys off.
