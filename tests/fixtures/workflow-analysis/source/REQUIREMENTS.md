# Shop Service Requirements

Provenance: written by the shop domain owner (fixture author, role "domain owner"), version 1, 2026-12-16. These are the only authoritative statements of intended behavior. Anything not stated here is unknown.

## R1 Checkout

- R1.1 Only an authenticated customer may check out their own cart. Any other caller is denied and nothing is charged.
- R1.2 A checkout request carries an idempotency key. Repeating a request with the same key must not charge the customer twice; it returns the original result.

## R2 Refund

- R2.1 Only a support agent may issue a refund for a paid order.
- R2.2 A refund credits the customer ledger exactly once per order, however many times the refund request is submitted or retried.
- R2.3 A refund for an order that was never paid is denied.

## R3 Warehouse sync

- R3.1 After a paid order, the shop tells the external warehouse service to reserve stock.
- R3.2 The warehouse service is operated by a third party. Its behavior after a timeout is not specified here. The shop owner has stated no rule for whether a timed-out reservation took effect.
