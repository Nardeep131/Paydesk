from mcp_server.database.redis_client import RedisClient
from mcp_server.auth import AuthManager
from mcp_server.audit import AuditLogger
from mcp_server.schemas import BaseResponse

redis_client = RedisClient()
auth_manager = AuthManager()

def get_caller_identity(caller_id: str, session_id: str = None) -> BaseResponse:
    """Retrieves the identity profile for the caller."""
    is_valid = auth_manager.validate_session(session_id) if session_id else True
    
    merchant = redis_client.get_merchant_profile(caller_id)
    if merchant:
        AuditLogger.log_tool_call(caller_id, session_id, "get_caller_identity", caller_id, {"caller_id": caller_id}, ["redis"], True)
        return BaseResponse(
            success=True, 
            message="Merchant identity retrieved.",
            caller_id=caller_id,
            requested_action="get_caller_identity",
            data=merchant,
            source_summary={"redis": "Identity verified via Redis"}
        )
        
    admin = redis_client.get_admin_profile(caller_id)
    if admin:
        AuditLogger.log_tool_call(caller_id, session_id, "get_caller_identity", caller_id, {"caller_id": caller_id}, ["redis"], True)
        return BaseResponse(
            success=True, 
            message="Admin identity retrieved.",
            caller_id=caller_id,
            requested_action="get_caller_identity",
            data=admin,
            source_summary={"redis": "Identity verified via Redis"}
        )

    AuditLogger.log_tool_call(caller_id, session_id, "get_caller_identity", caller_id, {"caller_id": caller_id}, ["redis"], False, error_category="identity_not_found")
    return BaseResponse(
        success=False,
        message="Caller identity not found.",
        caller_id=caller_id,
        requested_action="get_caller_identity",
        source_summary={"redis": "Lookup failed"}
    )

def get_caller_scope(caller_id: str, session_id: str = None) -> BaseResponse:
    """Retrieves the allowed merchant scope for the caller."""
    scope = auth_manager.get_caller_scope(caller_id)
    AuditLogger.log_tool_call(caller_id, session_id, "get_caller_scope", None, {"caller_id": caller_id}, ["redis"], True)
    return BaseResponse(
        success=True,
        message="Scope retrieved.",
        caller_id=caller_id,
        requested_action="get_caller_scope",
        data={"allowed_merchants": scope},
        source_summary={"redis": "Scope verified via Redis"}
    )
