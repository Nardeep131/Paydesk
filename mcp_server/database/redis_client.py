import redis
import json
from mcp_server.config import settings

class RedisClient:
    _pool = None
    
    @classmethod
    def get_pool(cls):
        if cls._pool is None:
            cls._pool = redis.ConnectionPool(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=True
            )
        return cls._pool

    def __init__(self):
        self.client = redis.Redis(connection_pool=self.get_pool())
        
    def ping(self) -> bool:
        try:
            return self.client.ping()
        except redis.RedisError:
            return False

    def get_merchant_profile(self, merchant_id: str) -> dict:
        data = self.client.get(f"merchant:{merchant_id}")
        return json.loads(data) if data else None

    def get_admin_profile(self, admin_id: str) -> dict:
        data = self.client.get(f"admin:{admin_id}")
        return json.loads(data) if data else None

    def validate_session(self, session_id: str) -> dict:
        data = self.client.get(f"session:{session_id}")
        return json.loads(data) if data else None

    def get_caller_scope(self, caller_id: str) -> list:
        data = self.client.get(f"scope:{caller_id}")
        return json.loads(data) if data else []

    def save_conversation_memory(self, session_id: str, memory_data: dict):
        self.client.set(f"memory:{session_id}", json.dumps(memory_data), ex=3600) # Expire in 1hr

    def get_conversation_memory(self, session_id: str) -> dict:
        data = self.client.get(f"memory:{session_id}")
        return json.loads(data) if data else None
