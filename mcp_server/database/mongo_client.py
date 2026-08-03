from pymongo import MongoClient, ASCENDING, DESCENDING
from mcp_server.config import settings
import logging

logger = logging.getLogger(__name__)

class MongoClientManager:
    _client = None

    @classmethod
    def get_client(cls):
        if cls._client is None:
            cls._client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
        return cls._client

    def __init__(self):
        self.client = self.get_client()
        self.db = self.client[settings.MONGODB_DATABASE]
        self.transactions = self.db.transactions
        self.tickets = self.db.tickets
        self.disputes = self.db.disputes

    def ping(self) -> bool:
        try:
            self.client.admin.command('ping')
            return True
        except Exception:
            return False

    def setup_indexes(self):
        """Creates indexes for efficient operational lookups."""
        try:
            self.transactions.create_index([("merchant_id", ASCENDING)])
            self.transactions.create_index([("txn_id", ASCENDING)], unique=True)
            self.transactions.create_index([("status", ASCENDING)])
            self.transactions.create_index([("created_at", DESCENDING)])
            self.transactions.create_index([("updated_at", DESCENDING)])

            self.tickets.create_index([("merchant_id", ASCENDING)])
            self.tickets.create_index([("ticket_id", ASCENDING)], unique=True)
            self.tickets.create_index([("status", ASCENDING)])
            self.tickets.create_index([("created_at", DESCENDING)])
            self.tickets.create_index([("updated_at", DESCENDING)])

            self.disputes.create_index([("merchant_id", ASCENDING)])
            self.disputes.create_index([("dispute_id", ASCENDING)], unique=True)
            self.disputes.create_index([("status", ASCENDING)])
            self.disputes.create_index([("created_at", DESCENDING)])
            self.disputes.create_index([("updated_at", DESCENDING)])
            logger.info("MongoDB indexes created successfully.")
        except Exception as e:
            logger.error(f"Error creating MongoDB indexes: {e}")

    # Helper wrapper to limit results
    def limit_results(self, cursor):
        return list(cursor.limit(settings.MAX_TOOL_RESULTS))
