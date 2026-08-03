from pydantic import BaseModel, Field
from typing import Optional, List, Any
from datetime import datetime

class BaseResponse(BaseModel):
    success: bool
    message: str
    caller_id: Optional[str] = None
    merchant_id: Optional[str] = None
    requested_action: str
    data: Optional[Any] = None
    source_summary: dict = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)
    audit_id: Optional[str] = None

class CallerContext(BaseModel):
    caller_id: str = Field(description="The ID of the caller (merchant or admin)")
    session_id: Optional[str] = Field(default=None, description="The session ID if applicable")
    merchant_id: str = Field(description="The merchant ID the caller is attempting to access")

class TransactionDocument(BaseModel):
    txn_id: str
    merchant_id: str
    amount: float
    currency: str
    status: str
    created_at: datetime
    updated_at: datetime

class LedgerEntry(BaseModel):
    entry_id: int
    merchant_id: str
    txn_id: Optional[str]
    settlement_id: Optional[str]
    account_code: str
    entry_type: str
    amount: float
    currency: str
    created_at: datetime
