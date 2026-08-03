from mcp_server.database.postgres_client import PostgresClient
from mcp_server.auth import AuthManager
from mcp_server.audit import AuditLogger
from mcp_server.schemas import BaseResponse

pg_client = PostgresClient()
auth_manager = AuthManager()

def calculate_merchant_payable_balance(caller_id: str, merchant_id: str, session_id: str = None) -> BaseResponse:
    """Calculates the absolute payable balance for a merchant based on the ledger."""
    is_auth, reason = auth_manager.verify_access(caller_id, merchant_id)
    if not is_auth:
        AuditLogger.log_tool_call(caller_id, session_id, "calculate_merchant_payable_balance", merchant_id, {}, ["redis"], False, error_category="unauthorized")
        return BaseResponse(success=False, message=reason, caller_id=caller_id, merchant_id=merchant_id, requested_action="calculate_merchant_payable_balance")

    query = """
        SELECT 
            SUM(CASE WHEN entry_type = 'credit' THEN amount ELSE 0 END) as total_credits,
            SUM(CASE WHEN entry_type = 'debit' THEN amount ELSE 0 END) as total_debits
        FROM ledger_entries
        WHERE merchant_id = %s AND account_code = 'merchant_payable'
    """
    try:
        results = pg_client.execute_query(query, (merchant_id,))
        if results and len(results) > 0:
            totals = results[0]
            credits = float(totals['total_credits'] or 0)
            debits = float(totals['total_debits'] or 0)
            balance = credits - debits
            
            AuditLogger.log_tool_call(caller_id, session_id, "calculate_merchant_payable_balance", merchant_id, {}, ["redis", "postgres"], True, 1)
            return BaseResponse(
                success=True,
                message="Balance calculated successfully.",
                caller_id=caller_id,
                merchant_id=merchant_id,
                requested_action="calculate_merchant_payable_balance",
                data={"payable_balance": balance, "currency": "USD", "total_credits": credits, "total_debits": debits},
                source_summary={"redis": "Authorization verified", "postgres": "Ledger balance calculated via SQL SUM"}
            )
        return BaseResponse(success=False, message="No ledger entries found.", caller_id=caller_id, merchant_id=merchant_id, requested_action="calculate_merchant_payable_balance")
    except Exception as e:
        return BaseResponse(success=False, message="Database error.", caller_id=caller_id, merchant_id=merchant_id, requested_action="calculate_merchant_payable_balance")
