import os
from dotenv import load_dotenv

# Load variables from .env
load_dotenv()

class Config:
    MONGODB_URI = os.getenv('MONGODB_URI', 'mongodb://localhost:27017')
    MONGODB_DATABASE = os.getenv('MONGODB_DATABASE', 'paydesk')

    REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
    REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
    REDIS_DB = int(os.getenv('REDIS_DB', 0))

    POSTGRES_HOST = os.getenv('POSTGRES_HOST', 'localhost')
    POSTGRES_PORT = int(os.getenv('POSTGRES_PORT', 5432))
    POSTGRES_DATABASE = os.getenv('POSTGRES_DATABASE', 'paydesk')
    POSTGRES_USER = os.getenv('POSTGRES_USER', 'paydesk_user')
    POSTGRES_PASSWORD = os.getenv('POSTGRES_PASSWORD', 'paydesk_password')

    MAX_TOOL_RESULTS = int(os.getenv('MAX_TOOL_RESULTS', 20))
    APP_LOG_LEVEL = os.getenv('APP_LOG_LEVEL', 'INFO')

    # --- Tier 4: Caching ---
    CACHE_ENABLED = os.getenv('CACHE_ENABLED', 'true').lower() == 'true'
    CACHE_MERCHANT_SUMMARY_TTL = int(os.getenv('CACHE_MERCHANT_SUMMARY_TTL', 60))
    CACHE_TRANSACTION_STATUS_TTL = int(os.getenv('CACHE_TRANSACTION_STATUS_TTL', 30))
    CACHE_SETTLEMENT_INTEGRITY_TTL = int(os.getenv('CACHE_SETTLEMENT_INTEGRITY_TTL', 120))
    CACHE_MERCHANT_PROFILE_TTL = int(os.getenv('CACHE_MERCHANT_PROFILE_TTL', 300))
    CACHE_LOCK_TTL = int(os.getenv('CACHE_LOCK_TTL', 10))

    # --- Tier 4: Conversation Memory ---
    CONVERSATION_MEMORY_TTL = int(os.getenv('CONVERSATION_MEMORY_TTL', 1800))

    # --- Tier 4: Security ---
    PII_REDACTION_ENABLED = os.getenv('PII_REDACTION_ENABLED', 'true').lower() == 'true'
    ANOMALY_DETECTION_ENABLED = os.getenv('ANOMALY_DETECTION_ENABLED', 'false').lower() == 'true'

settings = Config()
