# Concierge request evidence coverage

The business tool loop keeps a request-local evidence record before a work-status
answer or shared-writer handoff. This is deterministic infrastructure, not proof
that a real model understands every request or produces a factually complete reply.

## Scope and identity

The existing final-answer and voice-draft contracts require `work`: an empty string for unrelated requests, or a title or ID
quoted from the owner's current request. It is an identity hint, not evidence.
The application validates that it occurs in the request and matches returned work.
If the model declares a full returned title, the gate may recover the shorter
identity from the lookup's query when that query occurs in the owner's request
and uniquely anchors that returned title. It still assesses every candidate for
that query; a full title cannot hide ambiguity or an incomplete result window.
Generic progress/waiting phrases provide a conservative omission backstop; there
is no industry catalogue or separate classification call. Unrecognised phrasing
still depends on the model's declaration. An unresolved reference to earlier work
must be clarified rather than importing another turn's evidence.

When coverage is already required but work is undeclared, one distinct query from
this request's successful conversation or work searches can supply a lookup hint.
The bounded phrase must occur in the current owner's wording and must not be the
explicit recipient name. Case/whitespace variants count as one phrase; competing
phrases do not select a winner. Contact searches, message bodies and prior turns
cannot supply this fallback. The hint establishes no work identity or facts:
CRM uniqueness, completeness and exact-detail checks still apply. An ordinary
non-work reply does not become a work lookup merely because it searched mail.

Current work defaults to open candidates; explicitly historical states remain
distinct. Multiple plausible IDs or incomplete candidate windows cannot select
an arbitrary winner. A primary contact never selects the recipient. For a named
recipient in a guarded reply, structured contact identities must match that name
and address, or the verified conversation must have resolved the requested name.
The primary contact and recipient can legitimately be the same person.

## Reads and correction

`concierge_coverage.Coverage` wraps the same scoped executor used by the model.
It separates invocation, returned/empty/error/restricted results, identity matches,
bounded results and exact recorded detail. Up to 40 read receipts stay in memory
for one request. No new table, cache, model or provider is introduced.

A search summary is not the full work evidence. Recorded state includes stage
and permitted custom fields; exact detail also carries bounded activity. Unknown
collection completeness remains unknown. Truncated material fields and incomplete
candidate windows prevent claiming sufficient coverage.

Before a final answer, one automatic read may search a validated title across
statuses or inspect a reliably identified work ID. It uses `list_deals` through
the existing permission/entitlement executor. It never repeats an identical
lookup, chooses from ambiguous/partial candidates, runs after cancellation, or
extends the existing ten-round loop. A corrective search may require a subsequent
ordinary exact-detail call selected by the model. That is still within the same
loop; there is no second automatic recovery. Exhaustion or unavailable evidence
produces an explicit limit without a proposal. Unresolved identity asks a question.
This also applies to recovered query hints: a missing search and missing detail
cost one automatic search and one ordinary model-selected exact read, followed
by a final answer within the existing rounds. A search summary cannot authorize
drafting, even when no correction allowance remains.
After an automatic correction, typed turns must continue through a supported
lookup or the final-answer tool. Plain prose cannot silently replace the action
contract. This uses the existing rounds and permits further ordinary lookups.

The existing `tools_ran` effect-safety flag retains its meaning. Coverage is
separate. Existing background workers inherit the same gate; the configured split
planner/reviewer pathway is unchanged. Each worker attempt has its own evidence;
the two possible attempts share one automatic-correction allowance for that task.

## Writer and channel boundaries

Typed/background reply composition still uses `ReplyHandoff`, which checks the
latest permitted recipient thread and mailbox, retrieves Knowledge and calls the
shared email writer. Selected references retain their whole source field, qualifiers,
date and identity. Unsent agent drafts cannot establish an agreement or completed
action. Guarded work handoffs include the matched work row and all returned
recorded fields, even if the model selected only correspondence. Correspondence
required by the request also crosses the handoff with its full retrieved text,
contact, subject and date; source coverage alone is not writer coverage. Unrelated work
or supporting text without a verifiable connection is refused. The existing
eight-item/6000-character evidence bound is retained; oversized input is refused,
not silently chopped. An offer remains quoted as an offer, never a consent flag.

Permitted lookup results can expose a draft_refs map from returned paths to
temporary IDs. Typed and background replies select these IDs in content. Voice
uses evidence. Each exact work row has one ID covering its fields and activity.
Search summaries alone cannot supply that row. Correspondence exposes the
retrieved customer text and sent replies separately. Truncated text and unsent
replies are ineligible. IDs resolve only in the issuing request. The map stays
outside the coverage ledger and writer input. At most 24 references per result
and 128 per request are issued. A limited map signals draft_refs_limited.

A work reference may supply an identity hint only through the same owner wording
checks. An exact read retains the earlier matching search phrase, including its
ambiguity and completeness checks. A changed work snapshot is rejected. Missing
work retrieval still requires clarification or the existing corrective lookup.

For an invalid single typed answer selection, one remaining loop round can
request replacement IDs using only the answer tool. The original recipient and
action stay fixed. Invalid replacements and invalid bulk selections fail before
composition. Voice reports invalid selections through its existing tool loop.
No routine model call is added. Reference maps add variable lookup context.

If no draft proposal
was produced, a claim that the draft was queued, saved or sent is replaced with
an honest missing-draft status rather than persisted beside a contradictory warning.

Voice uses the same coverage object before entering its effectful `draft_email`
route, then passes supporting records to the existing reply/new-message writer.
The route records that transfer separately from a confirmed typed writer call.
Existing view-as, booking, hold, auto-send and approval policies are unchanged.
Incoming email processing does not pass through this Concierge gate.

Streaming rounds are buffered until their declaration is known, because `work`
can follow `reply` in structured output. Unguarded chunks are then forwarded;
guarded work answers are emitted only after coverage finalisation. This adds no
model call but delays first spoken text by up to a round's generation time. It
prevents a provisional claim escaping before the final gate. Cancellation remains
authoritative.

## Receipts, cost and limits

Existing trace storage receives `concierge_evidence` with outcome, work identity,
read boundaries, correction reason/result/timing and subsequent metered usage.
Writer selection and actual handoff are separate states. Raw ledger contents stay
outside the model prompt; only a corrective result enters the current conversation.
No permanent extra model call is added. Corrective retrieval itself uses no model;
subsequent existing-loop rounds are counted by the original usage mechanism.
Prompt/tool measurements and real-caller snapshots must retain the existing
14000-token estimate ceiling.

Coverage certifies source availability, conservative identity checks and handoff,
not semantic truth, complete consent interpretation or authorization to disclose.
The writer must preserve qualifiers; existing validators retain authority.
Scripted tests establish plumbing and enforcement, not autonomous tool selection,
classification recall, omission rates or customer-facing writing quality. Those
require a separately authorized real-model and user acceptance experiment.
