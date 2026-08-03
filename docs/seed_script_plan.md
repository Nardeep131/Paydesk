# Seed Script Plan

This document outlines the architecture for the database seeding process, ensuring data is populated safely, idempotently, and accurately reflects the production schema.

## File Structure
```text
scripts/
├── seed_redis.py
├── seed_mongodb.py
├── seed_postgres.py
├── seed_all.py
└── validate_seed.py
```

## 1. `seed_redis.py`
- **Source Data**: Simulated from `data/redis/` (currently empty).
- **Behavior**:
  - Sets `merchant:{merchant_id}` with basic profile data.
  - Sets `admin:{admin_id}` with support-agent roles.
  - Sets `scope:{caller_id}` lists to authorize merchant access.
- **Idempotency**: Uses standard Redis `SET` which overwrites existing keys cleanly.

## 2. `seed_mongodb.py`
- **Source Data**: Simulated from `data/mongodb/` (currently empty).
- **Behavior**:
  - Seeds `transactions`, `tickets`, and `disputes` collections.
  - Applies strict indexes: `txn_id` (Unique), `ticket_id` (Unique), `merchant_id` (Ascending).
- **Idempotency**: Uses `update_one({"txn_id": txn_id}, {"$set": data}, upsert=True)`. This guarantees no duplicates are created on repeated runs.

## 3. `seed_postgres.py`
- **Source Data**: Simulated from `data/postgres/` (currently empty).
- **Behavior**:
  - Creates `settlements` and `ledger_entries` tables.
  - Enforces `entry_type IN ('debit', 'credit')`.
- **Idempotency**: 
  - `settlements`: Uses `ON CONFLICT (settlement_id) DO NOTHING`.
  - `ledger_entries`: Uses `WHERE NOT EXISTS` checks on `txn_id` and `entry_type` to prevent double-booking ledger entries on rerun.

## 4. `seed_all.py` (Orchestrator)
- Will test connections to all three databases.
- If all are alive, it executes the three seed scripts sequentially.
- Finally, it calls `validate_seed.py` to assert data integrity.

## 5. `validate_seed.py`
- Connects to all three databases.
- Asserts that Redis keys > 0.
- Asserts that Mongo collections have documents.
- Asserts PostgreSQL ledger is balanced: `SUM(debits) == SUM(credits)`.
