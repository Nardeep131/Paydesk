import logging
import uuid
from datetime import datetime, timezone
from typing import Optional, List
from mcp_server.config import settings

# Setup standard logger
logger = logging.getLogger("audit_logger")
logger.setLevel(getattr(logging, settings.APP_LOG_LEVEL.upper(), logging.INFO))
ch = logging.StreamHandler()
formatter = logging.Formatter('%(asctime)s - AUDIT - %(message)s')
ch.setFormatter(formatter)
logger.addHandler(ch)

class AuditLogger:
    @staticmethod
    def log_tool_call(
        caller_id: str,
        session_id: Optional[str],
        tool_name: str,
        merchant_id: Optional[str],
        requested_identifiers: dict,
        databases_accessed: List[str],
        success: bool,
        result_count: int = 0,
        error_category: Optional[str] = None
    ) -> str:
        """Logs a tool call and returns a unique audit_id."""
        audit_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        
        log_entry = {
            "audit_id": audit_id,
            "timestamp": timestamp,
            "caller_id": caller_id,
            "session_id": session_id,
            "tool_name": tool_name,
            "merchant_id": merchant_id,
            "identifiers": requested_identifiers,
            "databases": databases_accessed,
            "success": success,
            "result_count": result_count,
            "error_category": error_category
        }
        
        if success:
            logger.info(f"SUCCESS | {log_entry}")
        else:
            logger.warning(f"FAILURE | {log_entry}")
            
        return audit_id
