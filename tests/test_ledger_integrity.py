import pytest
from unittest.mock import patch, MagicMock
from decimal import Decimal
import json

from mcp_server.services.ledger_integrity import (
    check_settlement_integrity,
    check_txn_ledger_integrity,
    check_merchant_balance,
    list_unbalanced_settlements,
    detect_duplicate_entry_ids,
    detect_negative_amounts,
)
from mcp_server.server import (
    verify_settlement_integrity,
    verify_transaction_ledger_integrity,
    list_unbalanced_settlements as tool_list_unbalanced,
)

# ====================
# Ledger Integrity Tests
# ====================

@patch('mcp_server.services.ledger_integrity.pg')
def test_check_settlement_integrity_balanced(mock_pg):
    # Simulated balanced settlement
    mock_pg.execute_query.return_value = [
        {"entry_id": "L1", "direction": "DEBIT", "amount": "100.50", "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
        {"entry_id": "L2", "direction": "CREDIT", "amount": "100.50", "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
    ]

    result = check_settlement_integrity("SET-1001")
    assert result["found"] is True
    assert result["balanced"] is True
    assert result["total_debit"] == "100.50"
    assert result["total_credit"] == "100.50"
    assert result["difference"] == "0.00"
    assert result["currency"] == "INR"
    assert len(result["warnings"]) == 0

@patch('mcp_server.services.ledger_integrity.pg')
def test_check_settlement_integrity_unbalanced(mock_pg):
    # Simulated unbalanced settlement
    mock_pg.execute_query.return_value = [
        {"entry_id": "L1", "direction": "DEBIT", "amount": "100.00", "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
        {"entry_id": "L2", "direction": "CREDIT", "amount": "90.00", "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
    ]

    result = check_settlement_integrity("SET-1002")
    assert result["found"] is True
    assert result["balanced"] is False
    assert result["difference"] == "10.00"
    assert any("unbalanced" in w for w in result["warnings"])

@patch('mcp_server.services.ledger_integrity.pg')
def test_check_settlement_integrity_currency_mismatch(mock_pg):
    # Simulated currency mismatch
    mock_pg.execute_query.return_value = [
        {"entry_id": "L1", "direction": "DEBIT", "amount": 100.00, "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
        {"entry_id": "L2", "direction": "CREDIT", "amount": 100.00, "currency": "USD", "txn_id": "T1", "merchant_id": "M1"},
    ]

    result = check_settlement_integrity("SET-1003")
    assert any("Multiple currencies" in w for w in result["warnings"])

@patch('mcp_server.services.ledger_integrity.pg')
def test_check_settlement_integrity_duplicate_entries(mock_pg):
    # Simulated duplicate entry_id
    mock_pg.execute_query.return_value = [
        {"entry_id": "L1", "direction": "DEBIT", "amount": 100.00, "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
        {"entry_id": "L1", "direction": "CREDIT", "amount": 100.00, "currency": "INR", "txn_id": "T1", "merchant_id": "M1"},
    ]

    result = check_settlement_integrity("SET-1004")
    assert any("Duplicate entry_ids" in w for w in result["warnings"])

@patch('mcp_server.services.ledger_integrity.pg')
def test_check_txn_ledger_integrity_matching_mongo(mock_pg):
    mock_pg.execute_query.return_value = [
        {"entry_id": "L1", "direction": "DEBIT", "amount": 250.00, "currency": "INR", "settlement_id": "S1", "merchant_id": "M1"},
        {"entry_id": "L2", "direction": "CREDIT", "amount": 250.00, "currency": "INR", "settlement_id": "S1", "merchant_id": "M1"},
    ]

    result = check_txn_ledger_integrity("TXN-1001", mongo_amount=Decimal("250.00"))
    assert result["found"] is True
    assert result["balanced"] is True
    assert result["amount_matches_mongo"] is True

@patch('mcp_server.services.ledger_integrity.pg')
def test_check_txn_ledger_integrity_mismatch_mongo(mock_pg):
    mock_pg.execute_query.return_value = [
        {"entry_id": "L1", "direction": "DEBIT", "amount": 200.00, "currency": "INR", "settlement_id": "S1", "merchant_id": "M1"},
        {"entry_id": "L2", "direction": "CREDIT", "amount": 200.00, "currency": "INR", "settlement_id": "S1", "merchant_id": "M1"},
    ]

    result = check_txn_ledger_integrity("TXN-1002", mongo_amount=Decimal("250.00"))
    assert result["amount_matches_mongo"] is False
    assert any("does not match MongoDB" in w for w in result["warnings"])

@patch('mcp_server.server.check_settlement_integrity')
@patch('mcp_server.server.cache')
def test_verify_settlement_integrity_tool(mock_cache, mock_check):
    mock_cache.get.return_value = None
    mock_cache.acquire_lock.return_value = True
    mock_check.return_value = {
        "found": True,
        "total_debit": "500.00",
        "total_credit": "500.00",
        "difference": "0.00",
        "balanced": True,
        "currency": "INR",
        "ledger_entry_count": 2,
        "debit_entry_count": 1,
        "credit_entry_count": 1,
        "duplicate_entries": [],
        "warnings": [],
        "sources_accessed": ["postgresql"],
    }

    res_str = verify_settlement_integrity("SET-1001")
    res = json.loads(res_str)
    assert res["success"] is True
    assert res["settlement_id"] == "SET-1001"
    assert res["balanced"] is True
    assert res["total_debit"] == "500.00"

@patch('mcp_server.server._list_unbalanced')
def test_list_unbalanced_settlements_tool(mock_list):
    mock_list.return_value = [
        {"settlement_id": "STL-99", "total_debit": "100.00", "total_credit": "80.00", "difference": "20.00", "entry_count": 2}
    ]

    res_str = tool_list_unbalanced(merchant_id="MER-1001", limit=10)
    res = json.loads(res_str)
    assert res["success"] is True
    assert res["unbalanced_count"] == 1
    assert res["settlements"][0]["settlement_id"] == "STL-99"
