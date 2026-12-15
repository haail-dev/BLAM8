# Product knowledge and maintenance

Cross-device onboarding and signed-in Assistant checkpoints are implemented
behind the disabled `DEVICE_SYNC_ENABLED` rollout flag. A separate migration
and release verification are required; see [device sync](operations/device-sync.md).
Business Concierge history also refreshes on other devices without forcing app
navigation. These source changes do not claim production enablement.

This is the current source and maintenance contract. Implementation in a checkout
is not proof of deployment, provider readiness or availability to a tenant.

## Sources and authority

| Concern | Owner |
|---|---|
| Capability evidence and affected surfaces | `src/app/product_inventory.py` |
| Settings definitions and supported proposal controls | `src/app/setup_catalogue.py` and existing schemas |
| Business reads and confirmed actions | `src/app/concierge_data.py`, `src/app/concierge_actions.py` |
| Access | Existing module, People, route and executor gates |
| Public prices, plans and entitlements | `src/app/plans.py`; metered allowance enforcement also lives in `src/app/usage.py` |
| Authored articles | `src/app/platform_articles.json`, stable IDs retained on rename |
| Business-neutral instructions | `src/app/product_guides.py` |
| Current help bundle and offline refresh plan | `src/app/platform_content.py` |
| Public human-facing route inventory | `src/app/pages_index.py` |
| Verification and rollout qualifications | `docs/verified-behaviours.md` |

The platform catalogue adapts these owners rather than replacing their validation
or introducing another settings writer. It receives modules and permissions;
industry names and business descriptions cannot grant capability.
Keep business vocabulary, facts and user-chosen presets in tenant context.

## Agent and public content

Public questions, scenarios and signed-in product help read the current local
bundle. The owner's typed and voice assistants have the same read-only product
tool. An exhaustive request returns the complete capability index and the actual
setup definitions, not a nearest-neighbour sample.

Single-pass public, scenario and signed-in help prompts include all compact core
guides, with their availability qualifications. Keyword ranking selects additional
articles; it cannot exclude a core guide merely because a multi-part question
matches other topics more often. The signed-in Agent's repeatable product lookup
still supports focused and exhaustive requests. Neither path gains write access.

The shared guides distinguish message-send approval from recording customer quote
acceptance, including acceptance received by phone/email. Knowledge guidance covers
draft correction versus final admission, separate owner/source attribution and the
30-day raw-evidence expiry, which does not delete approved Knowledge. Expired-source
drafts remain manually reviewable. Customer-facing answers explain account/setup
limits without quoting deployment flags or migration instructions.

Regression checks verify that multi-part questions and vague follow-ups receive
the relevant core evidence. These checks do not prove a model will use it correctly:
repeat the actual prospect questions with the live model, including unsupported
requests and requests to act from public chat, and inspect the answers before release.

Availability distinguishes unknown context, permission required, module required,
preview, restricted, disabled and configuration-dependent access. Discovery never
authorises execution. Actual record reads, proposals and confirmed execution keep
their existing tenant, revision, permission and late checks.

Tenant business knowledge remains separate. Editing a Markdown file does not
update a tenant's indexed knowledge. The historical `agent-knowledge` material is
not silently loaded or re-seeded. The extractor supports Markdown uploads, but
uploading historical material does not make its claims current.

Help topics feed both visible help and JSON-LD. Public templates resolve commercial
values from the catalogue; comparison-provider claims remain editorial evidence
and must be reviewed separately. Security, contractual and residency claims require
reviewed policy/provider evidence, not an inference from an endpoint existing.

## Product knowledge for the BLAM8 business

Email drafting, redrafting, Concierge replies and business Knowledge searches for
one configured tenant read the running release's public guides, facts and plan
catalogue. Public chat keeps its own support actions. Private notes stay in the
original business and mailbox scope. The binding gives no access to accounts,
tools or other businesses. Updates take effect with the release. Existing drafts
are unchanged. Review will mark a changed product source unavailable until a
new draft is prepared.

1. Verify the BLAM8 business and connected mailbox in the target database.
   On a fresh database, wait for the new tenant. Never reuse an archive UUID.
2. Set server-only `PRODUCT_KNOWLEDGE_TENANT_ID` to that business UUID on
   every web and worker process. Empty, malformed and reserved IDs disable it.
   Names, email addresses and aliases cannot enable it.
3. Leave `PRODUCT_KNOWLEDGE_RETIRED_IDS` empty on a clean database. For an
   existing tenant, first review old copies and list their exact chunk IDs,
   comma separated. These are ignored during retrieval and correction search.
   Nothing is deleted. Titles alone cannot identify private notes.
