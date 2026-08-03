"""
mcp_server/server.py — PayDesk MCP Server

Tools:
  Tier 1:
    get_transaction_status          — MongoDB
    get_merchant_profile            — Redis
    get_merchant_ledger_balance     — PostgreSQL  (FIXED: DEBIT/CREDIT uppercase)
    get_merchant_summary            — All three + Redis cache

  Tier 4:
    verify_settlement_integrity     — PostgreSQL (Decimal)  + Redis cache
    verify_transaction_ledger_integrity — MongoDB + PostgreSQL (Decimal)
    list_unbalanced_settlements     — PostgreSQL (Decimal)
    get_my_conversation_context     — Redis memory
    clear_my_conversation_context   — Redis memory

Resources:
    paydesk://schema/overview
    paydesk://policy/support

Prompts:
    summarize_merchant_disputes
"""

import sys
import os

# Ensure project root is in sys.path when executed directly
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import json
import uuid
import logging
from fastmcp import FastMCP
from pydantic import BaseModel, Field
from typing import Optional, List
from decimal import Decimal

from mcp_server.config import settings
from mcp_server.database.mongo_client import MongoClientManager
from mcp_server.database.redis_client import RedisClient
from mcp_server.database.postgres_client import PostgresClient
from mcp_server.auth import AuthManager
from mcp_server.services.ledger_integrity import (
    check_settlement_integrity,
    check_txn_ledger_integrity,
    list_unbalanced_settlements as _list_unbalanced,
)
from mcp_server.services.cache_service import cache
from mcp_server.services.memory_service import (
    get_session_memory,
    update_session_memory,
    clear_session_memory,
)
from mcp_server.security.redaction import redact_dict

logger = logging.getLogger(__name__)

mcp = FastMCP("PayDesk")

mongo = MongoClientManager()
redis = RedisClient()
postgres = PostgresClient()
auth = AuthManager()


# ============================================================
# RESOURCES
# ============================================================

@mcp.resource("paydesk://schema/overview")
def get_system_schema() -> str:
    """Overview of the PayDesk database schemas and rules."""
    return """
    # PayDesk Database Schema Overview

    1. Redis Purpose: Stores identity (merchants, admins), sessions, caller scope, and cached data.
    2. MongoDB Purpose: Stores operational documents like transactions, support tickets, and disputes.
    3. PostgreSQL Purpose: Stores financial truth, ledger entries, settlements, and balances.

    ## Main Entities
    - Redis: `merchant:{merchant_id}`, `admin:{user_id}`, `scope:{caller_id}`
    - MongoDB: `transactions` collection, `tickets` collection, `disputes` collection
    - PostgreSQL: `ledger_entries` table  (direction: DEBIT | CREDIT uppercase)

    ## Join Keys
    - `merchant_id`: Links records across all three stores.
    - `txn_id`: Links MongoDB transactions/disputes to PostgreSQL ledger rows.
    - `settlement_id`: Links related financial records.

    ## Important Rule
    - The AI model must NEVER directly query the databases.
    - All data access must go through validated, parameterized MCP tools.
    - PII fields (customer_ref, email, phone) are automatically redacted in responses.
    """


@mcp.resource("paydesk://policy/support")
def get_support_policy() -> str:
    """Support policies, data privacy rules, and definitions for PayDesk."""
    return """
    # PayDesk Support Policy

    - Support Access Rules: Support agents must verify their scope before accessing merchant data.
    - Data Privacy: PII fields (customer_ref, email, phone) are masked before leaving the server.
    - Transaction Status: 'PENDING' | 'SETTLED' | 'FAILED' | 'REFUNDED'
    - Settlement Terminology: Settlements represent the actual money moved to the merchant's bank account.
    - Dispute-handling rules: Disputes must reference a valid `txn_id`.
    - Operational vs Financial Truth: MongoDB is operational; PostgreSQL (ledger) is financial truth.
    - Ledger direction: DEBIT and CREDIT are uppercase. A balanced settlement has DEBIT == CREDIT.
    """


# ============================================================
# TIER 1 TOOLS (preserved and bug-fixed)
# ============================================================

class TransactionStatusResponse(BaseModel):
    success: bool
    txn_id: Optional[str] = None
    merchant_id: Optional[str] = None
    status: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    message: str
    warnings: List[str] = Field(default_factory=list)


