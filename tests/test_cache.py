import pytest
from unittest.mock import patch, MagicMock
import json

from mcp_server.services.cache_service import CacheService, _cache_key
from mcp_server.server import get_merchant_summary

@patch('mcp_server.services.cache_service.RedisClient')
def test_cache_miss_then_hit(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis

    # 1. First call: get returns None -> cache miss
    mock_redis.client.get.return_value = None
    cache_svc = CacheService()

    data = cache_svc.get("merchant_summary", "MER-1001")
    assert data is None

    # 2. Set cache
    payload = {"success": True, "merchant_id": "MER-1001", "sources_accessed": ["Redis"]}
    mock_redis.client.ttl.return_value = 50
    cache_svc.set("merchant_summary", "MER-1001", payload)

    # Verify set call
    assert mock_redis.client.set.called
    call_args = mock_redis.client.set.call_args
    assert call_args[0][0] == "cache:v1:merchant_summary:MER-1001"
    assert call_args[1].get("ex") == 60  # Default TTL

    # 3. Second call: get returns cached json -> cache hit
    mock_redis.client.get.return_value = json.dumps(payload)
    hit_data = cache_svc.get("merchant_summary", "MER-1001")

    assert hit_data is not None
    assert hit_data["cache_hit"] is True
    assert hit_data["data_freshness"] == "cached"
    assert hit_data["cached_for_seconds"] == 10  # 60 - 50

def test_cache_never_caches_failures():
    mock_redis = MagicMock()
    with patch('mcp_server.services.cache_service.RedisClient', return_value=mock_redis):
        cache_svc = CacheService()
        # Attempt to set failure payload
        failure_payload = {"success": False, "message": "Access denied"}
        res = cache_svc.set("merchant_summary", "MER-1001", failure_payload)
        assert res is False
        assert not mock_redis.client.set.called

def test_cache_scope_in_key():
    key = _cache_key("merchant_summary", "MER-1001", scope="CALLER-123")
    assert "CALLER-123" in key
    assert "cache:v1:merchant_summary:CALLER-123:MER-1001" in key

@patch('mcp_server.services.cache_service.RedisClient')
def test_cache_invalidation(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis
    cache_svc = CacheService()

    cache_svc.invalidate_merchant_cache("MER-1001")

    # Should delete both merchant_summary and merchant_profile keys
    assert mock_redis.client.delete.call_count == 2
    deleted_keys = [call[0][0] for call in mock_redis.client.delete.call_args_list]
    assert "cache:v1:merchant_summary:MER-1001" in deleted_keys
    assert "cache:v1:merchant_profile:MER-1001" in deleted_keys

@patch('mcp_server.services.cache_service.RedisClient')
def test_stampede_lock(mock_redis_cls):
    mock_redis = MagicMock()
    mock_redis_cls.return_value = mock_redis
    cache_svc = CacheService()

    mock_redis.client.set.return_value = True
    acquired = cache_svc.acquire_lock("merchant_summary", "MER-1001")
    assert acquired is True
    assert mock_redis.client.set.called

    cache_svc.release_lock("merchant_summary", "MER-1001")
    assert mock_redis.client.delete.called
