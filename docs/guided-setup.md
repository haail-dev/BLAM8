# Guided setup on actual application pages

After About you and Customer inbox, saving Voice opens the first applicable
settings question. An owner who already saved Voice can refresh or follow an old setup link to reach the same question automatically. New guides visit Records and workflows, Charges and payments,
and Diary before Knowledge. Returning owners resume their saved question and order.
Owners who completed the earlier onboarding flow keep access to the application.

After Voice, owners with Records and workflows available choose whether to set
it up. The form offers Set up records and workflows, Not needed, or Decide later,
with examples of the details they could track. The assistant shortens the first
button to Set up so the choices fit on one row. Opting in opens
the first record question. Either skip choice moves directly to the next
available group, normally Charges and payments for a new guide. Setup records the distinction and preserves
saved CRM data. Owners can change individual choices later under Setup >
Records and workflows. An existing walkthrough resumes at its saved question.

Related records opens with a shared record-type picker in the form and assistant.
When chat proposes record types with details, the form groups those details by
record type. The assistant shows the complete batch for editing and explicit
acceptance. Opening an older group-only review reconnects its pending details.
Next advances after the owner resolves the suggestions.
BLAM8 can suggest multiple types from the owner's submitted business details and saved
knowledge. The owner can select any suggestions that fit or add a custom record type. Unticking
a blank custom type removes it from both views. A named type stays available to
select again. Next requires a named selection or an existing saved type. It
saves the selected names together and opens Information and evidence, where details
can be added. Previously saved types keep their fields and stages. Not needed on the record-type picker applies to record types alone. Progress and follow-up follows Information
and evidence, then setup continues to Diary.
Closing the assistant lets the owner continue in the form-based review.
On arrival at Record fields, the owner reviews one saved related type at a time
alongside customer fields. Without related types the page starts with customers.
Both panels share the same selections and allow a custom field in each scope.
Company and deal fields are under Other record fields. Suggestions use the
owner's setup evidence. When there is no customer-specific suggestion, an optional
phone number is labelled as a common option. New CRM fields collect shared details
passively. Next saves selected fields and advances to the next type, then to
Progress and follow-up. No extra fields keeps existing settings. The full CRM editor remains available in settings.

Conversational fields for the current saved related record stay in that record's
guided review. The picker remains visible while the existing card offers Edit,
Accept and Leave; Decide later retains the proposal without saving its fields.
An earlier held field proposal is restored on read, including one with an old
missing-group diagnostic, using the current verified saved groups for preview.
Acceptance still checks the exact card, answers and settings revisions. The last
accepted field advances the record review in the same atomic save. Pending review
and reload restore the existing proposal without another model call.

After a record's fields are accepted, the assistant shows one saved confirmation
from the committed card receipt alongside the next record's question. Reopening
the page or replaying that receipt restores the same confirmation without a new
conversation, settings or model write. The current question includes the record's
identity, not only the shared information step. Explicit acceptance reveals the
next question; background refreshes preserve an owner reading earlier history.
Local synthetic coverage: `test_guided_acceptance_feedback.py` and the
current-record cases in `test_guided_setup_browser.py`. Live verification remains
a separate release step.

The guided CRM pages count related records, record fields, pipeline stages and
gone-quiet nudges as sections 1 through 4. The form and assistant show the same
section number. Next on the pipeline page opens the reminder question.

Progress and follow-up offers pipeline stages based on the owner's goals and
workflow. The selected record types and fields give context. Suggestions start
unchecked. Both the form and assistant support custom stages and show which
outcomes close an enquiry. Next saves selected stages and opens the reminder
question. An explicit earlier follow-up interval can be offered for confirmation.
The owner can also enter days or keep the current threshold.
Completing this question opens Diary. Export tools belong in ordinary CRM
settings. Guided onboarding has no data transfer controls.

On Record fields, Help and the B button reopen the assistant. After the contact
field review, the guide asks about Companies, then Deals. Choosing Needed highlights
that form. The owner saves each field with Add and chooses Next when finished.
Blank forms explain what a field is and give examples. At field review the guide
shows saved fields and outstanding choices. Setup receipts remain accessible
through Earlier conversation.
Suggested stages, related records, booking requirements, diary services and resources,
and packages appear beside the corresponding form. Editing the proposal updates its
preview. Accept saves the selected changes and refreshes the form.

