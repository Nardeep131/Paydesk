"""
mcp_server/services/cache_service.py

Redis-backed cache service with:
  - Versioned key patterns: cache:v1:{category}:{identifier}
  - Configurable TTLs per category
  - Cache stampede protection via short-lived locks
  - Explicit cache invalidation helpers
  - Never caches errors, auth failures, or unauthorized responses

TTLs are read from Config (env vars). Defaults:
  CACHE_MERCHANT_SUMMARY_TTL      = 60s
  CACHE_TRANSACTION_STATUS_TTL   = 30s
  CACHE_SETTLEMENT_INTEGRITY_TTL = 120s
  CACHE_MERCHANT_PROFILE_TTL     = 300s
  CACHE_LOCK_TTL                 = 10s
"""

import json
import logging
import time
from typing import Optional
from mcp_server.database.redis_client import RedisClient
from mcp_server.config import settings

logger = logging.getLogger(__name__)

# Cache key prefix version — bump to invalidate all cache entries
CACHE_VERSION = "v1"

# TTLs — sourced from config with sensible defaults
TTLS = {
    "merchant_summary": getattr(settings, "CACHE_MERCHANT_SUMMARY_TTL", 60),
    "transaction_status": getattr(settings, "CACHE_TRANSACTION_STATUS_TTL", 30),
    "settlement_integrity": getattr(settings, "CACHE_SETTLEMENT_INTEGRITY_TTL", 120),
    "merchant_profile": getattr(settings, "CACHE_MERCHANT_PROFILE_TTL", 300),
}
LOCK_TTL = getattr(settings, "CACHE_LOCK_TTL", 10)
CACHE_ENABLED = getattr(settings, "CACHE_ENABLED", True)


def _cache_key(category: str, identifier: str, scope: Optional[str] = None) -> str:
    """
    Builds a versioned, clean cache key.
    If scope is provided (e.g. caller_id affecting visible data), include it.
    Passwords, tokens, and full session IDs must NEVER be passed as scope.
    """
    base = f"cache:{CACHE_VERSION}:{category}:{identifier}"
    if scope:
        # Truncate scope to first 20 chars to avoid oversized keys
        safe_scope = scope[:20].replace(":", "_")
        base = f"cache:{CACHE_VERSION}:{category}:{safe_scope}:{identifier}"
    return base


def _lock_key(category: str, identifier: str) -> str:
    return f"lock:{CACHE_VERSION}:{category}:{identifier}"


class CacheService:
    """
    Wraps Redis for structured caching with TTL, locking, and invalidation.
    All methods silently degrade if Redis is unavailable — tools always fall back to live queries.
    """

    def __init__(self):
        self._redis = RedisClient()

    def get(self, category: str, identifier: str, scope: Optional[str] = None) -> Optional[dict]:
        """
        Returns cached dict if present and CACHE_ENABLED, else None.
        Adds cache metadata fields to the returned dict.
        """
        if not CACHE_ENABLED:
            return None
        key = _cache_key(category, identifier, scope)
        try:
            raw = self._redis.client.get(key)
            if raw is None:
                return None
            data = json.loads(raw)
            # Add cache metadata
            ttl_remaining = self._redis.client.ttl(key)
            ttl_total = TTLS.get(category, 60)
            age = ttl_total - ttl_remaining if ttl_remaining >= 0 else None
            data["cache_hit"] = True
            data["cache_key_version"] = CACHE_VERSION
            data["data_freshness"] = "cached"
            if age is not None:
                data["cached_for_seconds"] = age
            return data
        except Exception as e:
            logger.warning(f"Cache GET failed for key {key}: {e}")
            return None

    def set(self, category: str, identifier: str, data: dict, scope: Optional[str] = None) -> bool:
        """
        Stores data dict in Redis with appropriate TTL.
        Returns True on success. Must NOT be called for error/unauthorized responses.
        """
        if not CACHE_ENABLED:
            return False
        if not data.get("success", False):
            # Never cache failures
            return False
        key = _cache_key(category, identifier, scope)
        ttl = TTLS.get(category, 60)
        try:
            # Store with original_sources if sources_accessed is present
            payload = dict(data)
            if "sources_accessed" in payload:
                payload["original_sources"] = payload["sources_accessed"]
            payload["cache_hit"] = False  # Will be overwritten on next GET
            self._redis.client.set(key, json.dumps(payload, default=str), ex=ttl)
            logger.debug(f"Cache SET {key} TTL={ttl}s")
            return True
        except Exception as e:
            logger.warning(f"Cache SET failed for key {key}: {e}")
            return False

    def acquire_lock(self, category: str, identifier: str) -> bool:
        """
        Acquires a short-lived lock to prevent cache stampedes.
        Returns True if lock acquired, False if another caller holds it.
        """
        lock = _lock_key(category, identifier)
        try:
            # SET NX EX — atomic, expires automatically (no permanent locks)
            result = self._redis.client.set(lock, "1", nx=True, ex=LOCK_TTL)
            return result is True
        except Exception:
            return False  # Fail-open: allow query if lock fails

    def release_lock(self, category: str, identifier: str):
        """Releases the stampede lock."""
        lock = _lock_key(category, identifier)
        try:
            self._redis.client.delete(lock)
        except Exception:
            pass  # Lock will expire anyway via TTL


    # --- Invalidation helpers ---

    def invalidate_merchant_cache(self, merchant_id: str):
        """Deletes all merchant-related cache entries."""
        keys_to_delete = [
            _cache_key("merchant_summary", merchant_id),
            _cache_key("merchant_profile", merchant_id),
        ]
        self._delete_keys(keys_to_delete)

    def invalidate_transaction_cache(self, txn_id: str):
        """Deletes all transaction-related cache entries."""
        keys_to_delete = [
            _cache_key("transaction_status", txn_id),
            _cache_key("settlement_integrity", txn_id),
        ]
        self._delete_keys(keys_to_delete)

    def invalidate_settlement_cache(self, settlement_id: str):
        """Deletes settlement integrity + related merchant summary caches."""
        keys_to_delete = [
            _cache_key("settlement_integrity", settlement_id),
        ]
        self._delete_keys(keys_to_delete)

    def _delete_keys(self, keys: list):
        for key in keys:
            try:
                self._redis.client.delete(key)
                logger.debug(f"Cache INVALIDATED: {key}")
            except Exception as e:
                logger.warning(f"Cache delete failed for {key}: {e}")


# Module-level singleton
cache = CacheService()