@mcp.tool(description=(
    "Gets the latest status of a specific transaction from MongoDB. "
    "Use when the AI needs to check if a transaction is settled, pending, or failed. "
    "Returns safe fields only. customer_ref is automatically redacted."
))
def get_transaction_status(txn_id: str) -> str:
    """
    Validate txn_id. Query MongoDB using predefined filter.
    Returns the latest valid transaction record safely.
    PII fields (customer_ref) are redacted before return.
    """
    if not txn_id or not isinstance(txn_id, str):
        return TransactionStatusResponse(success=False, message="Invalid txn_id format.").model_dump_json()

    try:
        txn = mongo.transactions.find_one(
            {"txn_id": txn_id},
            sort=[("updated_at", -1)],
            projection={"_id": 0}
        )
        if txn:
            # Apply PII redaction before building response
            safe_txn = redact_dict(txn)
            return TransactionStatusResponse(
                success=True,
                txn_id=safe_txn.get("txn_id"),
                merchant_id=safe_txn.get("merchant_id"),
                status=safe_txn.get("status"),
                amount=safe_txn.get("amount"),
                currency=safe_txn.get("currency"),
                created_at=str(safe_txn.get("created_at")),
                updated_at=str(safe_txn.get("updated_at")),
                message="Transaction found successfully."
            ).model_dump_json()
        return TransactionStatusResponse(success=False, message="Transaction not found.", txn_id=txn_id).model_dump_json()
    except Exception as e:
        logger.error(f"get_transaction_status error: {e}")
        return TransactionStatusResponse(success=False, message="Database error.", txn_id=txn_id).model_dump_json()


class MerchantProfileResponse(BaseModel):
    success: bool
    merchant_id: Optional[str] = None
    legal_name: Optional[str] = None
    category: Optional[str] = None
    city: Optional[str] = None
    kyc_status: Optional[str] = None
    active: Optional[bool] = None
    message: str


@mcp.tool(description=(
    "Retrieves a merchant's basic profile from Redis. "
    "Never exposes passwords or secrets."
))
def get_merchant_profile(merchant_id: str) -> str:
    """Validate merchant_id. Read predefined merchant key from Redis. Return safe profile fields."""
    if not merchant_id or not isinstance(merchant_id, str):
        return MerchantProfileResponse(success=False, message="Invalid merchant_id format.").model_dump_json()

    try:
        data_str = redis.client.get(f"merchant:{merchant_id}")
        if data_str:
            data = json.loads(data_str)
            return MerchantProfileResponse(
                success=True,
                merchant_id=data.get("merchant_id"),
                legal_name=data.get("legal_name", data.get("name")),
                category=data.get("category"),
                city=data.get("city"),
                kyc_status=data.get("kyc_status"),
                active=data.get("active", data.get("status") == "active"),
                message="Merchant profile retrieved successfully."
            ).model_dump_json()
        return MerchantProfileResponse(success=False, message="Merchant not found.").model_dump_json()
    except Exception as e:
        return MerchantProfileResponse(success=False, message="Database error.").model_dump_json()


class LedgerBalanceResponse(BaseModel):
    success: bool
    merchant_id: Optional[str] = None
    total_debit: float = 0.0
    total_credit: float = 0.0
    net_balance: float = 0.0
    row_count: int = 0
    message: str
    warnings: List[str] = Field(default_factory=list)


@mcp.tool(description=(
    "Calculates a merchant's ledger balance from PostgreSQL using Decimal precision. "
    "Uses parameterized SQL. Direction values are DEBIT and CREDIT (uppercase)."
))
def get_merchant_ledger_balance(merchant_id: str) -> str:
    """Validate merchant_id. Use parameterized SQL to calculate Decimal totals."""
    if not merchant_id or not isinstance(merchant_id, str):
        return LedgerBalanceResponse(success=False, message="Invalid merchant_id format.").model_dump_json()

    # BUG FIX: direction is uppercase DEBIT/CREDIT in the actual schema
    query = """
        SELECT
            COUNT(*) as row_count,
            SUM(CASE WHEN direction = 'DEBIT' THEN amount ELSE 0 END) as total_debit,
            SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END) as total_credit
        FROM ledger_entries
        WHERE merchant_id = %s
    """
    try:
        results = postgres.execute_query(query, (merchant_id,))
        if results and len(results) > 0:
            totals = results[0]
            count = totals['row_count'] or 0
            if count == 0:
                return LedgerBalanceResponse(success=True, merchant_id=merchant_id, message="No ledger entries found.").model_dump_json()

            debit = Decimal(str(totals['total_debit'] or 0))
            credit = Decimal(str(totals['total_credit'] or 0))
            balance = credit - debit
            warnings = []
            if debit != credit:
                warnings.append("Warning: Ledger is unbalanced for this merchant.")

            return LedgerBalanceResponse(
                success=True,
                merchant_id=merchant_id,
                total_debit=float(debit),
                total_credit=float(credit),
                net_balance=float(balance),
                row_count=count,
                message="Balance calculated successfully.",
                warnings=warnings
            ).model_dump_json()
        return LedgerBalanceResponse(success=False, message="Failed to calculate balance.").model_dump_json()
    except Exception as e:
        return LedgerBalanceResponse(success=False, message="Database error.").model_dump_json()


