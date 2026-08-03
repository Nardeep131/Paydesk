# PayDesk MCP Server

A production-grade **Model Context Protocol (MCP) server** that gives an AI host safe, controlled access to merchant payment data across three specialized databases — Redis, MongoDB, and PostgreSQL — without ever letting the AI issue raw queries.

---

## Why Three Databases?

| Database | Role |
|---|---|
| **Redis** | Identity (merchants, admins), sessions, caller scope, fast cache, conversation memory |
| **MongoDB** | Operational documents — transactions, support tickets, disputes |
| **PostgreSQL** | Financial truth — double-entry ledger, settlements, balances |

The AI model calls **typed, validated MCP tools**. The Python server validates inputs, checks authorization, queries the correct database with parameterized SQL or predefined filters, combines results, applies field-level PII redaction, and returns structured output. **The AI never issues raw SQL, raw MongoDB filters, or raw Redis commands.**

---

## Tier 4 Bonus Features

1. **PostgreSQL Ledger Integrity Validation**:
   - Uses `Decimal` precision for all financial calculations.
   - Tools: `verify_settlement_integrity`, `verify_transaction_ledger_integrity`, `list_unbalanced_settlements`.
   - Parameterized SQL (`%s`), read-only execution, currency mismatch detection, and duplicate entry detection.
2. **Redis Caching Layer**:
   - Versioned cache keys (`cache:v1:merchant_summary:{merchant_id}`).
   - Configurable TTLs (Merchant summary 60s, Settlement integrity 120s).
   - Atomic stampede locks (`lock:v1:...` with 10s TTL).
   - Explicit invalidation helpers (`invalidate_merchant_cache`, `invalidate_settlement_cache`).
   - Failure and unauthorized responses are **never** cached.
3. **Session-Isolated Conversation Memory**:
   - Keys: `memory:v1:{session_id}` with 1800s TTL.
   - Stores safe context (`last_merchant_id`, `last_txn_id`, `last_settlement_id`, `last_tool_name`).
   - Pattern-validated identifiers. Isolation prevents cross-session leaks.
   - Tools: `get_my_conversation_context`, `clear_my_conversation_context`.
4. **Field-Level PII Redaction**:
   - Centralized boundary layer (`mcp_server/security/redaction.py`).
   - Automatically masks `customer_ref` (`CUST-****1296`), `email` (`u**r@example.com`), `phone` (`******3210`), and redacts secrets (`[REDACTED]`).
   - Recursive and non-mutating.

---

## Prerequisites

| Requirement | Notes |
|---|---|
| Python 3.11+ | Tested on Python 3.13 |
| Node.js 18+ | Required for MCP Inspector (`npx`) |
| Redis | Local install **or** Docker |
| MongoDB | Local install **or** Docker |
| PostgreSQL 15+ | Local install **or** Docker |

---

## Environment Setup

### 1. Create and activate virtual environment

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
pip install pytest
```

### 3. Configure Environment (`.env`)

```powershell
Copy-Item .env.example .env
```

Environment variables:

```env
MONGODB_URI=mongodb://localhost:27017
MONGODB_DATABASE=paydesk

REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0

POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DATABASE=paydesk
POSTGRES_USER=paydesk_user
POSTGRES_PASSWORD=paydesk_password

# Tier 4 Configuration
CACHE_ENABLED=true
CACHE_MERCHANT_SUMMARY_TTL=60
CACHE_SETTLEMENT_INTEGRITY_TTL=120
CONVERSATION_MEMORY_TTL=1800
PII_REDACTION_ENABLED=true
```

---

## Running Automated Tests

Run the complete test suite (48 tests covering caching, memory, redaction, scoping, injection defenses, and ledger integrity):

```powershell
venv\Scripts\python -m pytest tests/ -v
```

---

## Database Seeding (One Command)

Start your database services (Docker or local), then run:

```powershell
python scripts/seed_all.py
```

---

## Running the Server & MCP Inspector

### Option A: FastMCP Inspector (Built-in Web Inspector)
```powershell
venv\Scripts\fastmcp inspector mcp_server/server.py
```
*(If venv is activated: `fastmcp inspector mcp_server/server.py`)*

### Option B: Run FastMCP Server directly
```powershell
venv\Scripts\fastmcp run mcp_server/server.py
```

### Option C: Official MCP Inspector (npx)
```powershell
npx @modelcontextprotocol/inspector venv\Scripts\python.exe mcp_server/server.py
```

In MCP Inspector:
1. Click **Connect**
2. Select **Tools** — observe tools:
   - `get_transaction_status`
   - `get_merchant_profile`
   - `get_merchant_ledger_balance`
   - `get_merchant_summary`
   - `verify_settlement_integrity`
   - `verify_transaction_ledger_integrity`
   - `list_unbalanced_settlements`
   - `get_my_conversation_context`
   - `clear_my_conversation_context`
3. Select **Resources** — `paydesk://schema/overview`, `paydesk://policy/support`
4. Select **Prompts** — `summarize_merchant_disputes`

---

## Documentation

Full architectural, security, and key taxonomy details are in [docs/tier4_bonus.md](docs/tier4_bonus.md).
