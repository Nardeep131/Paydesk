import os
from dotenv import load_dotenv
import redis
from pymongo import MongoClient
import psycopg

# Load environment variables from .env file
load_dotenv()

def test_redis():
    try:
        r = redis.Redis(
            host=os.getenv('REDIS_HOST', 'localhost'),
            port=int(os.getenv('REDIS_PORT', 6379)),
            db=int(os.getenv('REDIS_DB', 0)),
            decode_responses=True
        )
        r.ping()
        print("✅ Redis: Successfully connected")
    except Exception as e:
        print(f"❌ Redis Connection Failed: {e}")

def test_mongodb():
    try:
        uri = os.getenv('MONGODB_URI', 'mongodb://localhost:27017')
        client = MongoClient(uri, serverSelectionTimeoutMS=2000)
        # Force a call to verify connection
        client.server_info()
        print("✅ MongoDB: Successfully connected")
    except Exception as e:
        print(f"❌ MongoDB Connection Failed: {e}")

def test_postgres():
    try:
        conn = psycopg.connect(
            host=os.getenv('POSTGRES_HOST', 'localhost'),
            port=int(os.getenv('POSTGRES_PORT', 5432)),
            dbname=os.getenv('POSTGRES_DATABASE', 'paydesk'),
            user=os.getenv('POSTGRES_USER', 'paydesk_user'),
            password=os.getenv('POSTGRES_PASSWORD', 'paydesk_password')
        )
        conn.close()
        print("✅ PostgreSQL: Successfully connected")
    except Exception as e:
        print(f"❌ PostgreSQL Connection Failed: {e}")

if __name__ == "__main__":
    print("Testing Database Connections...")
    print("-" * 30)
    test_redis()
    test_mongodb()
    test_postgres()
    print("-" * 30)
