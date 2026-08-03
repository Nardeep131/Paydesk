import os
import sys
import json
import logging

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mcp_server.database.redis_client import RedisClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def seed_redis():
    client = RedisClient().client
    
    # Paths to datasets
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    merchants_file = os.path.join(base_dir, 'data', 'redis', 'merchants.json')
    admins_file = os.path.join(base_dir, 'data', 'redis', 'admins.json')
    
    # 1. Seed Merchants
    merchants_inserted = 0
    merchants_skipped = 0
    if os.path.exists(merchants_file):
        with open(merchants_file, 'r', encoding='utf-8') as f:
            merchants = json.load(f)
            for m in merchants:
                merchant_id = m.get('merchant_id')
                if merchant_id:
                    key = f"merchant:{merchant_id}"
                    # Check existence for idempotent writes
                    if not client.exists(key):
                        client.set(key, json.dumps(m))
                        merchants_inserted += 1
                        
                        # Also seed scope for merchant
                        scope_key = f"scope:{merchant_id}"
                        if not client.exists(scope_key):
                            client.set(scope_key, json.dumps([merchant_id]))
                    else:
                        merchants_skipped += 1
                        
    # 2. Seed Admins
    admins_inserted = 0
    admins_skipped = 0
    if os.path.exists(admins_file):
        with open(admins_file, 'r', encoding='utf-8') as f:
            admins = json.load(f)
            for a in admins:
                # Based on dataset schema, admins have 'user_id'
                admin_id = a.get('user_id')
                if admin_id:
                    key = f"admin:{admin_id}"
                    if not client.exists(key):
                        # Filter out or hash password if exists, though dataset schema didn't show password
                        a_copy = {k: v for k, v in a.items() if 'password' not in k.lower()}
                        client.set(key, json.dumps(a_copy))
                        admins_inserted += 1
                        
                        # Seed scope for admin
                        scope_key = f"scope:{admin_id}"
                        if not client.exists(scope_key):
                            client.set(scope_key, json.dumps(["*"] if a_copy.get('can_view_all_merchants') else a_copy.get('scopes', [])))
                    else:
                        admins_skipped += 1

    logger.info(f"Redis Seed Summary:")
    logger.info(f"Merchants: {merchants_inserted} inserted, {merchants_skipped} skipped. Total expected: 20.")
    logger.info(f"Admins: {admins_inserted} inserted, {admins_skipped} skipped. Total expected: 5.")
    
    # Validate final counts
    merchants_count = len(client.keys("merchant:*"))
    admins_count = len(client.keys("admin:*"))
    logger.info(f"Total merchants in Redis: {merchants_count}")
    logger.info(f"Total admins in Redis: {admins_count}")

if __name__ == "__main__":
    logger.info("Seeding Redis...")
    try:
        # Load environment variables if not loaded
        from dotenv import load_dotenv
        load_dotenv()
        seed_redis()
        logger.info("Redis seeding complete.")
    except Exception as e:
        logger.error(f"Failed to seed Redis: {e}")
