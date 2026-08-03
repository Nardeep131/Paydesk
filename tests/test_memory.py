import pytest
from unittest.mock import patch, MagicMock
import json

from mcp_server.services.memory_service import (
    get_session_memory,
    update_session_memory,
    clear_session_memory,
    resolve_followup_identifier,
)
from mcp_server.server import get_my_conversation_context, clear_my_conversation_context

@patch('mcp_server.services.memory_service._redis')
def test_update_and_get_session_memory(mock_redis):
    mock_client = MagicMock()
    mock_redis.client = mock_client
    mock_client.get.return_value = None

    session_id = "sess-abc-123"
    updates = {
        "last_merchant_id": "MER-1005",
        "last_txn_id": "TXN-20001",
        "disallowed_field": "secret_data"
    }

    success = update_session_memory(session_id, updates)
    assert success is True

    # Check that setex was called with sanitized dict
    assert mock_client.setex.called
    saved_data = json.loads(mock_client.setex.call_args[0][2])
    assert saved_data["last_merchant_id"] == "MER-1005"
    assert saved_data["last_txn_id"] == "TXN-20001"
    assert "disallowed_field" not in saved_data  # Sanitized!

@patch('mcp_server.services.memory_service._redis')
def test_invalid_identifier_rejection(mock_redis):
    mock_client = MagicMock()
    mock_redis.client = mock_client
    mock_client.get.return_value = None

    session_id = "sess-abc-123"
    updates = {
        "last_merchant_id": "INVALID' OR 1=1--",  # SQL injection attempt into memory
    }

    update_session_memory(session_id, updates)
    saved_data = json.loads(mock_client.setex.call_args[0][2])
    assert "last_merchant_id" not in saved_data  # Invalid ID pattern rejected!

@patch('mcp_server.services.memory_service._redis')
def test_session_isolation(mock_redis):
    mock_client = MagicMock()
    mock_redis.client = mock_client

    # Session 1 has data, Session 2 has none
    def get_side_effect(key):
        if "sess-1" in key:
            return json.dumps({"last_merchant_id": "MER-1001"})
        return None

    mock_client.get.side_effect = get_side_effect

    val1 = resolve_followup_identifier("sess-1", "last_merchant_id")
    val2 = resolve_followup_identifier("sess-2", "last_merchant_id")

    assert val1 == "MER-1001"
    assert val2 is None  # Session 2 cannot see Session 1 memory

@patch('mcp_server.services.memory_service._redis')
def test_clear_session_memory(mock_redis):
    mock_client = MagicMock()
    mock_redis.client = mock_client
    mock_client.delete.return_value = 1

    cleared = clear_session_memory("sess-1")
    assert cleared is True
    mock_client.delete.assert_called_with("memory:v1:sess-1")

@patch('mcp_server.server.get_session_memory')
def test_get_my_conversation_context_tool(mock_get_mem):
    mock_get_mem.return_value = {
        "last_merchant_id": "MER-1005",
        "last_txn_id": "TXN-20001",
        "updated_at": "2026-08-01T00:00:00Z"
    }

    res_str = get_my_conversation_context("sess-123")
    res = json.loads(res_str)
    assert res["success"] is True
    assert res["last_merchant_id"] == "MER-1005"
    assert res["last_txn_id"] == "TXN-20001"