class MerchantSummaryResponse(BaseModel):
    success: bool
    merchant: Optional[dict] = None
    transaction_summary: Optional[dict] = None
    status_counts: Optional[dict] = None
    latest_transactions: List[dict] = Field(default_factory=list)
    ledger_summary: Optional[dict] = None
    payable_or_balance: Optional[float] = None
    sources_accessed: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    message: str
    # Cache metadata (added by cache service when serving from cache)
    cache_hit: bool = False
    cache_key_version: Optional[str] = None
    data_freshness: str = "live"
    original_sources: Optional[List[str]] = None


@mcp.tool(description=(
    "A cross-store tool that retrieves a complete merchant summary from Redis, MongoDB, and PostgreSQL. "
    "Results are cached in Redis for 60 seconds. "
    "Reports cache_hit, data_freshness, and sources_accessed clearly."
))
def get_merchant_summary(merchant_id: str, caller_id: Optional[str] = None) -> str:
    """
    Retrieve merchant from Redis. Retrieve latest transactions from MongoDB.
    Retrieve balance from Postgres. Join results. Apply Redis caching.
    PII fields are redacted before return.
    """
    if not merchant_id or not isinstance(merchant_id, str):
        return MerchantSummaryResponse(success=False, message="Invalid merchant_id format.").model_dump_json()

    if caller_id:
        is_auth, reason = auth.verify_access(caller_id, merchant_id)
        if not is_auth:
            # Never cache unauthorized responses
            return MerchantSummaryResponse(success=False, message=reason).model_dump_json()

    # --- Cache check (scope-aware) ---
    scope_for_key = caller_id  # include caller in key when auth matters
    cached = cache.get("merchant_summary", merchant_id, scope=scope_for_key)
    if cached is not None:
        return json.dumps(cached)

    # --- Acquire stampede lock ---
    lock_acquired = cache.acquire_lock("merchant_summary", merchant_id)

    sources = []
    warnings = []

    # 1. Redis identity
    try:
        redis_str = redis.client.get(f"merchant:{merchant_id}")
        if redis_str:
            merchant_profile = json.loads(redis_str)
            sources.append("Redis")
        else:
            merchant_profile = None
            warnings.append("Merchant not found in Redis.")
    except Exception:
        merchant_profile = None
        warnings.append("Redis access failed.")

    # 2. MongoDB
    txns = []
    status_counts = {}
    try:
        cursor = mongo.transactions.find(
            {"merchant_id": merchant_id},
            projection={"_id": 0}
        ).sort("updated_at", -1)
        all_txns = mongo.limit_results(cursor)
        for t in all_txns:
            # Redact each transaction before counting/returning
            safe_t = redact_dict(t)
            st = safe_t.get("status")
            status_counts[st] = status_counts.get(st, 0) + 1
        txns = [redact_dict(t) for t in all_txns[:5]]
        sources.append("MongoDB")
    except Exception:
        warnings.append("MongoDB access failed.")

    # 3. PostgreSQL — use Decimal
    ledger = None
    try:
        query = """
            SELECT
                SUM(CASE WHEN direction = 'DEBIT' THEN amount ELSE 0 END) as total_debit,
                SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END) as total_credit
            FROM ledger_entries
            WHERE merchant_id = %s
        """
        results = postgres.execute_query(query, (merchant_id,))
        if results and len(results) > 0:
            totals = results[0]
            debit = Decimal(str(totals['total_debit'] or 0))
            credit = Decimal(str(totals['total_credit'] or 0))
            ledger = {
                "total_debit": float(debit),
                "total_credit": float(credit),
                "net_balance": float(credit - debit)
            }
            sources.append("PostgreSQL")
    except Exception:
        warnings.append("PostgreSQL access failed.")

    result = MerchantSummaryResponse(
        success=True,
        merchant=merchant_profile,
        transaction_summary={"total_recent": sum(status_counts.values())},
        status_counts=status_counts,
        latest_transactions=txns,
        ledger_summary=ledger,
        payable_or_balance=ledger.get("net_balance") if ledger else None,
        sources_accessed=sources,
        warnings=warnings,
        message="Summary compiled successfully.",
        cache_hit=False,
        data_freshness="live",
    ).model_dump()

    # Store in cache (only on success)
    cache.set("merchant_summary", merchant_id, result, scope=scope_for_key)
    if lock_acquired:
        cache.release_lock("merchant_summary", merchant_id)

    return json.dumps(result)


