## decision

Migrate the revenue mart in one wave once Finance settles whether status 9 counts as revenue (OQ-01).

## architecture

Bronze copy of transactions; the revenue procedure becomes a gold job on Databricks Jobs.

## roadmap

Phase 0 — settle OQ-01 (status 9) and OQ-02 (old refunds) with the Head of Finance.
Phase 1 — wave 1: transactions and the daily revenue job.

## drivers

Two objects; one procedure to convert; one disputed rule.

## risks

Status 9 handling is disputed (BR-01, CONFLICT): migrating it faithfully may carry a wrong rule.
