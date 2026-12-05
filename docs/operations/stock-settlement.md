# Stock settlement release

The migration and the application changes form one release. Keep stock access off until they are both verified. Applying SQL is a separate release decision.

## Before release

1. Pause stock writes and the ready and expiry workers across all processes. Take a restorable backup. Record active subscriptions and outstanding reservations.
2. Compare the deployed hold function with the rollback definition. Stop on drift. Check that authenticated tenant clients and the service role have their normal table grants and that the tenant policies are in place.
3. Reconcile any existing stock first. For each business and product compare reserved quantity with the outstanding reserve movements for open orders, net of releases. Check completed transactions for missing sales, duplicate enquiry lines, deleted products, manual adjustments and inconsistent balances. Resolve discrepancies with the owner. This migration never rewrites historical balances.
4. Run the disposable PostgreSQL tests and the Storefront application tests. Verify fresh schema parity, forward migration, repeat application, rollback and reapplication before production.

## Release

Apply `db/migrations/20261204_stock_settlement.sql` first. Verify the new function is visible to PostgREST. Deploy the matching application while writes remain paused. Running old and new writers together can double-release stock. Exercise a synthetic reservation, collection, cancellation and stale hold in an isolated staging business before resuming traffic.

A reservation holds units without changing physical stock. Completion releases that order’s hold and records the sale. Cancellation and expiry release only quantities attributed to that order. For an unreserved sale, only available stock can be used. Free-text lines without a product do not adjust inventory. A matching enquiry line keeps its original price when reserved. Mismatched quantities require review. Adding more stock to an already held order remains an additive reservation operation.

The transaction row serialises competing decisions. Products are updated in a consistent order. A losing transition produces no new movement or customer draft. A repeated request for the same final state can acknowledge the existing result. A conflicting state or insufficient stock returns a conflict. Only reserved orders older than the cutoff expire. Ready orders retain the existing collection policy.

The movement ledger includes both availability and physical changes. For a held sale the release offsets the reserve and the sale records the physical reduction. Do not treat every movement as a change in physical stock. The database transaction ends before email processing. An interrupted notification can require manual follow-up. Check the order and message history before retrying.

## Rollback

Pause writers and workers again. Restore the previous application and apply `db/migrations/20261204_stock_settlement_rollback.sql` before restarting any compatible workers. Verify the original hold function and absence of the transition function. Keep stock processing paused until a safe replacement is ready because the previous application has the original accounting defect. Rollback preserves committed transactions and movements. It cannot undo sent messages or reconstruct earlier inventory.