# ============================================================
# TIER 4 — LEDGER INTEGRITY TOOLS
# ============================================================

class SettlementIntegrityResponse(BaseModel):
    success: bool
    settlement_id: Optional[str] = None
    found: bool = False
    total_debit: Optional[str] = None
    total_credit: Optional[str] = None
    difference: Optional[str] = None
    balanced: Optional[bool] = None
    currency: Optional[object] = None
    ledger_entry_count: int = 0
    debit_entry_count: int = 0
    credit_entry_count: int = 0
    duplicate_entries: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    sources_accessed: List[str] = Field(default_factory=list)
    message: str
    cache_hit: bool = False
    data_freshness: str = "live"
    audit_id: Optional[str] = None


@mcp.tool(description=(
    "Verifies the ledger integrity of a specific settlement from PostgreSQL. "
    "Checks DEBIT==CREDIT using Decimal, detects duplicate entries, missing sides, and currency mismatches. "
    "Read-only. Results are cached for 120 seconds."
))
def verify_settlement_integrity(
    settlement_id: str,
    caller_id: Optional[str] = None
) -> str:
    """
    Validates a settlement's ledger balance using Decimal arithmetic.
    No data is modified. All SQL is parameterized.
    """
    if not settlement_id or not isinstance(settlement_id, str):
        return SettlementIntegrityResponse(
            success=False, message="Invalid settlement_id format."
        ).model_dump_json()

    audit_id = str(uuid.uuid4())

    # Cache check
    cached = cache.get("settlement_integrity", settlement_id)
    if cached is not None:
        cached["audit_id"] = audit_id
        return json.dumps(cached)

    lock_acquired = cache.acquire_lock("settlement_integrity", settlement_id)

    try:
        integrity = check_settlement_integrity(settlement_id)
        balanced = integrity.get("balanced", False)
        message = "Settlement ledger is balanced." if balanced else "Settlement ledger is UNBALANCED."

        result = SettlementIntegrityResponse(
            success=True,
            settlement_id=settlement_id,
            found=integrity.get("found", False),
            total_debit=integrity.get("total_debit"),
            total_credit=integrity.get("total_credit"),
            difference=integrity.get("difference"),
            balanced=balanced,
            currency=integrity.get("currency"),
            ledger_entry_count=integrity.get("ledger_entry_count", 0),
            debit_entry_count=integrity.get("debit_entry_count", 0),
            credit_entry_count=integrity.get("credit_entry_count", 0),
            duplicate_entries=integrity.get("duplicate_entries", []),
            warnings=integrity.get("warnings", []),
            sources_accessed=integrity.get("sources_accessed", ["postgresql"]),
            message=message,
            cache_hit=False,
            data_freshness="live",
            audit_id=audit_id,
        ).model_dump()

        cache.set("settlement_integrity", settlement_id, result)
        if lock_acquired:
            cache.release_lock("settlement_integrity", settlement_id)
        return json.dumps(result)

    except Exception as e:
        logger.error(f"verify_settlement_integrity error: {e}")
        if lock_acquired:
            cache.release_lock("settlement_integrity", settlement_id)
        return SettlementIntegrityResponse(
            success=False,
            settlement_id=settlement_id,
            message="Database error during integrity check.",
            audit_id=audit_id,
        ).model_dump_json()


