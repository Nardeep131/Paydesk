from typing import Tuple, List, Optional
from mcp_server.database.redis_client import RedisClient

class AuthManager:
    def __init__(self):
        self.redis = RedisClient()

    def get_caller_scope(self, caller_id: str) -> List[str]:
        """Returns the list of merchant IDs the caller is allowed to access."""
        scope = self.redis.get_caller_scope(caller_id)
        return scope if scope else []

    def verify_access(self, caller_id: str, requested_merchant_id: str) -> Tuple[bool, str]:
        """
        Verifies if a caller can access a specific merchant's data.
        Returns (is_authorized, reason)
        """
        if not caller_id:
            return False, "Unknown caller."

        # Check if caller is explicitly defined as merchant or admin
        merchant_profile = self.redis.get_merchant_profile(caller_id)
        admin_profile = self.redis.get_admin_profile(caller_id)
        
        if not merchant_profile and not admin_profile:
            return False, "Caller identity not found in directory."

        allowed_merchants = self.get_caller_scope(caller_id)
        
        if not allowed_merchants:
            return False, "Caller has no access scope defined."

        if "*" in allowed_merchants:
            return True, "Admin access granted."

        if requested_merchant_id in allowed_merchants:
            return True, "Merchant access granted."

        return False, "Access denied. Caller scope does not permit accessing this merchant's data."

    def validate_session(self, session_id: str) -> bool:
        """Validates if a session is currently active."""
        if not session_id:
            return False
        return self.redis.validate_session(session_id) is not None
