import pytest
from unittest.mock import patch, MagicMock
import json

from mcp_server.server import (
    get_transaction_status,
    get_merchant_profile,
    get_merchant_ledger_balance,
    get_merchant_summary,
    get_system_schema,
    get_support_policy,
    summarize_merchant_disputes
)

# ====================
# Redis Tests
# ====================

@patch('mcp_server.server.redis.client')
def test_get_merchant_profile_success(mock_redis_client):
    mock_redis_client.get.return_value = json.dumps({
        "merchant_id": "MER-1005",
        "legal_name": "Test Store",
        "kyc_status": "verified",
        "active": True
    })
    
    result = json.loads(get_merchant_profile("MER-1005"))
    assert result["success"] is True
    assert result["merchant_id"] == "MER-1005"
    assert result["legal_name"] == "Test Store"
    mock_redis_client.get.assert_called_with("merchant:MER-1005")

@patch('mcp_server.server.redis.client')
def test_get_merchant_profile_invalid_id(mock_redis_client):
    # Test Invalid merchant ID
    result = json.loads(get_merchant_profile(None))
    assert result["success"] is False
    assert "Invalid merchant_id format" in result["message"]

@patch('mcp_server.server.redis.client')
def test_get_merchant_profile_missing(mock_redis_client):
    # Test Missing record
    mock_redis_client.get.return_value = None
    result = json.loads(get_merchant_profile("MER-UNKNOWN"))
    assert result["success"] is False
    assert "not found" in result["message"]

@patch('mcp_server.server.redis.client')
def test_redis_command_injection_attempt(mock_redis_client):
    # Simulating a Redis command injection attempt
    # The tool should treat it as a literal string and format it safely into the string "merchant:{merchant_id}"
    malicious_input = 'MER-1005" KEYS *'
    get_merchant_profile(malicious_input)
    # Validate it didn't execute arbitrary redis commands, but instead formatted it into a key lookup
    mock_redis_client.get.assert_called_with('merchant:MER-1005" KEYS *')

# ====================
# MongoDB Tests
# ====================

@patch('mcp_server.server.mongo')
def test_get_transaction_status_success(mock_mongo):
    mock_mongo.transactions.find_one.return_value = {
        "txn_id": "TXN-9001",
        "merchant_id": "MER-1005",
        "status": "settled",
        "amount": 150.00
    }
    
    result = json.loads(get_transaction_status("TXN-9001"))
    assert result["success"] is True
    assert result["txn_id"] == "TXN-9001"
    assert result["status"] == "settled"

@patch('mcp_server.server.mongo')
def test_mongodb_operator_injection_attempt(mock_mongo):
    # Simulating a NoSQL injection attempt where the user passes a dict (if somehow bypassed)
    # The tool must only accept str.
    # We call it with a malicious dict:
    malicious_input = {"$ne": None}
    result = json.loads(get_transaction_status(malicious_input))
    assert result["success"] is False
    assert "Invalid txn_id format" in result["message"]
    mock_mongo.transactions.find_one.assert_not_called()

# ====================
# PostgreSQL Tests
# ====================

@patch('mcp_server.server.postgres')
def test_get_merchant_ledger_balance_success(mock_postgres):
    mock_postgres.execute_query.return_value = [{
        'row_count': 10,
        'total_debit': 50.0,
        'total_credit': 200.0
    }]
    
    result = json.loads(get_merchant_ledger_balance("MER-1005"))
    assert result["success"] is True
    assert result["total_credit"] == 200.0
    assert result["total_debit"] == 50.0
    assert result["net_balance"] == 150.0
    
    # Verify Parameterized SQL usage
    call_args = mock_postgres.execute_query.call_args[0]
    assert "%s" in call_args[0]  # Parameterized placeholder exists
    assert call_args[1] == ("MER-1005",) # Value is passed as parameter tuple

@patch('mcp_server.server.postgres')
def test_sql_injection_attempt(mock_postgres):
    malicious_input = "MER-1005' OR '1'='1"
    get_merchant_ledger_balance(malicious_input)
    call_args = mock_postgres.execute_query.call_args[0]
    # The SQL injection string should just be passed safely into the tuple parameter, avoiding injection.
    assert call_args[1] == (malicious_input,)

# ====================
# Cross-Store Tool Tests
# ====================

@patch('mcp_server.server.redis.client')
@patch('mcp_server.server.mongo')
@patch('mcp_server.server.postgres')
def test_get_merchant_summary_success(mock_postgres, mock_mongo, mock_redis_client):
    mock_redis_client.get.return_value = json.dumps({"merchant_id": "MER-1005"})
    
    mock_mongo.limit_results.return_value = [
        {"txn_id": "T1", "status": "settled"},
        {"txn_id": "T2", "status": "pending"}
    ]
    
    mock_postgres.execute_query.return_value = [{
        'total_debit': 100.0,
        'total_credit': 300.0
    }]
    
    result = json.loads(get_merchant_summary("MER-1005"))
    
    assert result["success"] is True
    assert "Redis" in result["sources_accessed"]
    assert "MongoDB" in result["sources_accessed"]
    assert "PostgreSQL" in result["sources_accessed"]
    
    assert result["ledger_summary"]["net_balance"] == 200.0
    assert result["status_counts"]["settled"] == 1
    assert result["status_counts"]["pending"] == 1

@patch('mcp_server.server.cache')
@patch('mcp_server.server.redis.client')
@patch('mcp_server.server.mongo')
@patch('mcp_server.server.postgres')
def test_partial_database_failure(mock_postgres, mock_mongo, mock_redis_client, mock_cache):
    # Bypass cache so we always do a live fetch
    mock_cache.get.return_value = None
    mock_cache.acquire_lock.return_value = True

    # Simulate Postgres failure, Redis and Mongo succeed
    mock_redis_client.get.return_value = json.dumps({"merchant_id": "MER-1005"})
    mock_mongo.limit_results.return_value = [{"txn_id": "T1", "status": "settled"}]
    mock_postgres.execute_query.side_effect = Exception("DB Down")

    result = json.loads(get_merchant_summary("MER-1005"))

    assert result["success"] is True  # It partially succeeded
    assert "Redis" in result["sources_accessed"]
    assert "MongoDB" in result["sources_accessed"]
    assert "PostgreSQL" not in result["sources_accessed"]
    assert "PostgreSQL access failed." in result["warnings"]

# ====================
# Resources & Prompts Tests
# ====================

def test_resource_readability():
    schema = get_system_schema()
    policy = get_support_policy()
    
    assert "PayDesk Database Schema Overview" in schema
    assert "Redis" in schema
    assert "PayDesk Support Policy" in policy

def test_prompt_template_rendering():
    prompt = summarize_merchant_disputes("MER-9999")
    assert "MER-9999" in prompt
    assert "get_merchant_profile" in prompt