class TxnLedgerIntegrityResponse(BaseModel):
    success: bool
    txn_id: Optional[str] = None
    mongo_amount: Optional[str] = None
    mongo_status: Optional[str] = None
    found_in_mongo: bool = False
    ledger_found: bool = False
    total_debit: Optional[str] = None
    total_credit: Optional[str] = None
    difference: Optional[str] = None
    balanced: Optional[bool] = None
    amount_matches_mongo: Optional[bool] = None
    ledger_entry_count: int = 0
    duplicate_entries: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    sources_accessed: List[str] = Field(default_factory=list)
    message: str
    audit_id: Optional[str] = None


@mcp.tool(description=(
    "Cross-checks a transaction's MongoDB record against its PostgreSQL ledger entries. "
    "Confirms debit==credit and that ledger amounts match the MongoDB transaction amount. "
    "Read-only. Uses Decimal arithmetic."
))
def verify_transaction_ledger_integrity(
    txn_id: str,
    caller_id: Optional[str] = None
) -> str:
    """
    Validates that a transaction's ledger entries are balanced
    and match the MongoDB transaction amount.
    """
    if not txn_id or not isinstance(txn_id, str):
        return TxnLedgerIntegrityResponse(
            success=False, message="Invalid txn_id format."
        ).model_dump_json()

    audit_id = str(uuid.uuid4())
    sources = []
    warnings = []
    mongo_amount = None
    mongo_status = None
    found_in_mongo = False

    # Step 1: Fetch from MongoDB
    try:
        txn = mongo.transactions.find_one({"txn_id": txn_id}, projection={"_id": 0})
        if txn:
            found_in_mongo = True
            mongo_amount = Decimal(str(txn.get("amount", 0)))
            mongo_status = txn.get("status")
            sources.append("mongodb")
            # Auth check if merchant_id available
            if caller_id and txn.get("merchant_id"):
                is_auth, reason = auth.verify_access(caller_id, txn["merchant_id"])
                if not is_auth:
                    return TxnLedgerIntegrityResponse(
                        success=False, message=reason, txn_id=txn_id, audit_id=audit_id
                    ).model_dump_json()
        else:
            warnings.append("Transaction not found in MongoDB.")
    except Exception as e:
        warnings.append(f"MongoDB error: {str(e)[:50]}")

    # Step 2: Check ledger integrity in PostgreSQL
    try:
        integrity = check_txn_ledger_integrity(txn_id, mongo_amount=mongo_amount)
        sources.extend([s for s in integrity.get("sources_accessed", []) if s not in sources])
        warnings.extend(integrity.get("warnings", []))

        balanced = integrity.get("balanced", False)
        message = (
            "Transaction ledger is balanced." if balanced
            else "Transaction ledger is UNBALANCED or has issues."
        )

        return TxnLedgerIntegrityResponse(
            success=True,
            txn_id=txn_id,
            mongo_amount=str(mongo_amount) if mongo_amount is not None else None,
            mongo_status=mongo_status,
            found_in_mongo=found_in_mongo,
            ledger_found=integrity.get("found", False),
            total_debit=integrity.get("total_debit"),
            total_credit=integrity.get("total_credit"),
            difference=integrity.get("difference"),
            balanced=balanced,
            amount_matches_mongo=integrity.get("amount_matches_mongo"),
            ledger_entry_count=integrity.get("ledger_entry_count", 0),
            duplicate_entries=integrity.get("duplicate_entries", []),
            warnings=warnings,
            sources_accessed=sources,
            message=message,
            audit_id=audit_id,
        ).model_dump_json()

    except Exception as e:
        logger.error(f"verify_transaction_ledger_integrity error: {e}")
        return TxnLedgerIntegrityResponse(
            success=False, txn_id=txn_id,
            message="Database error.", audit_id=audit_id
        ).model_dump_json()


class UnbalancedSettlementsResponse(BaseModel):
    success: bool
    merchant_id: Optional[str] = None
    unbalanced_count: int = 0
    settlements: List[dict] = Field(default_factory=list)
    sources_accessed: List[str] = Field(default_factory=list)
    message: str


