"""
mcp_server/services/ledger_integrity.py

Decimal-based ledger integrity checks against the PostgreSQL `ledger_entries` table.

Schema (confirmed from actual data):
    entry_id       VARCHAR(50) PRIMARY KEY
    txn_id         VARCHAR(50)
    merchant_id    VARCHAR(50)
    settlement_id  VARCHAR(50)
    account        VARCHAR(50)   -- customer_clearing | fee_income | merchant_payable
    direction      VARCHAR(10)   -- DEBIT | CREDIT  (uppercase)
    amount         DECIMAL(12,2) -- always positive
    currency       VARCHAR(3)    -- INR in current dataset
    posted_at      TIMESTAMP

All queries are parameterized. No user input is concatenated into SQL.
All amounts are handled as Decimal, never float.
All checks are read-only — no ledger data is mutated.
"""

from decimal import Decimal, InvalidOperation
from typing import Optional
from mcp_server.database.postgres_client import PostgresClient

pg = PostgresClient()


def _to_decimal(value) -> Decimal:
    """Safely converts a value to Decimal. Returns 0 on failure."""
    try:
        return Decimal(str(value)) if value is not None else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


def check_settlement_integrity(settlement_id: str) -> dict:
    """
    Checks whether a specific settlement is balanced (DEBIT == CREDIT).
    Also detects: duplicate entry_ids, currency mismatches, missing debit or credit side.

    Returns a dict safe to embed into MCP tool responses.
    """
    query = """
        SELECT
            entry_id,
            direction,
            amount,
            currency,
            txn_id,
            merchant_id
        FROM ledger_entries
        WHERE settlement_id = %s
    """
    rows = pg.execute_query(query, (settlement_id,))

    if not rows:
        return {
            "settlement_id": settlement_id,
            "found": False,
            "balanced": False,
            "warnings": ["No ledger entries found for this settlement_id."],
            "sources_accessed": ["postgresql"],
        }

    total_debit = Decimal("0")
    total_credit = Decimal("0")
    debit_count = 0
    credit_count = 0
    entry_ids = []
    currencies = set()
    warnings = []

    for row in rows:
        amt = _to_decimal(row["amount"])
        if amt < 0:
            warnings.append(f"Negative amount detected on entry {row['entry_id']}.")
        direction = (row["direction"] or "").upper()
        if direction == "DEBIT":
            total_debit += amt
            debit_count += 1
        elif direction == "CREDIT":
            total_credit += amt
            credit_count += 1
        else:
            warnings.append(f"Unknown direction '{row['direction']}' on entry {row['entry_id']}.")
        currencies.add(row["currency"])
        entry_ids.append(row["entry_id"])

    # Duplicate entry_id detection
    duplicate_entries = [eid for eid in entry_ids if entry_ids.count(eid) > 1]
    if duplicate_entries:
        warnings.append(f"Duplicate entry_ids detected: {list(set(duplicate_entries))}")

    # Currency mismatch
    if len(currencies) > 1:
        warnings.append(f"Multiple currencies in settlement: {currencies}")

    # Missing sides
    if debit_count == 0:
        warnings.append("Settlement has no DEBIT entries.")
    if credit_count == 0:
        warnings.append("Settlement has no CREDIT entries.")

    difference = total_debit - total_credit
    balanced = difference == Decimal("0")

    if not balanced:
        warnings.append(
            f"Ledger is unbalanced: DEBIT={total_debit}, CREDIT={total_credit}, difference={difference}."
        )

    return {
        "settlement_id": settlement_id,
        "found": True,
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "difference": str(difference),
        "balanced": balanced,
        "currency": list(currencies)[0] if len(currencies) == 1 else list(currencies),
        "ledger_entry_count": len(rows),
        "debit_entry_count": debit_count,
        "credit_entry_count": credit_count,
        "duplicate_entries": list(set(duplicate_entries)),
        "warnings": warnings,
        "sources_accessed": ["postgresql"],
    }


def check_txn_ledger_integrity(txn_id: str, mongo_amount: Optional[Decimal] = None) -> dict:
    """
    Retrieves all ledger entries for a txn_id and verifies:
    - DEBIT == CREDIT for that txn
    - Sum matches mongo_amount if provided
    - No duplicates
    - No negative amounts
    """
    query = """
        SELECT
            entry_id,
            direction,
            amount,
            currency,
            settlement_id,
            merchant_id
        FROM ledger_entries
        WHERE txn_id = %s
    """
    rows = pg.execute_query(query, (txn_id,))

    if not rows:
        return {
            "txn_id": txn_id,
            "found": False,
            "balanced": False,
            "warnings": ["No ledger entries found for this txn_id."],
            "sources_accessed": ["postgresql"],
        }

    total_debit = Decimal("0")
    total_credit = Decimal("0")
    debit_count = 0
    credit_count = 0
    entry_ids = []
    currencies = set()
    warnings = []

    for row in rows:
        amt = _to_decimal(row["amount"])
        if amt < 0:
            warnings.append(f"Negative amount on entry {row['entry_id']}.")
        direction = (row["direction"] or "").upper()
        if direction == "DEBIT":
            total_debit += amt
            debit_count += 1
        elif direction == "CREDIT":
            total_credit += amt
            credit_count += 1
        currencies.add(row["currency"])
        entry_ids.append(row["entry_id"])

    duplicate_entries = [eid for eid in entry_ids if entry_ids.count(eid) > 1]
    if duplicate_entries:
        warnings.append(f"Duplicate entry_ids: {list(set(duplicate_entries))}")
    if len(currencies) > 1:
        warnings.append(f"Multiple currencies in txn ledger: {currencies}")

    difference = total_debit - total_credit
    balanced = difference == Decimal("0")

    amount_matches = None
    if mongo_amount is not None:
        # Compare DEBIT side (the debit side represents the gross payment amount)
        amount_matches = (total_debit == mongo_amount)
        if not amount_matches:
            warnings.append(
                f"Ledger DEBIT total ({total_debit}) does not match MongoDB transaction amount ({mongo_amount})."
            )

    return {
        "txn_id": txn_id,
        "found": True,
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "difference": str(difference),
        "balanced": balanced,
        "amount_matches_mongo": amount_matches,
        "ledger_entry_count": len(rows),
        "debit_entry_count": debit_count,
        "credit_entry_count": credit_count,
        "duplicate_entries": list(set(duplicate_entries)),
        "warnings": warnings,
        "sources_accessed": ["postgresql"],
    }