A clear relevance answer can advance the guide while the assistant asks for a
field detail. Pending contact fields appear under Contacts and in the setup
record. The field review shows how missing values are handled, who can see them,
and which defaults were used. Expiry reminders appear for expiring fields.
Accepting a proposal writes the field to the business settings. The accepting page refreshes after the server confirms the save. Other open tabs with affected forms receive the change notification.

The introduction has one route: its Start/Resume button and the assistant's
matching button call the same guide action. The old grouped-review shortcut is
not offered there; remaining setup nudges elsewhere lead to the guide entry.
The grouped review remains an internal summary route. Moving through the guide
opens the relevant page and fields without a tour outline. Keyboard focus and
unsaved proposal indicators retain their own styling.

The introduction, all three grouped reviews and their native setup pages reuse
Knowledge's onboarding shell: the B mark, BLAM8/Automate identity header, seven
progress positions, card, background and assistant gutter. Progress names disclose
labels without navigating or saving. Saved group reviews determine ticks; the
current guide section determines the active group, including when two groups
use the same settings page. Pausing retains this layout on setup pages; ordinary
app pages and completed or dismissed setup retain their normal application shell.
The header and seven progress positions stay visible while the guide reveals
fields. The mobile guide keeps the native form scrollable above its assistant sheet.

`guided_setup.registry()` accounts for the complete native setup catalogue.
It defines bounded routes, anchors, small decisions and dependent batches. The
guide never accepts model selectors or arbitrary navigation destinations.
Knowledge is the final onboarding review. Existing grouped review and
deep links remain available as a summary and fallback.

The guide uses additive `onboarding_state.guide` metadata and the existing
compare-and-swap RPC from the grouped onboarding migration. Position,
explanation coverage and review are separate from operational settings. Next
and Back never apply settings. Exact earlier setting answers can prepare a
proposal on arrival at their owning decision; accepting it remains explicit.
Pause keeps the current question and pending
cards; explicit deferral keeps unresolved choices visible. Completing all
explanations cannot make a section reviewed or make bookings/payments ready.

Conversation uses the existing Help model, provider, catalogue and typed card
adapters. Factual answers use an additional bounded schema only while a factual
guide question is active. The server checks exact question, scope and types.
Operational suggestions must belong to the current registry decision; they
remain proposals. Existing card edits and acceptance reconcile linked answers,
superseded history, proposal revisions and receipts through the same atomic
metadata/card writer. Unrelated native card behavior remains supported.

Each proposed value carries a source: `owner_said`, `owner_site`, `inferred`
or `assumed`. Guided turns give the model the setup context pack
(`setup_context.py`) as BUSINESS CONTEXT. An `inferred` value names its reason
and up to three signal ids from that pack as `evidence`. `setup_inference.resolve`
settles every value before a card is written:

- an owner's or website value stays;
- an inferred value stays when its evidence is known and the owner stands
  behind at least one cited signal (confirmed, submitted, saved configuration,
  or their saved website and Knowledge text); a stricter-than-usual
  customer-facing value is marked `check`;
- any other value takes the native editor's blank-row default, the "usual
  setting", filled explicitly where the row checks demand the choice; a
  stricter customer-facing value without evidence is reset and the owner is
  asked in plain words (`setup_wording.py`) whether they want it;
- a new row missing a field with no usual value (its label, say) is held back
  with a question, and the rest of the proposal goes ahead.

These rules cover related records, customer fields, pipeline stages and
booking requirements. Other rows (diary settings, invoices, scalar CRM
settings) keep the stricter rule: an owner turn carrying an assumed or inferred
value there is refused, and a draft leaves such a row out.

