# Latest-Status Resolution Strategy

In a distributed, high-volume environment like PayDesk, it is common for identical operational identifiers (e.g., a `txn_id`) to generate multiple records over time as their state changes (e.g., Pending → Processing → Settled).

To prevent returning stale information or confusing the AI with conflicting statuses, the PayDesk MCP server strictly enforces a **Latest-Status Strategy**.

## Strategy by Database

### MongoDB (Transactions, Tickets, Disputes)
MongoDB serves as our append/update-heavy operational datastore.
- **Identifier**: `txn_id`, `ticket_id`, `dispute_id`
- **Resolution Field**: `updated_at` (ISO-8601 Timestamp)
- **Mechanism**:
  1. All MongoDB queries that expect a single logical record will use a `find()` query combined with `.sort("updated_at", -1)`.
  2. The MCP tool will apply `.limit(1)` to fetch only the absolute most recent document.
  3. When listing collections (e.g., `list_transactions_by_merchant`), the database client will aggregate/deduplicate by `txn_id` keeping only the document with the maximum `updated_at`. (Or, if the collection is maintained via strictly `upsert` on `txn_id`, we rely on MongoDB guaranteeing uniqueness).
- **Our Implementation**: We rely on unique indexes (`txn_id` is UNIQUE) and `upsert=True` during ingestion/seeding, guaranteeing only the latest state is stored physically.

### PostgreSQL (Ledger Entries & Settlements)
PostgreSQL handles immutable double-entry accounting.
- **Identifier**: `entry_id` (Ledger), `settlement_id` (Settlements)
- **Resolution Field**: `created_at` / `settled_at`
- **Mechanism**:
  - Ledger entries are *immutable*. A transaction changing status does not overwrite old ledger entries; it creates *new* compensating entries (e.g., a refund creates a debit against merchant payable).
  - Therefore, latest-status in PostgreSQL is derived mathematically via SQL aggregates: `SUM(credit) - SUM(debit)`.
  - For Settlement status, we use unique constraint on `settlement_id` with an `ON CONFLICT DO UPDATE` to ensure the row reflects the latest `settled_at` timestamp.

## Summary
By enforcing unique indexes with upserts in MongoDB, and mathematical aggregation over immutable rows in PostgreSQL, the AI Assistant is structurally prevented from receiving conflicting stale status data.