def check_merchant_balance(merchant_id: str) -> dict:
    """
    Returns the overall Decimal-based DEBIT/CREDIT totals for a merchant.
    """
    query = """
        SELECT
            direction,
            SUM(amount) as total,
            COUNT(*) as entry_count
        FROM ledger_entries
        WHERE merchant_id = %s
        GROUP BY direction
    """
    rows = pg.execute_query(query, (merchant_id,))

    total_debit = Decimal("0")
    total_credit = Decimal("0")
    debit_count = 0
    credit_count = 0

    for row in rows:
        direction = (row["direction"] or "").upper()
        total = _to_decimal(row["total"])
        count = int(row["entry_count"])
        if direction == "DEBIT":
            total_debit = total
            debit_count = count
        elif direction == "CREDIT":
            total_credit = total
            credit_count = count

    difference = total_debit - total_credit
    balanced = difference == Decimal("0")
    warnings = []
    if not balanced:
        warnings.append(f"Merchant ledger unbalanced: difference={difference}")

    return {
        "merchant_id": merchant_id,
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "difference": str(difference),
        "balanced": balanced,
        "debit_entry_count": debit_count,
        "credit_entry_count": credit_count,
        "warnings": warnings,
        "sources_accessed": ["postgresql"],
    }


def list_unbalanced_settlements(merchant_id: Optional[str] = None, limit: int = 20) -> list:
    """
    Returns settlements (up to `limit`) where DEBIT != CREDIT.
    Optionally filtered by merchant_id.
    All parameterized — no string concatenation.
    """
    if merchant_id:
        query = """
            SELECT
                settlement_id,
                SUM(CASE WHEN direction = 'DEBIT' THEN amount ELSE 0 END) as total_debit,
                SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END) as total_credit,
                COUNT(*) as entry_count
            FROM ledger_entries
            WHERE merchant_id = %s
            GROUP BY settlement_id
            HAVING SUM(CASE WHEN direction = 'DEBIT' THEN amount ELSE 0 END)
                != SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END)
            LIMIT %s
        """
        rows = pg.execute_query(query, (merchant_id, limit))
    else:
        query = """
            SELECT
                settlement_id,
                SUM(CASE WHEN direction = 'DEBIT' THEN amount ELSE 0 END) as total_debit,
                SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END) as total_credit,
                COUNT(*) as entry_count
            FROM ledger_entries
            GROUP BY settlement_id
            HAVING SUM(CASE WHEN direction = 'DEBIT' THEN amount ELSE 0 END)
                != SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END)
            LIMIT %s
        """
        rows = pg.execute_query(query, (limit,))

    results = []
    for row in rows:
        debit = _to_decimal(row["total_debit"])
        credit = _to_decimal(row["total_credit"])
        results.append({
            "settlement_id": row["settlement_id"],
            "total_debit": str(debit),
            "total_credit": str(credit),
            "difference": str(debit - credit),
            "entry_count": int(row["entry_count"]),
        })
    return results


def detect_duplicate_entry_ids() -> list:
    """
    Returns any entry_ids that appear more than once in ledger_entries.
    """
    query = """
        SELECT entry_id, COUNT(*) as occurrences
        FROM ledger_entries
        GROUP BY entry_id
        HAVING COUNT(*) > 1
    """
    rows = pg.execute_query(query, ())
    return [{"entry_id": r["entry_id"], "occurrences": int(r["occurrences"])} for r in rows]


def detect_negative_amounts() -> list:
    """
    Returns any ledger entries with negative amounts (invalid for this schema).
    """
    query = """
        SELECT entry_id, merchant_id, direction, amount
        FROM ledger_entries
        WHERE amount < 0
        LIMIT 20
    """
    rows = pg.execute_query(query, ())
    return [
        {
            "entry_id": r["entry_id"],
            "merchant_id": r["merchant_id"],
            "direction": r["direction"],
            "amount": str(_to_decimal(r["amount"])),
        }
        for r in rows
    ]
