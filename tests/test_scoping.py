import pytest
from unittest.mock import patch, MagicMock
import json

from mcp_server.auth import AuthManager
from mcp_server.server import get_merchant_summary, verify_transaction_ledger_integrity

@patch('mcp_server.auth.RedisClient')
def test_merchant_can_access_own_records(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis
    auth = AuthManager()

    # Setup caller MER-1001 scope = ["MER-1001"]
    mock_redis.get_caller_scope.return_value = ["MER-1001"]
    mock_redis.get_merchant_profile.return_value = {"merchant_id": "MER-1001"}
    mock_redis.get_admin_profile.return_value = None

    is_auth, reason = auth.verify_access("MER-1001", "MER-1001")
    assert is_auth is True
    assert "Merchant access granted" in reason

@patch('mcp_server.auth.RedisClient')
def test_merchant_cannot_access_other_merchant(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis
    auth = AuthManager()

    # Scope for MER-1001 is only MER-1001
    mock_redis.get_caller_scope.return_value = ["MER-1001"]
    mock_redis.get_merchant_profile.return_value = {"merchant_id": "MER-1001"}
    mock_redis.get_admin_profile.return_value = None

    is_auth, reason = auth.verify_access("MER-1001", "MER-1002")
    assert is_auth is False
    assert "Access denied" in reason

@patch('mcp_server.auth.RedisClient')
def test_admin_wildcard_scope(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis
    auth = AuthManager()

    mock_redis.get_caller_scope.return_value = ["*"]
    mock_redis.get_admin_profile.return_value = {"user_id": "ADM-001"}
    mock_redis.get_merchant_profile.return_value = None

    is_auth, reason = auth.verify_access("ADM-001", "MER-9999")
    assert is_auth is True
    assert "Admin access granted" in reason

@patch('mcp_server.auth.RedisClient')
def test_unknown_caller_rejected(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis
    auth = AuthManager()

    mock_redis.get_caller_scope.return_value = []
    mock_redis.get_merchant_profile.return_value = None
    mock_redis.get_admin_profile.return_value = None

    is_auth, reason = auth.verify_access("UNKNOWN-CALLER", "MER-1001")
    assert is_auth is False
    assert "Caller identity not found" in reason

@patch('mcp_server.server.auth.verify_access')
def test_tool_enforces_auth_rejection(mock_verify):
    mock_verify.return_value = (False, "Access denied. Caller scope does not permit accessing this merchant's data.")

    # Call get_merchant_summary with unauthorized caller
    res_str = get_merchant_summary("MER-1002", caller_id="MER-1001")
    res = json.loads(res_str)

    assert res["success"] is False
    assert "Access denied" in res["message"]
    # Ensure no database records/summaries were included
    assert res.get("merchant") is None
    assert res.get("latest_transactions") == []
