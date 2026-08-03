import pytest
from mcp_server.security.redaction import (
    redact_value,
    redact_dict,
    _mask_email,
    _mask_phone,
    _mask_customer_ref,
    _mask_account_or_card,
)

def test_mask_customer_ref():
    assert _mask_customer_ref("CUST-78451296") == "CUST-****1296"
    assert _mask_customer_ref("CUST-99353") == "CUST-****9353"
    assert _mask_customer_ref("1234567") == "***4567"

def test_mask_email():
    assert _mask_email("nardeep@example.com") == "n*****p@example.com"
    assert _mask_email("ab@domain.com") == "**@domain.com"
    assert _mask_email("invalid-email") == "[REDACTED]"

def test_mask_phone():
    assert _mask_phone("9876543210") == "******3210"
    assert _mask_phone("+1-800-555-0199") == "*******0199"

def test_mask_account_or_card():
    assert _mask_account_or_card("123456789012") == "********9012"
    assert _mask_account_or_card("4111111111111111") == "************1111"

def test_full_redaction_secrets():
    assert redact_value("password", "supersecret") == "[REDACTED]"
    assert redact_value("token", "bearer-xyz-123") == "[REDACTED]"
    assert redact_value("session_token", "abc") == "[REDACTED]"
    assert redact_value("api_key", "key-999") == "[REDACTED]"

def test_recursive_redact_dict():
    original = {
        "txn_id": "TXN-001",
        "merchant_id": "MER-1001",
        "customer_ref": "CUST-78451296",
        "contact": {
            "email": "user@example.com",
            "phone": "9876543210",
        },
        "tokens": ["secret_token_1", "secret_token_2"],
        "unrelated_field": "keep_unmodified",
    }

    redacted = redact_dict(original)

    # 1. Check original is NOT mutated
    assert original["customer_ref"] == "CUST-78451296"
    assert original["contact"]["email"] == "user@example.com"

    # 2. Check redacted values
    assert redacted["customer_ref"] == "CUST-****1296"
    assert redacted["contact"]["email"] == "u**r@example.com"
    assert redacted["contact"]["phone"] == "******3210"
    assert redacted["unrelated_field"] == "keep_unmodified"
    assert redacted["txn_id"] == "TXN-001"
