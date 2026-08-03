import os
import sys
import logging
from dotenv import load_dotenv

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp_server.database.redis_client import RedisClient
from mcp_server.database.mongo_client import MongoClientManager
from mcp_server.database.postgres_client import PostgresClient

from scripts.seed_redis import seed_redis
from scripts.seed_mongodb import seed_mongodb
from scripts.seed_postgres import seed_postgres
from scripts.validate_seed import validate_seeding

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

def test_connections():
    logger.info("Testing database connections...")
    
    redis_client = RedisClient()
    if not redis_client.ping():
        logger.error("Redis connection failed. Please ensure Redis is running.")
        sys.exit(1)
    logger.info("Redis connection OK.")

    mongo_manager = MongoClientManager()
    if not mongo_manager.ping():
        logger.error("MongoDB connection failed. Please ensure MongoDB is running.")
        sys.exit(1)
    logger.info("MongoDB connection OK.")

    pg_client = PostgresClient()
    if not pg_client.ping():
        logger.error("PostgreSQL connection failed. Please ensure PostgreSQL is running.")
        sys.exit(1)
    logger.info("PostgreSQL connection OK.")

def seed_all():
    load_dotenv()
    test_connections()

    logger.info("--- Starting Database Seeding ---")
    
    logger.info("[1/3] Running Redis seed...")
    try:
        seed_redis()
    except Exception as e:
        logger.error(f"Redis seeding failed: {e}")
        sys.exit(1)

    logger.info("[2/3] Running MongoDB seed...")
    try:
        seed_mongodb()
    except Exception as e:
        logger.error(f"MongoDB seeding failed: {e}")
        sys.exit(1)

    logger.info("[3/3] Running PostgreSQL seed...")
    try:
        seed_postgres()
    except Exception as e:
        logger.error(f"PostgreSQL seeding failed: {e}")
        sys.exit(1)

    logger.info("--- Seeding Completed ---")
    logger.info("Running Seed Validation...")
    
    try:
        results = validate_seeding()
        
        print("\n=== FINAL SEEDING SUMMARY ===")
        print("Redis:")
        print(f"{results['redis']['merchants']} merchants")
        print(f"{results['redis']['admins']} admins")
        print("\nMongoDB:")
        print(f"{results['mongodb']['transactions']} transactions")
        print(f"{results['mongodb']['tickets']} tickets")
        print(f"{results['mongodb']['disputes']} disputes")
        print("\nPostgreSQL:")
        print(f"{results['postgres']['ledger_rows']} ledger rows")
        print(f"{results['postgres']['debit_total']} debit total")
        print(f"{results['postgres']['credit_total']} credit total")
        print(f"{'balanced' if results['postgres']['balanced'] else 'unbalanced'} status")
        print("\nOverall:")
        if results['success']:
            print("success")
        else:
            print("failure")
            print("Errors by database:")
            for db, errs in results['errors'].items():
                if errs:
                    for err in errs:
                        print(f"  {db}: {err}")
            sys.exit(1)
            
    except Exception as e:
        logger.error(f"Validation step failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    seed_all()