@mcp.tool(description=(
    "Lists settlements that fail ledger integrity checks (DEBIT != CREDIT). "
    "Enforces MAX_TOOL_RESULTS=20. All SQL is parameterized."
))
def list_unbalanced_settlements(
    caller_id: Optional[str] = None,
    merchant_id: Optional[str] = None,
    limit: int = 20
) -> str:
    """
    Returns up to `limit` settlements where ledger is unbalanced.
    Optionally filtered by merchant_id.
    """
    safe_limit = min(max(1, limit), settings.MAX_TOOL_RESULTS)

    if merchant_id and not isinstance(merchant_id, str):
        return UnbalancedSettlementsResponse(
            success=False, message="Invalid merchant_id format."
        ).model_dump_json()

    try:
        settlements = _list_unbalanced(merchant_id=merchant_id, limit=safe_limit)
        return UnbalancedSettlementsResponse(
            success=True,
            merchant_id=merchant_id,
            unbalanced_count=len(settlements),
            settlements=settlements,
            sources_accessed=["postgresql"],
            message=f"Found {len(settlements)} unbalanced settlement(s)."
        ).model_dump_json()
    except Exception as e:
        logger.error(f"list_unbalanced_settlements error: {e}")
        return UnbalancedSettlementsResponse(
            success=False, message="Database error."
        ).model_dump_json()


# ============================================================
# TIER 4 — CONVERSATION MEMORY TOOLS
# ============================================================

class ConversationContextResponse(BaseModel):
    success: bool
    session_id: Optional[str] = None
    last_merchant_id: Optional[str] = None
    last_txn_id: Optional[str] = None
    last_ticket_id: Optional[str] = None
    last_settlement_id: Optional[str] = None
    last_tool_name: Optional[str] = None
    updated_at: Optional[str] = None
    message: str


@mcp.tool(description=(
    "Retrieves the current session's conversation context from Redis memory. "
    "Helps resolve follow-up references like 'its open tickets'. "
    "Session-isolated: one session cannot read another's memory."
))
def get_my_conversation_context(session_id: str) -> str:
    """Returns safe context fields stored for this session. TTL is refreshed on access."""
    if not session_id or not isinstance(session_id, str):
        return ConversationContextResponse(
            success=False, message="Invalid session_id."
        ).model_dump_json()

    memory = get_session_memory(session_id)
    if not memory:
        return ConversationContextResponse(
            success=True,
            session_id=session_id,
            message="No conversation context found for this session."
        ).model_dump_json()

    return ConversationContextResponse(
        success=True,
        session_id=session_id,
        last_merchant_id=memory.get("last_merchant_id"),
        last_txn_id=memory.get("last_txn_id"),
        last_ticket_id=memory.get("last_ticket_id"),
        last_settlement_id=memory.get("last_settlement_id"),
        last_tool_name=memory.get("last_tool_name"),
        updated_at=memory.get("updated_at"),
        message="Conversation context retrieved."
    ).model_dump_json()


@mcp.tool(description=(
    "Clears the current session's conversation memory. "
    "Only affects the caller's own session."
))
def clear_my_conversation_context(session_id: str) -> str:
    """Clears the session memory for the given session_id."""
    if not session_id or not isinstance(session_id, str):
        return ConversationContextResponse(
            success=False, message="Invalid session_id."
        ).model_dump_json()

    cleared = clear_session_memory(session_id)
    return ConversationContextResponse(
        success=True,
        session_id=session_id,
        message="Conversation context cleared." if cleared else "No context to clear."
    ).model_dump_json()


# ============================================================
# PROMPTS
# ============================================================

@mcp.prompt("summarize_merchant_disputes")
def summarize_merchant_disputes(merchant_id: str) -> str:
    """Instructs the host AI to investigate a merchant's disputes securely."""
    return f"""
    Please investigate the disputes for merchant: {merchant_id}.

    Instructions:
    1. Validate the merchant ID.
    2. Use the 'get_merchant_profile' tool to retrieve the merchant's basic details.
    3. Use the 'get_merchant_summary' tool to check financial context and recent transactions.
    4. Use 'verify_settlement_integrity' on any settlement_ids found in recent transactions.
    5. Only retrieve financial context when authorized (provide caller_id to tools when available).
    6. Summarize dispute counts and statuses.
    7. Mention important unresolved issues.
    8. Never invent missing information.
    9. Clearly distinguish operational data (MongoDB) from financial truth (PostgreSQL ledger).

    If the merchant has unbalanced ledgers, highlight it as a critical unresolved issue.
    PII fields (customer_ref) will be automatically redacted in all responses.
    """


if __name__ == "__main__":
    mcp.run(transport='stdio')
