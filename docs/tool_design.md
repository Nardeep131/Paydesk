# Tool & Resource Design

This document outlines the design for all required MCP tools and resources, ensuring they are caller-scoped, limit-enforced, and strictly typed.

## General Security Constraints for All Tools
- **Max Tool Results:** `20`
- **Authentication:** All sensitive tools require `caller_id` and `session_id`. Redis is checked first to verify `caller_id` against `merchant_id`.
- **Exclusion:** Tools will NEVER return database connection strings, passwords, internal raw identifiers like MongoDB `_id`, or system secrets.

---

## 1. Redis Identity Tools

### `get_caller_identity`
- **Purpose**: Retrieve the user profile associated with a caller ID.
- **Input**: `caller_id` (str), `session_id` (str)
- **Output**: JSON representation of `merchant` or `admin` profile.
- **DBs Accessed**: Redis

### `get_caller_scope`
- **Purpose**: Retrieve the list of merchant IDs the caller is permitted to access.
- **Input**: `caller_id` (str)
- **Output**: List of allowed merchant strings.
- **DBs Accessed**: Redis

---

## 2. MongoDB Operational Tools

### `get_transaction_by_id`
- **Purpose**: Retrieve a single transaction document safely.
- **Input**: `caller_id` (str), `merchant_id` (str), `txn_id` (str)
- **DBs Accessed**: Redis (Auth), MongoDB (Data)
- **Sorting/Limits**: Latest status via `updated_at` DESC limit 1.

### `list_transactions_by_merchant`
- **Purpose**: Retrieve recent transactions for a merchant.
- **Input**: `caller_id` (str), `merchant_id` (str)
- **DBs Accessed**: Redis (Auth), MongoDB (Data)
- **Sorting/Limits**: `created_at` DESC limit 20.

*(Similar designs apply to `list_tickets_by_merchant`, `get_ticket_by_id`, `list_disputes_by_merchant`)*

---

## 3. PostgreSQL Financial Tools

### `calculate_merchant_payable_balance`
- **Purpose**: Calculates how much is owed to the merchant based on the ledger.
- **Input**: `caller_id` (str), `merchant_id` (str)
- **DBs Accessed**: Redis (Auth), Postgres (Data)
- **Logic**: Executes a parameterized `SUM(credit) - SUM(debit)` where account = `merchant_payable`. Returns absolute balance.

### `verify_double_entry_balance`
- **Purpose**: Validates system-wide accounting truth.
- **Input**: `caller_id` (str, must have Admin scope)
- **DBs Accessed**: Redis (Auth), Postgres (Data)
- **Logic**: Sums all debits and credits across the entire ledger and asserts equality.

---

## 4. Combined Cross-Database Tools

### `get_merchant_complete_overview`
- **Purpose**: Combines identity, recent transactions, and current ledger balance.
- **Input**: `caller_id` (str), `merchant_id` (str)
- **DBs Accessed**: Redis, MongoDB, PostgreSQL
- **Behavior on Partial Failure**: If Mongo fails but Postgres succeeds, it returns the ledger balance with a warning that operational data is temporarily unavailable.

### `reconcile_transaction`
- **Purpose**: Compares Mongo transaction status against Postgres ledger entries.
- **Input**: `caller_id` (str), `merchant_id` (str), `txn_id` (str)
- **Logic**: Pulls Mongo document + Postgres ledger rows for the `txn_id`. Asserts the monetary values match.

---

## 5. Read-Only Resources

- `paydesk://schema/overview`: Returns markdown describing the 3-DB architecture.
- `paydesk://tools/catalog`: Returns descriptions of all available tools.
- `paydesk://security/policy`: Returns the caller-scoping rules so the LLM understands why a request might be rejected.
