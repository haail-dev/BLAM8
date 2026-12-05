# Finding business records

A contact name lookup checks names, email addresses, earlier names and named linked records. A work lookup checks titles and explicit relationships. Neither starting point finds an arbitrary value stored only in a configured field. Opening a known contact can reveal that value. This makes the reverse question harder.

## Evidence requirements

Reproduce discovery from a configured field when the record name differs. Preserve multiple plausible identities, separate a stored link from a text match, exclude archived records and respect field visibility before matching. Repeat across three unrelated configurations. An inbox mention alone cannot prove a relationship, consent or current work status. Policy questions still use Knowledge.

Check both directions of each relationship. Finding a linked contact proves only the stored link. A role, authority or recipient needs its own evidence. A matching work title is a lead for a separate work read. Reuse exact IDs when available. Ask for clarification if more than one identity remains plausible.

Keep historical tables until their readers, writers, data and replacement behaviour have been verified. Discovery alone cannot replace reservations, accounting, scheduling or confidential records.

## Implementation and limits

The Pro CRM tool `search_records` uses case-insensitive literal substrings. It searches contact name, email, phone and reference, company name and domain, all work titles, active named records and configured visible fields. Supply an optional type of contact, company, work or a configured group label. The server supplies business and member scope. The tool follows existing whole-book permissions. People limited to assigned customers retain their existing contact tools.

Results identify the source, stable ID and matching field labels. Work includes status. Work and grouped records may include a linked contact. No inferred role or automatic action follows. The matching labels describe text hits, including partial values. Open the relevant record to check the full value. A single hit alone does not establish identity. Use conversation search for inbox-only mentions and Knowledge for general policy.

Each call reads two definition lists, up to three standard sources and at most twelve configured groups. Only the first 250 field definitions and 100 groups are considered. Each source searches up to twenty visible custom fields with supported keys. Internal underscore-prefixed keys are excluded. At most twenty candidates are returned. Unsupported field keys, unknown types, truncation or missing counts mark the answer incomplete. Narrow the query or type. A failed read returns a lookup error. No match applies only to the searched fields. There is no fuzzy matching, document scan or inference from shared text.

Run the record, scope, business and discovery tests with the offline runner. Verify actual API behaviour separately before rollout. Revert the application change to remove the tool. No migration, reindexing or data rewrite is needed.