An industry name or template is never evidence. The general Help prompt keeps
its stricter source rules, because only the guided server checks evidence. A
reply covering two pages keeps the current page. A turn of considered notes
only ("leave it as it is") is stored and keeps the assistant's reply. When a
proposal still cannot be used, the error detail leads with the assistant's
reply. Card lines carry `reasons` built by the server ("You said", "From your
website", "Suggested: …", "Check this"), with usual settings grouped on one
line.

On arrival at Related records, customer fields, CRM settings or Booking
requirements with nothing suggested yet, the browser requests one draft
(`POST /app/setup/guide/draft`, `setup_draft.py`). The model drafts from
BUSINESS CONTEXT, the server settles it like any turn, and the result is an
ordinary card; rows for another question on the page are held. Each page is
drafted once, recorded in `guide.drafts` even when the call fails, so a reload
never repeats it.

`proposal_forms.js` projects supported scalar values into real owning controls.
Their pre-projection values remain authoritative for dirty-save and device-sync
serialization. Enter and native form submission are blocked while a proposal
owns controls. Selects and compound choices use the existing typed card editor;
the visible preview is labelled Proposed — not saved. Composite native editors
currently identify some rows positionally or by editable label, so the guide
highlights their real editor and retains editing on the stable card line ID.
It does not select a dynamic native row by its label or array offset. Unsupported
catalogue controls use the actual native editor explicitly and remain unresolved
until the owner reviews or defers them.

Card Accept uses the visible exact line IDs and native preview. Changed config,
card or answer revisions require a fresh explicit review. A response failure
requires read-back before another write. Accept and page navigation prompt
before discarding unrelated unsaved edits. Projection restore detects conflicting
device drafts and removes a misleading preview. Device sync remains enabled.

Related catalogue controls are grouped into owner decisions. A proposal adds
durable explanation stops for its affected native controls, with the same card
available throughout the pending review. While the current suggestion is open,
Next is dimmed. Activating it explains how to review the outstanding changes
in a status message above the composer. Once every line is accepted or left,
Next moves past that card's explanations. An owner already reading one can
resume there and continue directly to the next decision.
The assistant opens at the current question. Scroll up within the chat to read
earlier discussion. Recorded field choices show their original question, options
and selected answers. On phones the actual relevant page stays above the assistant,
with an Expand page control. The assistant's header remains a resize handle:
dragging it (or its arrow keys) sets the sheet height, which the guide keeps for
the session and clears when Expand page is used. In the onboarding shell the
Diary page's card heading is visually hidden, since its progress step already
names it. No cloned form or screenshot replaces the editor.

Starting the guide carries forward reviewed Knowledge answers with their source
and exact identity, plus the owner's About you description. Unknown or stale
source answers remain unresolved. No extraction alone acquires approval.
Changed or removed Knowledge invalidates its imported answer in the current
guide view, retains the earlier value in history and blocks old pending-card
acceptance. The owner can explicitly choose the earlier or updated answer;
this revises the same pending card and still requires Accept to save settings.
Owner-edited or accepted settings retain their independent authority. Reads
derive freshness without writing metadata; explicit mutations persist it.
Advancing past the last item opens the next section directly. A section with
open decisions is marked deferred. Its answers and pending settings remain
available in their existing editors. The read-only
Diary page closes the Diary group, after its settings, and a fresh tenant can
see it before configuring intake; this does not bypass validation for creating
a booking.

Guide orientations do not stamp whole legacy tours complete: unseen Diary,
Money, Today and Inbox
topics, including explicit drafting activation, retain their existing behavior.
No guide action creates bookings, invoices or payments, sends messages, enables
drafting or changes saved operation through relevance choices.

## Diary discovery

The Diary choice comes before calendar and booking settings. It explains separate
calendars, booking availability and the details customers may need to provide.
Set up opens diary discovery. Not needed and Decide later each record the owner's
choice and advance to Knowledge in a new onboarding guide. Returning owners resume
their saved question.

The Diary guide stays on the settings page through three sections.

1. **Your diaries.** Select suggested diaries or add names in the assistant composer.
   Once a diary is selected, the composer names the selection and the diary Next
   will open. Choosing Next or saying “that’s all” starts the first diary.
   “Let’s set up” followed by a selected diary name opens that diary first.
   Volunteered details appear for review on the corresponding card. Each open
   settings card shows its position in the list and asks about a missing detail.
2. **Time and availability.** Each diary expands in selection order. Review the
   suggested values, enter your own settings, or leave a detail for later. Choose
   whether this diary takes customer bookings using the explicit Yes/No control;
   who arranges entries and their timing never select that permission. A booking diary can cover several
   saved services. An explicit answer for the open diary fills its field, whether
   it came from this conversation or an earlier setup step. If an earlier answer
   points to a setting the owner has yet to choose, the assistant offers it in
   chat with its source. Edit, Accept or Leave each suggestion there. Accept
   fills the form and Next saves the diary. Each service can link to one diary.
3. **Booking requirements.** Only diaries that take bookings open for review.
   The others appear muted. Add a suggested detail or write a requirement on its
   own line. A loading indicator appears while suggestions are being prepared.
   A checked requirement button stays highlighted and clicking it again removes
   that detail. Text edits update the same selection. Next saves requirements for
   that diary. On the last booking diary, the continuation button saves the list and
   the assistant identifies diaries skipped because they take no bookings. An empty list is valid.
   After the last applicable diary a new guide continues to Knowledge. Earlier guides continue to Charges.

Named diary requirements are checked when the office assistant handles a booking
and when a customer books through the portal. A linked service identifies the diary.
For an unlinked booking the assistant identifies the diary from the conversation
or asks for clarification. Existing business-wide requirements still apply.
Accepting diary settings does not activate scheduling. Existing sessions already
partway through the older question sequence can switch to the cards and keep their answers.

Before asking, the guide reads one shared business picture
(`src/app/setup_context.py`): confirmed answers, saved and current Knowledge
answers, the interview description, saved configuration, record fields and
their dates, and counts. Every fact has a stable id, a trust tier and its
source. The industry label, pending Knowledge and message content are not read,
and booking settings the owner has not confirmed are gaps, not values. Hours
can be offered as "Is that right?" only from confirmed settings or the owner's
saved words.

On discovery stops the model returns answers only; no settings proposal is
possible. One message may answer several questions for several diaries. The
server validates every diary, question, value and cited fact, saves the valid
answers in one revision and writes the reply from what was saved. Hours from a
message stay a proposal to confirm, a different answer to an answered question
is offered as a change, and a diary name the owner did not use is offered for
them to add. Diary answers use their own `diary` scope.

The full native settings editor remains available through All Diary settings.
Shared working hours, resources, scheduling activation and the business-wide intake
checklist can be configured there. Closing the assistant preserves the current
saved diary and section.

## Local verification and release

`tests/test_setup_context.py`, `tests/test_diary_contract.py`,
`tests/test_diary_profile.py` and `tests/test_diary_discovery.py` cover the
shared read, typed answers and scope, skip rules and support states, and the
discovery HTTP journey with disposable SQL, including the 24 October owner
sentence, multi-answer saves and the settings hand-off.

`tests/test_guided_setup.py` covers the real Help caller with synthetic model
transport, native card validation, HTTP handlers and disposable SQL. The notice
and horizon fixture prepares 24/60, edits to 24/45, checks the pending review,
then accepts the exact values and checks resumed answers and receipts. The
off journey finishes with no scheduling or invoice row.

`tests/test_guided_setup_browser.py` drives trusted native Chromium input over
loopback HTTP and disposable SQL. It covers the settings handover,
diary discovery through to a confirmed profile, same-card explanations, scalar and weekday
previews, direct edits, native submit protection, Accept, pause/resume and device
restore. Screenshots cover phone, narrow phone, tablet and desktop layouts;
reduced viewport checks are separate from real on-device keyboard testing.

The `20261023_guided_setup.sql` migration extends the existing atomic writer's
page allowlist to the remaining native guide domains. It adds no grants or data
backfill. Its rollback restores the prior allowlist while retaining metadata and
receipts. The grouped onboarding and native setup-card migration chain must
already be installed. Deployment and
live E2E testing are separate release actions. Native Chromium emulation does
not establish real mobile keyboard behavior or live model quality. Usage and
time savings remain unknown unless directly measured.

At the final progress-stage question, **Continue to Diary** explicitly keeps the current settings and records section progress in the same save.

When the owner names pipeline stages in the first Progress and follow-up answer, the guide shows those stages for approval immediately and asks about the reminder afterwards. Returning owners with a held stage proposal see it after saving their reminder. If the saved settings or card revision changed, the proposal offers **Review current difference** before acceptance.

Direct answers are visible on factual question cards. The footer saves an entered or edited answer and advances in the same request. When Next is available it shares the composer button position with Send. Entering a message shows Send and clearing the message restores Next.

Confirming a service recap requests a review card. Diary service proposals can cite saved Knowledge for names, durations, prices and timing. Unspecified optional clears are omitted and unsupported choices get a specific follow-up question. Accepting the card saves the service settings.

## About you

About you opens with a visible overview, followed by a question about business
type. A single message can supply the type, trading name, business description,
goals and optional website. The assistant fills empty fields when it can copy
the owner's wording directly. Rewrites and changes to existing values appear
in review cards. Required answers have Edit and Accept. A website suggestion
also offers Leave. While suggestions are pending, the guide explains how to save
accepted answers. The opening explains where to answer. The guide then asks
for the next missing required field and also follows
edits made directly in the form. Owners can select several suggested goals,
toggle them off, then choose Use selected goals to fill the editable answer.
The form shows Continue once all four required
answers are filled. Next and Continue submit the same reviewed details. Portal
branding is available in Settings.

## Customer inbox

Choose Google or Microsoft on the form or in the assistant. Both show the
same selection. The separate Connect button starts provider approval. When
Google invites apply, the form checks the invite address and keeps the
verification explanation under Disclaimer. Once the invite is found, Connect
Gmail under the assistant's confirmation submits the same form. Microsoft goes straight to its
Connect button. After a connection, the import choices and Continue to Voice
are available. Scroll up in the assistant to see earlier About you answers.

## Voice

Voice keeps all four editable fields in the wizard form. The assistant dock asks
about the first missing required value. Clicking an answer fills that field
immediately and shows the next missing field. Suggestions from typed replies
require review. Required fields offer Edit and Accept. Optional writing notes
also offer Leave. Accept copies that
item into the form. Next in the empty composer uses the same save action as the
form's Continue. Pending suggestions must be resolved before either can advance.

## Knowledge

Knowledge opens with an example customer email based on the business description
and goals from About you. Until knowledge is submitted, the enquiry shows a waiting
indicator. The owner can add a website or a manual note below the enquiry. The form
and assistant both show suggestion cards from earlier setup. Accept saves that note immediately from either view. Edit changes the proposed
wording until the owner accepts. Unused suggestions stay outside Knowledge.
Confirmed setup decisions determine which subjects need evidence, including booking
instructions, customer details, financial documents and the owner's enquiry subjects.
A broad or ambiguous enquiry goal prompts one scope question. The website reader
prioritises outstanding subjects within its existing page and model budget.
A cited website claim can answer a specific subject after its note is accepted.
An edited claim needs a fresh evidence link when its wording changes.
The owner can link a saved business note to a subject or select **Answer in chat** for that question.
The reply appears as a card. **Edit** makes its heading and text editable in place.
**Accept** saves the displayed wording against the selected question. Changing linked wording requires checking its coverage again. Saving the reviewed
notes prepares a reply to the same enquiry using saved business Knowledge and the
business's reply style. The owner can approve the reply or update their Knowledge
and check it again. When the writer would hold the reply, the owner sees the reason
and can try another enquiry.

## Wide onboarding layout

The desktop story opens when the viewport is at least 1,152 CSS pixels wide and
occupies at least three quarters of the available screen. About you opens on the
left with Coming up on the right. From Customer inbox onwards, Previous sits to
the left of the active form. At workspace widths of 1,370 CSS pixels or less,
Previous moves below Coming up on the right. Each decision gate precedes its
settings. Existing guides finish in their saved order. Inspecting a collapsed
step or a Knowledge suggestion keeps the current form and assistant conversation
in place. Only the normal form and guide actions advance setup.

The assistant opens in its right-hand panel by default. Closing it leaves the
current step in place. The B launcher reopens it, and the wide layout remembers
that preference for the session.

## Summary cards

Use Summary cards for a list of saved items that each have their own settings.
In Services & durations, each closed card shows the service name, duration and
price. The chevron opens that service. The editor shows the everyday fields
first, with optional rules grouped by task. Use the existing muted settings
border around the card and spacing between its sections.

New items open for entry. The removal action names its item and offers Undo
until the owner saves. Accepting a proposal shows the saved items collapsed.


### Charges and payments permissions

The Diary handoff opens a choice in the assistant. On mobile the page stays
visible above the conversation. Closing the assistant reveals the form controls.
The three choices appear below the question in the conversation. After a choice is saved from chat or the form, its question and selected option appear in the conversation history.
Set up in BLAM8 opens Documents and responsibilities. Choose quotes, invoices or payment
tracking, then choose Track only or Draft for my approval. The page and chat
share the selections and Next saves the business's live permission.

Handle outside BLAM8 skips the three money sections and pauses customer-facing
financial drafting, automatic quotes, deposit and balance requests, and
financial reminders. Decide later skips onboarding while preserving the current
live choice. Existing financial records, issued documents and payment links
are retained. Track only permits internal tracking for the selected items.
Draft for my approval allows drafts within that scope and requires a person
to approve financial messages before dispatch.
Owners can change the live permission under Money assistance in Charges setup.

During onboarding, Handle outside BLAM8 and Decide later save the choice and
open the next applicable step, normally Diary in a new guide. The selected answer
stays in the assistant history. Choosing Set up in BLAM8 opens the settings first.
Completing the last money setting continues along the same saved itinerary.
