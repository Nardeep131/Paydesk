# PayDesk MCP Server — Tier 4 Bonus Documentation

## Overview

Tier 4 introduces advanced enterprise features to the PayDesk MCP server, focusing on **financial ledger integrity**, **intelligent Redis caching**, **session-isolated conversation memory**, **field-level PII redaction**, and **comprehensive automated security testing**.

---

## 1. Features Implemented

### Feature 1: PostgreSQL Ledger Integrity Verification
- **Decimal Precision**: All debit/credit balance calculations use Python's `Decimal` module to eliminate floating-point rounding inaccuracies.
- **Strict Ledger Checks**:
  - `verify_settlement_integrity`: Confirms whether DEBIT equals CREDIT for a given `settlement_id`. Detects duplicate entry IDs, currency mismatches, and missing debit or credit sides.
  - `verify_transaction_ledger_integrity`: Compares MongoDB transaction amounts with PostgreSQL ledger entries to verify that double-entry records match operational records.
  - `list_unbalanced_settlements`: Lists settlements where total debit does not equal total credit, enforcing `MAX_TOOL_RESULTS=20`.
- **Parameterised SQL**: All queries use `%s` placeholders. String concatenation is strictly prohibited.
- **Read-Only Safety**: Integrity checking tools perform `SELECT` queries only — no ledger rows are modified.

### Feature 2: Redis Caching Layer
- **Versioned Keys**: Cache keys use the format `cache:v1:{category}:{identifier}` (e.g. `cache:v1:merchant_summary:MER-1001` or `cache:v1:merchant_summary:CALLER-1001:MER-1001` when scope-dependent).
- **Configurable TTLs**:
  - `CACHE_MERCHANT_SUMMARY_TTL`: 60s
  - `CACHE_TRANSACTION_STATUS_TTL`: 30s
  - `CACHE_SETTLEMENT_INTEGRITY_TTL`: 120s
  - `CACHE_MERCHANT_PROFILE_TTL`: 300s
- **Stampede Protection**: Short-lived atomic locks (`lock:v1:{category}:{identifier}` with 10s TTL) prevent simultaneous backend database queries when cache expires.
- **Failure Exclusion**: Errors, unauthorized responses, and invalid inputs are **never** cached.
- **Explicit Invalidation**: Helper methods `invalidate_merchant_cache`, `invalidate_transaction_cache`, and `invalidate_settlement_cache` purge cached entries when data changes.

### Feature 3: Conversation Memory
- **Session Isolation**: Memory keys use `memory:v1:{session_id}`. One session cannot access or query another session's context.
- **Safe Field Allowlist**: Stores only `last_merchant_id`, `last_txn_id`, `last_ticket_id`, `last_settlement_id`, `last_tool_name`, and `updated_at`.
- **Pattern Validation**: Identifiers are validated against strict regex patterns before being saved.
- **Automatic Expiration**: Context expires after `CONVERSATION_MEMORY_TTL` (default 1800s), with TTL refreshed on active session use.
- **MCP Tools Exposed**:
  - `get_my_conversation_context`: Retrieves stored context for the caller's session.
  - `clear_my_conversation_context`: Deletes the caller's session memory.

### Feature 4: Field-Level PII Redaction
- **Centralised Boundary Layer**: `mcp_server/security/redaction.py` intercepts response objects before they are returned from tools.
- **Recursive & Non-Mutating**: Applies masking across nested dicts and lists without mutating the original database objects.
- **Masking Rules**:
  - `customer_ref`: `CUST-78451296` → `CUST-****1296`
  - `email`: `user@example.com` → `u**r@example.com`
  - `phone`: `9876543210` → `******3210`
  - `card_number` / `account_number`: Show last 4 digits only
  - `token` / `secret` / `password`: Fully replaced with `[REDACTED]`

---

## 2. Architecture & Data Flow

```
+--------------------------------------------------------------------+
|                         Host AI / Client                           |
+--------------------------------------------------------------------+
                                 |
                                 v
+--------------------------------------------------------------------+
|                   FastMCP Server (server.py)                       |
|                                                                    |
|  1. Validate Input Types & Identifiers                             |
|  2. Verify Scope & Authorization via AuthManager                   |
|  3. Check Redis Cache / Memory                                     |
|  4. Execute Parameterised Queries (Postgres / Mongo / Redis)      |
|  5. Perform Decimal Ledger Integrity Calculations                  |
|  6. Pass Response Copy through PII Redaction Layer                 |
+--------------------------------------------------------------------+
         |                        |                       |
         v                        v                       v
+------------------+    +------------------+    +-------------------+
|      Redis       |    |     MongoDB      |    |    PostgreSQL     |
| Identity / Scope |    | Transactions     |    | Financial Ledger  |
| Cache / Memory   |    | Tickets / Disputes|   | Double-Entry      |
+------------------+    +------------------+    +-------------------+
```

---

## 3. Redis Key Taxonomy

| Key Pattern | Purpose | Default TTL |
|---|---|---|
| `cache:v1:merchant_summary:{merchant_id}` | Cross-store merchant summary cache | 60s |
| `cache:v1:settlement_integrity:{settlement_id}` | Settlement integrity result cache | 120s |
| `lock:v1:{category}:{identifier}` | Stampede lock key | 10s |
| `memory:v1:{session_id}` | Session-isolated conversation context | 1800s |

---

## 4. Test Suite Summary

Run all 48 tests using pytest:

```powershell
venv\Scripts\python -m pytest tests/ -v
```

| Test File | Focus | Test Count |
|---|---|---|
| `tests/test_ledger_integrity.py` | Decimal balance checks, unbalanced settlements, currency mismatches, duplicates, Mongo cross-checks | 8 |
| `tests/test_cache.py` | Cache miss/hit flow, failure non-caching, scoped keys, invalidation, stampede lock | 5 |
| `tests/test_memory.py` | Session context persistence, field filtering, pattern validation, isolation, clearing | 5 |
| `tests/test_redaction.py` | Field-aware masking (`customer_ref`, `email`, `phone`), recursive dict handling, non-mutation | 6 |
| `tests/test_scoping.py` | Own-merchant access, cross-merchant denial, admin wildcard, unknown caller rejection, tool enforcement | 6 |
| `tests/test_injection_defenses.py` | SQL injection, MongoDB operator injection, Redis command injection, prompt injection defenses | 6 |
| `tests/test_tools.py` | Core Tier 1 tools, cross-store joins, partial DB failure, resources, prompt templates | 12 |
| **Total** | | **48 Passed** |

---

## 5. MCP Inspector Demonstration Steps

Launch MCP Inspector:

```powershell
npx @modelcontextprotocol/inspector mcp_server/server.py
```

1. **Verify Settlement Integrity**:
   - Call `verify_settlement_integrity` with `settlement_id: STL-3780`.
   - Observe `balanced: true`, `total_debit`, `total_credit` using Decimal precision.
2. **Demonstrate Cache Hit**:
   - Call `get_merchant_summary` with `merchant_id: MER-1001`. Observe `cache_hit: false`, `data_freshness: "live"`.
   - Call `get_merchant_summary` again immediately with `merchant_id: MER-1001`. Observe `cache_hit: true`, `data_freshness: "cached"`.
3. **Demonstrate Conversation Memory**:
   - Call `get_my_conversation_context` with `session_id: sess-demo-100`.
   - Observe saved fields (`last_merchant_id`, `last_txn_id`, `updated_at`).
4. **Demonstrate PII Redaction**:
   - Call `get_transaction_status` with `txn_id: TXN-20001`.
   - Observe `customer_ref` formatted as `CUST-****9353`.
