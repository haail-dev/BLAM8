# Optional stock control

A business can request stock control from Modules regardless of its industry. An operator uses Admin, the business account, then Modules to enable or pause it. The existing subscriptions table stores the independent stock_control switch. Billing does not reconcile it. No existing business is opted in by this change.

The existing shop routes and five tables continue to hold products, orders, lines, movements and delivery photo reviews. An active stock_control subscription opens inventory, reservations, collection status and expiry tracking. Expired holds are released without customer contact. It grants no promotional or automatic messaging permission. Delivery photo extraction can use the configured model.

An existing storefront subscription retains its plan, preview and messaging behaviour except that promotions require active access. The legacy and optional switches can coexist. The expiry job processes each business once. Pausing the optional switch leaves historical records intact. An active legacy subscription still provides access and may send messages under the business settings.

Before enabling for customers, verify stock settlement on completion, cancellation and expiry against the deployed database. Do not assume a status change adjusts quantities. Roll back this access change by pausing the optional switch and reverting the application change. Existing inventory remains stored.
