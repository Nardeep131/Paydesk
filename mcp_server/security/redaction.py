"""
mcp_server/security/redaction.py

Centralized, recursive PII redaction applied to all tool responses
before they leave the MCP server.

Rules:
- customer_ref  : CUST-78451296 → CUST-****1296
- email         : user@ex.com → u***r@ex.com
- phone         : 9876543210 → ******3210
- account_number / card_number / bank_account: last 4 visible, rest masked
- token / session_token / password / secret: [REDACTED]
- address / government_id: [REDACTED]

Redaction is applied to a copy — original database objects are never mutated.
Redaction is recursive: works inside dicts, lists, and nested structures.
"""

import copy
import re
import logging
import os

logger = logging.getLogger(__name__)

PII_REDACTION_ENABLED = os.getenv("PII_REDACTION_ENABLED", "true").lower() == "true"

# Fields that are fully redacted (no visible characters returned)
_FULL_REDACT_FIELDS = {
    "password", "secret", "token", "session_token", "api_key",
    "api_secret", "private_key", "credential", "bank_account",
    "account_number", "card_number", "government_id", "address",
}

# Fields that are partially masked
_PARTIAL_REDACT_FIELDS = {
    "customer_ref", "email", "phone", "customer_email",
    "customer_phone", "contact_email", "contact_phone",
}


def _mask_customer_ref(value: str) -> str:
    """CUST-78451296 → CUST-****1296"""
    match = re.match(r"^([A-Z]+-)\d+(\d{4})$", value)
    if match:
        return f"{match.group(1)}****{match.group(2)}"
    # Generic: show last 4
    if len(value) > 4:
        return ("*" * (len(value) - 4)) + value[-4:]
    return "****"


def _mask_email(value: str) -> str:
    """nardeep@example.com → n*****p@example.com"""
    parts = value.split("@")
    if len(parts) != 2:
        return "[REDACTED]"
    local, domain = parts
    if len(local) <= 2:
        return f"{'*' * len(local)}@{domain}"
    return f"{local[0]}{'*' * (len(local) - 2)}{local[-1]}@{domain}"


def _mask_phone(value: str) -> str:
    """9876543210 → ******3210"""
    digits = re.sub(r"\D", "", str(value))
    if len(digits) >= 4:
        return ("*" * (len(digits) - 4)) + digits[-4:]
    return "****"


def _mask_account_or_card(value: str) -> str:
    """123456789012 → ********9012"""
    s = str(value).replace(" ", "")
    if len(s) > 4:
        return ("*" * (len(s) - 4)) + s[-4:]
    return "****"


def redact_value(field_name: str, value) -> object:
    """
    Returns a redacted version of value based on field_name.
    Handles None gracefully. Does not mutate the original.
    """
    if value is None:
        return value

    field_lower = field_name.lower()

    if field_lower in _FULL_REDACT_FIELDS:
        return "[REDACTED]"

    if field_lower in _PARTIAL_REDACT_FIELDS:
        s = str(value)
        if "email" in field_lower:
            return _mask_email(s)
        if "phone" in field_lower:
            return _mask_phone(s)
        if field_lower == "customer_ref":
            return _mask_customer_ref(s)
        # Fallback partial mask
        return _mask_customer_ref(s)

    # Substring checks for account/card fields not in exact set
    if any(kw in field_lower for kw in ["account", "card", "iban", "bank"]):
        return _mask_account_or_card(str(value))

    return value  # Not a PII field — return unchanged


def redact_dict(data: object) -> object:
    """
    Recursively applies PII redaction to a copy of `data`.
    Works on dicts, lists, and nested combinations.
    Original `data` is never mutated.
    """
    if not PII_REDACTION_ENABLED:
        return data

    data_copy = copy.deepcopy(data)
    return _redact_recursive(data_copy)


def _redact_recursive(obj):
    if isinstance(obj, dict):
        return {k: redact_value(k, _redact_recursive(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_recursive(item) for item in obj]
    return obj
