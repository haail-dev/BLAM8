# WhatsApp test number

This branch contains an opt-in FastAPI entry point for testing a single
WhatsApp Cloud API number and one consenting tester. The normal BLAM8 server
does not load it. There is no customer account, AI, database connection to
BLAM8, campaign, call handling or inbox integration in this phase.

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

Only signed recent text pings qualify. A message without a matching sender
number is ignored, including an identifier-only event. Bodies above 1 MiB
are rejected. An in-process task sends the fixed reply after acknowledgement.
A process crash can lose that task. A timeout or rejection consumes the
attempt, so check the device and token before sending a fresh ping.

The ignored `data/whatsapp-pilot.sqlite3` file holds only hashed inbound
message IDs and timestamps. Use one persistent working directory. Claims
are limited to 20 per rolling 24 hours and cleaned on subsequent attempts.
Events more than 15 minutes old are ignored. Do not reset the ledger while
testing or share this endpoint with production numbers.

## Offline verification

```sh
python tests/run_offline.py tests/test_whatsapp_pilot.py -q
```

The tests use synthetic signed payloads and a substituted Graph transport.
