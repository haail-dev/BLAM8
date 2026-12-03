# Concierge chat presentation

The shared Concierge panel serves the page and mobile modal. Assistant messages
align left and owner messages align right. Both fit their text up to 95% width.
Tool activity is a left-aligned text trail, without pill borders or card fills.
Active words use a bright pink-and-blue text shine and stepping ellipsis;
completed words use a muted version of their Text, Live or VC group colour.
Each completed lookup stays tappable when it has lookup details. Entries are
comma-separated and the completed turn ends with a full stop. The initial
request status uses the same plain-text presentation.

Typed drafts and proposals open in a review dock above the composer. The wide
desktop page puts that same dock at the bottom of its existing sidebar. One
original card node retains its edits and action handlers; a transcript reference
reopens it, and the prepared-item selector switches between retained cards.
Collapse review hides the content without dismissing or executing anything.
New typed proposals open expanded, including recipient and subject details.
Like the Inbox draft dock, editor height grows with content up to the available
panel height after subtracting controls and metadata. Longer content scrolls.
The same sizing applies to proposed drafts and existing email drafts. Settled
receipts remain available through their references without live action controls.

## Who writes a customer reply

Incoming mail continues straight through the email pipeline. Concierge can
read the conversation when asked. Reading an existing draft requires no
new composition.

For an explicit typed reply request, Concierge looks up the recipient and
selects supporting facts. The email writer handles the wording using that
mailbox's settings, Knowledge and conversation. The writer has no booking
or send tools in this path. Its additional model usage is recorded under
`concierge_email`. Background reply tasks use the same handoff.

Concierge presents the result for review. Confirmation places the edited
reply in the inbox for approval. If the recipient, selected evidence or
latest message cannot be verified, no replacement body is silently used.
Booking checks can still hold a draft or require a booking decision first.

Voice replies retain the inbox redraft workflow and its configured send
policy. New voice messages retain the outbound composer. Both can receive
selected facts from Concierge. Showing an existing voice draft leaves its
wording unchanged. The questions-only widget cannot create a review card.

See `tests/test_concierge_shared_reply.py` for synthetic handoff and review
checks. Approval behaviour for invoices, quotes and reminders is separate.

When the booking check holds a proposed reply, Concierge uses the card's
reason and editing guidance in the chat and saved history. The draft stays
editable. Nothing enters the inbox approval queue until the owner confirms
and the current wording passes validation. Sending still requires inbox approval.
Grouped cards identify held replies so the owner can leave them unticked.
Reopening a waiting reply checks it again and reports any current hold.

When an explicit typed request to draft an email returns no review proposal,
turn completion labels the remaining wording as text only, with no draft card
to approve. Useful prose stays visible; the notice is saved with the reply.
This bounded fallback recognises direct draft/compose/prepare/write requests,
including polite prefixes, rather than classifying every possible phrasing.
Ordinary informational answers and the separate voice/task drafting paths keep
their existing receipts. No model retry, proposal approval or send is triggered.

Narrow page and mobile modal layouts retain the two-page swipe strip for task
lists and Waiting, with no persistent edge arrows. Opening a typed review from
Waiting returns to the dock above the composer. Voice cards retain their
existing stage and Waiting focus paths. Returning focus to the composer alone
must not scroll the strip back to the chat. The desktop modal remains one panel.

The narrow layout replaces the circular waiting shortcut with a compact Waiting
count between Explore actions and Clear history, centred below the composer.
It has a transparent fill and a slowly moving amber hazard border. Tapping it
reveals and expands Waiting for you. It disappears when there is nothing waiting.
Wide layouts retain their existing waiting shortcut and side-by-side column.

In Live Concierge, the circular bottom-right arrow or the Right Arrow key opens
the side page when it has items. Settings is hidden while the cards are showing.
The return control or Left Arrow key brings the voice screen
back. The voice controls slide out as the cards slide in over the same stationary
water and glow. The BLAM8 mark belongs to the voice orb. The same controls work in the full page and the modal.

Closing settings opened from Live Concierge returns to voice paused. Settings
opened from text returns to text. The debrief button shows Working until its
topic finishes and ignores further presses during that request. Topic counts
reflect the groups included in the current briefing. A pending draft's
thumbs-down opens the correction assistant for that draft. The owner reviews
the proposed rule or knowledge edit before applying it and reviewing the redraft.

When the voice screen opens the mobile side page, the page content clears the
iPhone safe areas on all four edges. Empty space in its transparent overlay
passes taps through to the voice background; the panel controls keep their own
touch targets. Settings sits at the top-left with a corrected, legible gear
icon. The Context button, context review overlay, and red round-count meter are
removed from the voice screen.

The public/onboarding Assistant's notice shine is broader, more angled and
slightly faster. It remains a text effect. Reduced motion stops the shine,
stepping dots and hazard border. Forced colours retain static readable tool text.

## Progress boundary

Typed foreground requests send tool-start events and one final response. These
provide the compact activity trail; they do not report task-group boundaries.
Background task batches run in priority order and expose task status through
polling, but do not stream each internal lookup into the chat. Completed voice
lookup trails share the presentation; this change adds no voice event transport.
No fabricated grouping, progress percentage or live background-tool feed is added.

## Local verification

`test_concierge_review_browser.py` renders the shipped panel and runs its complete
controller and sidebar in isolated Chromium with synthetic responses. Exact
960×1040, 1440×1040, 390×844 and 390×500 CSS viewports cover short/long drafts,
edits, collapse/reopen, pending-card switching, repeated proposal identities,
background refresh with history reading, and the existing proposal/draft approval
payloads. These checks never connect to a tenant or send a real email.

Focused offline coverage lives in test_concierge_full_width.py,
test_column_on_phones.py, test_concierge_sidebar.py,
test_live_screen_links_and_waiting_focus.py, test_concierge_waiting.py and
test_concierge_transparency.py. Browser checks use synthetic messages and mocked
responses: saved and live layout, narrow wrapping, Waiting navigation, automatic
action reveal, tool-start/next-tool/completion, tappable lookup details, animation
and reduced motion. These are local checks, not deployment or tenant-data proof.
