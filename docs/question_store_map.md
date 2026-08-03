# Question to Database Store Mapping

This document maps the important questions the PayDesk assistant must answer to the necessary databases, tools, and authorization requirements.

| # | User Question | Required ID | Redis | Mongo | Postgres | Join? | Tool/Resource Name | Caller Auth | Max Results |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Who is this merchant? | `merchant_id` | Yes | No | No | No | Tool: `get_merchant_profile` | Scoped | 1 |
| 2 | Who is this support agent or admin? | `admin_id` | Yes | No | No | No | Tool: `get_admin_profile` | Scoped | 1 |
| 3 | Is this caller session valid? | `session_id` | Yes | No | No | No | Tool: `validate_session` | None | 1 |
| 4 | What merchants may this caller access? | `caller_id` | Yes | No | No | No | Tool: `get_caller_scope` | Valid Session | N/A |
| 5 | Show a transaction by transaction ID. | `txn_id`, `merchant_id` | Yes | Yes | No | Yes | Tool: `get_transaction_by_id` | Scoped | 1 |
| 6 | Show the latest status of a transaction. | `txn_id`, `merchant_id` | Yes | Yes | No | Yes | Tool: `get_transaction_by_id` | Scoped | 1 |
| 7 | Show transactions for a merchant. | `merchant_id` | Yes | Yes | No | Yes | Tool: `list_transactions_by_merchant` | Scoped | 20 |
| 8 | Show pending transactions for a merchant. | `merchant_id`, status='pending' | Yes | Yes | No | Yes | Tool: `list_transactions_by_status` | Scoped | 20 |
| 9 | Show successful transactions for a merchant. | `merchant_id`, status='success' | Yes | Yes | No | Yes | Tool: `list_transactions_by_status` | Scoped | 20 |
| 10 | Show failed transactions for a merchant. | `merchant_id`, status='failed' | Yes | Yes | No | Yes | Tool: `list_transactions_by_status` | Scoped | 20 |
| 11 | Show a support ticket by ticket ID. | `ticket_id`, `merchant_id` | Yes | Yes | No | Yes | Tool: `get_ticket_by_id` | Scoped | 1 |
| 12 | Show all tickets for a merchant. | `merchant_id` | Yes | Yes | No | Yes | Tool: `list_tickets_by_merchant` | Scoped | 20 |
| 13 | Show open tickets for a merchant. | `merchant_id` | Yes | Yes | No | Yes | Tool: `list_open_tickets` | Scoped | 20 |
| 14 | Show a dispute by dispute ID. | `dispute_id`, `merchant_id` | Yes | Yes | No | Yes | Tool: `get_dispute_by_id` | Scoped | 1 |
| 15 | Show disputes for a merchant. | `merchant_id` | Yes | Yes | No | Yes | Tool: `list_disputes_by_merchant` | Scoped | 20 |
| 16 | Show ledger entries for a transaction. | `txn_id`, `merchant_id` | Yes | No | Yes | Yes | Tool: `get_ledger_entries_by_transaction` | Scoped | 20 |
| 17 | Show settlement information for a settlement ID. | `settlement_id`, `merchant_id`| Yes | No | Yes | Yes | Tool: `get_settlement_by_id` | Scoped | 1 |
| 18 | How much is a merchant owed? | `merchant_id` | Yes | No | Yes | Yes | Tool: `calculate_merchant_payable_balance` | Scoped | 1 |
| 19 | How much has already been settled? | `merchant_id` | Yes | No | Yes | Yes | Tool: `list_settlements_by_merchant` (Sum) | Scoped | 20 |
| 20 | How much remains payable? | `merchant_id` | Yes | No | Yes | Yes | Tool: `calculate_merchant_payable_balance` | Scoped | 1 |
| 21 | Is a transaction settled? | `txn_id`, `merchant_id` | Yes | No | Yes | Yes | Tool: `check_transaction_settlement_status` | Scoped | 1 |
| 22 | Is the PostgreSQL ledger balanced? | None | No | No | Yes | No | Tool: `verify_double_entry_balance` | Admin | 1 |
| 23 | Does the MongoDB transaction match the PostgreSQL ledger? | `txn_id`, `merchant_id` | Yes | Yes | Yes | Yes | Tool: `reconcile_transaction` | Scoped | 1 |
| 24 | Give a complete merchant overview. | `merchant_id` | Yes | Yes | Yes | Yes | Tool: `get_merchant_complete_overview` | Scoped | 20 |
| 25 | Give a complete transaction status. | `txn_id`, `merchant_id` | Yes | Yes | Yes | Yes | Tool: `get_transaction_complete_status` | Scoped | 1 |
| 26 | Give a ticket with merchant and transaction context. | `ticket_id`, `merchant_id` | Yes | Yes | No | Yes | Tool: `get_ticket_with_merchant_context` | Scoped | 20 |
| 27 | Explain the available MCP tools. | None | No | No | No | No | Resource: `paydesk://tools/catalog` | None | N/A |
| 28 | Explain the database schemas. | None | No | No | No | No | Resources: `paydesk://schema/*` | None | N/A |
| 29 | Explain the security policy. | None | No | No | No | No | Resource: `paydesk://security/policy` | None | N/A |
| 30 | Explain the caller-access rules. | None | No | No | No | No | Resource: `paydesk://security/policy` | None | N/A |

## Expected Response Fields (Base Response)
All tools will return a `BaseResponse` containing:
- `success` (bool)
- `message` (str)
- `caller_id` (str)
- `merchant_id` (str)
- `requested_action` (str)
- `data` (dict/list)
- `source_summary` (dict)
- `warnings` (list)
- `audit_id` (str)

## Important Error Cases
- **Unauthorized:** Caller attempts to access a `merchant_id` outside their allowed scope. Returns generic "Access Denied" (does not reveal if the record actually exists).
- **Not Found:** Valid scope, but the requested identifier (txn_id, ticket_id) does not exist in the DB.
- **Service Unavailable:** Redis, Mongo, or Postgres connection fails. Fails safely and informs the LLM exactly which DB dropped.
