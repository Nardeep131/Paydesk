from mcp_server.database.mongo_client import MongoClientManager
from mcp_server.auth import AuthManager
from mcp_server.audit import AuditLogger
from mcp_server.schemas import BaseResponse
import logging

mongo_manager = MongoClientManager()
auth_manager = AuthManager()
logger = logging.getLogger(__name__)

def get_transaction_by_id(caller_id: str, merchant_id: str, txn_id: str, session_id: str = None) -> BaseResponse:
    """Retrieves a specific transaction document from MongoDB."""
    is_auth, reason = auth_manager.verify_access(caller_id, merchant_id)
    if not is_auth:
        AuditLogger.log_tool_call(caller_id, session_id, "get_transaction_by_id", merchant_id, {"txn_id": txn_id}, ["redis"], False, error_category="unauthorized")
        return BaseResponse(success=False, message=reason, caller_id=caller_id, merchant_id=merchant_id, requested_action="get_transaction_by_id")

    try:
        # We query with merchant_id to ensure callers can't guess other merchants' txn_ids
        txn = mongo_manager.transactions.find_one({"txn_id": txn_id, "merchant_id": merchant_id}, {"_id": 0})
        if txn:
            AuditLogger.log_tool_call(caller_id, session_id, "get_transaction_by_id", merchant_id, {"txn_id": txn_id}, ["redis", "mongodb"], True, 1)
            return BaseResponse(
                success=True,
                message="Transaction found.",
                caller_id=caller_id,
                merchant_id=merchant_id,
                requested_action="get_transaction_by_id",
                data=txn,
                source_summary={"redis": "Authorization verified", "mongodb": "Transaction retrieved"}
            )
        else:
            AuditLogger.log_tool_call(caller_id, session_id, "get_transaction_by_id", merchant_id, {"txn_id": txn_id}, ["redis", "mongodb"], False, error_category="not_found")
            return BaseResponse(success=False, message="Transaction not found.", caller_id=caller_id, merchant_id=merchant_id, requested_action="get_transaction_by_id")
    except Exception as e:
        logger.error(f"Error in get_transaction_by_id: {e}")
        return BaseResponse(success=False, message="Database error.", caller_id=caller_id, merchant_id=merchant_id, requested_action="get_transaction_by_id")

def list_transactions_by_merchant(caller_id: str, merchant_id: str, session_id: str = None) -> BaseResponse:
    """Lists transactions for a merchant, with safety limits."""
    is_auth, reason = auth_manager.verify_access(caller_id, merchant_id)
    if not is_auth:
        return BaseResponse(success=False, message=reason, caller_id=caller_id, merchant_id=merchant_id, requested_action="list_transactions_by_merchant")

    try:
        cursor = mongo_manager.transactions.find({"merchant_id": merchant_id}, {"_id": 0}).sort("created_at", -1)
        txns = mongo_manager.limit_results(cursor)
        AuditLogger.log_tool_call(caller_id, session_id, "list_transactions_by_merchant", merchant_id, {}, ["redis", "mongodb"], True, len(txns))
        return BaseResponse(
            success=True,
            message=f"Found {len(txns)} transactions.",
            caller_id=caller_id,
            merchant_id=merchant_id,
            requested_action="list_transactions_by_merchant",
            data=txns,
            source_summary={"redis": "Authorization verified", "mongodb": "Transactions retrieved with limit"}
        )
    except Exception as e:
        return BaseResponse(success=False, message="Database error.", caller_id=caller_id, merchant_id=merchant_id, requested_action="list_transactions_by_merchant")