4. With the intended release settings, run
   `python scripts/knowledge/seed_tenant_kb.py TENANT_UUID`. This offline check
   compares configuration and reports the profile, article and exclusion counts.
   It cannot verify database ownership or mailbox routing. Use the launch
   profile only with its matching schema. Check a pricing and a private policy
   question in an unsent draft after activation. Compare current public help.
5. To disconnect, clear the binding and restart all processes. This restores
   ordinary tenant search, including any old copies still in that database.

## Versions and refreshes

Signed-in typed Help can additionally investigate with complete document lookup,
selected code evidence and request-bound account diagnostics. Account permissions
are checked before private context is loaded, and investigation turns cannot
save setup state. See [Help investigation](operations/help-investigation.md) for
the exact coverage, limits and evidence contract. Public help retains its existing
product-only access; code evidence never establishes deployment readiness by itself.

Bundles hash complete articles and the definition catalogue. A refresh plan names
added, changed and retired stable IDs, the expected old version and the desired
complete manifest. Renaming a title retains its ID. An incomplete, tampered, old
or foreign-tenant receipt cannot verify a complete version.

`python scripts/knowledge/seed_platform_kb.py` now prepares a JSON plan only. An optional
`--current-manifest PATH` reconciles a supplied managed-platform manifest. It never
embeds, deletes data, publishes or activates anything. The compatibility seeding
function also only prepares. Unmanaged legacy indexes require separate inspection;
do not sweep or overwrite tenant knowledge to refresh product content.

No live publication mechanism is enabled by this work. Runtime product help uses
the release's local bundle, so stale vector rows do not override current help.
The catalogue describes the Knowledge admission review already present in this
repository (`knowledge_review.py` and onboarding routes), conservatively marked
restricted because discovery does not verify its database rollout. Source-backed
corrections are now adapted to that admission pipeline, behind the disabled
`KNOWLEDGE_SOURCE_REVIEW_ENABLED` flag. The existing admission migration stays
in place; a separate source-snapshot migration and explicit release verification
are required. See [Source-backed Knowledge corrections](operations/knowledge-source-review.md)
for installation, retention and rollback. The catalogue does not claim enablement.
Website capture now inventories location-labelled non-main source wording too,
reports page/character limits and requests separate exact passages per note
clause. The owner still resolves literal coverage and exclusions. Attribution
does not prove semantic completeness, and older pending drafts are unchanged.

## Updating a feature

1. Change its existing implementation, schema or gate, with behaviour tests.
2. Update its evidence-map association and shared article/guide. Preserve IDs.
3. Review affected help, public claims, JSON-LD and current technical references.
4. Record release qualifications. Retain dated design/audit records as history.
5. Run the offline coverage checks and affected tests. Record a reason for any
   mapped surface that needs no change; do not use a blanket documentation waiver.
6. Commit the evidence, content and tests with the feature. Publication and feature
   enablement are separate release operations.

Offline checks prove deterministic context, coverage and boundary contracts.
They do not certify natural-language model answer quality or live availability.

## Change gate and remaining documentation debt

With source review enabled, Knowledge onboarding can guide the owner through
actual pending notes, supporting website wording, overlaps and unanswered
details. Chat prepares local review-form choices; it does not admit Knowledge.
The separate Save action still runs the existing admission checks. See
[the guided-review contract](architecture/knowledge-concierge-guidance.md) for
permissions, stale-form handling and the distinction between unsaved choices
and saved facts. This describes the code path, not a deployment or live-model
quality claim.

Run `python scripts/ci/audit_product_coverage.py` to check the current evidence map,
guide coverage and source-bound review receipts. Run
`python scripts/ci/check_product_change.py --base COMMIT` to additionally reject
changed runtime sources with no capability association. CI runs this gate before
the existing full offline suite. The commands make no model or database calls.

`docs/product-change-reviews.json` records the author's disposition for each
affected Agent, document and public surface, including source evidence and a
signature of the reviewed sources. It is not human approval. A changed signature,
missing surface, unexplained waiver or new unaccounted runtime source fails.
Review the actual change and update its specific dispositions; do not blindly
regenerate signatures. Semantic accuracy still requires the normal code review.

The document inventory reports maintained references, explicit history/design,
and review-required debt. Unreviewed older documents are not silently certified
as current. The existing agnostic debt ledger and real-caller snapshot gate remain
active; source moves and intended prompt changes require their own exact review.


## One-pass Knowledge review (24 October 2026)

The normal review form explicitly saves reviewed notes and answers while deferring
untouched, unrepresented source fragments as unknown. Original evidence stays in
the audit; this is not semantic-coverage certification. Explicit invalid source
choices, shared qualifications, unreviewed notes and overlaps retain their guards.
See [the journey contract](modules/knowledge-review-journey.md). Save errors stay
beside the review without losing edits. Form-driven current-note refreshes update
the guide, without fabricating chat messages. Typed requests after a local edit
refresh context first; stale approval shortcuts are not replayed.
