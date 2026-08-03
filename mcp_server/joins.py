from mcp_server.tools.identity_tools import get_caller_identity
from mcp_server.tools.transaction_tools import get_transaction_by_id, list_transactions_by_merchant
from mcp_server.tools.ledger_tools import calculate_merchant_payable_balance
from mcp_server.schemas import BaseResponse

def get_merchant_complete_overview(caller_id: str, merchant_id: str, session_id: str = None) -> BaseResponse:
    """
    Performs an application-level join combining:
    1. Identity (Redis)
    2. Transactions (MongoDB)
    3. Ledger Balance (PostgreSQL)
    """
    
    # 1. Identity & Auth (Redis)
    identity_res = get_caller_identity(merchant_id, session_id)
    if not identity_res.success:
        return BaseResponse(success=False, message="Could not resolve merchant identity", caller_id=caller_id, merchant_id=merchant_id, requested_action="get_merchant_complete_overview")
        
    merchant_data = identity_res.data
    
    # 2. Transactions (MongoDB)
    txns_res = list_transactions_by_merchant(caller_id, merchant_id, session_id)
    if not txns_res.success:
        return txns_res # Return the auth or db error
        
    transactions = txns_res.data
    
    # 3. Ledger (PostgreSQL)
    ledger_res = calculate_merchant_payable_balance(caller_id, merchant_id, session_id)
    if not ledger_res.success:
        return ledger_res
        
    balance_data = ledger_res.data
    
    # Assemble Join
    joined_data = {
        "merchant_profile": merchant_data,
        "financial_status": balance_data,
        "recent_transactions": transactions[:5] # Only include top 5 for brevity
    }
    
    source_summary = {
        "redis": identity_res.source_summary.get("redis"),
        "mongodb": txns_res.source_summary.get("mongodb"),
        "postgres": ledger_res.source_summary.get("postgres")
    }

    return BaseResponse(
        success=True,
        message="Complete merchant overview compiled.",
        caller_id=caller_id,
        merchant_id=merchant_id,
        requested_action="get_merchant_complete_overview",
        data=joined_data,
        source_summary=source_summary
    )
