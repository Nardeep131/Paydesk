"""
mcp_server/services/memory_service.py

Short-lived Redis conversation memory for session context.

Key pattern: memory:v1:{session_id}
TTL: CONVERSATION_MEMORY_TTL (default 1800s)

Stores only safe, non-sensitive context fields:
    last_merchant_id, last_txn_id, last_ticket_id,
    last_settlement_id, last_tool_name, updated_at

Does NOT store:
    Passwords, tokens, financial records, full ticket descriptions, PII.

Sessions are isolated — one session cannot read another session's memory.
"""

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Optional
from mcp_server.database.redis_client import RedisClient
from mcp_server.config import settings

logger = logging.getLogger(__name__)

MEMORY_VERSION = "v1"
MEMORY_TTL = getattr(settings, "CONVERSATION_MEMORY_TTL", 1800)

# Only these fields are allowed to be stored in memory
_ALLOWED_MEMORY_FIELDS = {
    "last_merchant_id",
    "last_txn_id",
    "last_ticket_id",
    "last_settlement_id",
    "last_tool_name",
    "updated_at",
}

# Identifier validation patterns (matching project ID formats)
_ID_PATTERNS = {
    "last_merchant_id": re.compile(r"^MER-\d+$"),
    "last_txn_id": re.compile(r"^TXN-\d+$"),
    "last_ticket_id": re.compile(r"^TKT-\d+$"),
    "last_settlement_id": re.compile(r"^STL-\d+$"),
    "last_tool_name": re.compile(r"^[a-z_]{3,50}$"),
}

_redis = RedisClient()


def _memory_key(session_id: str) -> str:
    return f"memory:{MEMORY_VERSION}:{session_id}"


def _validate_session_id(session_id: str) -> bool:
    """Session IDs must be non-empty strings, max 128 chars, no special chars."""
    if not session_id or not isinstance(session_id, str):
        return False
    if len(session_id) > 128:
        return False
    # Allow alphanumeric, hyphens, underscores only
    return bool(re.match(r"^[a-zA-Z0-9\-_]+$", session_id))


def get_session_memory(session_id: str) -> Optional[dict]:
    """
    Returns the memory dict for the given session, or None.
    Refreshes TTL on valid access.
    """
    if not _validate_session_id(session_id):
        return None
    key = _memory_key(session_id)
    try:
        raw = _redis.client.get(key)
        if raw is None:
            return None
        data = json.loads(raw)
        # Refresh TTL on active use
        _redis.client.expire(key, MEMORY_TTL)
        return data
    except Exception as e:
        logger.warning(f"Memory GET failed for session {session_id[:8]}...: {e}")
        return None


def update_session_memory(session_id: str, updates: dict) -> bool:
    """
    Merges `updates` into the existing session memory.
    Only allowed fields are stored. Identifiers are validated by pattern.
    TTL is refreshed on every valid update.
    """
    if not _validate_session_id(session_id):
        logger.warning("update_session_memory: invalid session_id rejected")
        return False

    # Get existing or start fresh
    existing = get_session_memory(session_id) or {}

    for field, value in updates.items():
        if field not in _ALLOWED_MEMORY_FIELDS:
            logger.debug(f"Memory: rejected disallowed field '{field}'")
            continue
        if value is None:
            continue
        # Validate against pattern if defined
        pattern = _ID_PATTERNS.get(field)
        if pattern and not pattern.match(str(value)):
            logger.warning(f"Memory: rejected invalid value for '{field}': {str(value)[:20]}")
            continue
        existing[field] = value

    existing["updated_at"] = datetime.now(timezone.utc).isoformat()

    key = _memory_key(session_id)
    try:
        _redis.client.setex(key, MEMORY_TTL, json.dumps(existing))
        return True
    except Exception as e:
        logger.warning(f"Memory SET failed for session {session_id[:8]}...: {e}")
        return False


def clear_session_memory(session_id: str) -> bool:
    """
    Clears all memory for the given session.
    Returns True if deleted, False if not found or invalid.
    """
    if not _validate_session_id(session_id):
        return False
    key = _memory_key(session_id)
    try:
        deleted = _redis.client.delete(key)
        return deleted > 0
    except Exception as e:
        logger.warning(f"Memory CLEAR failed: {e}")
        return False


def resolve_followup_identifier(session_id: str, field: str) -> Optional[str]:
    """
    Resolves a follow-up reference field (e.g. 'last_merchant_id') from session memory.
    Returns the stored value or None if not found.
    Never reveals whether a different session_id holds a value.
    """
    if not _validate_session_id(session_id):
        return None
    if field not in _ALLOWED_MEMORY_FIELDS:
        return None
    memory = get_session_memory(session_id)
    if not memory:
        return None
    return memory.get(field)
