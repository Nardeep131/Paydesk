import os
import sys
import json
import logging

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mcp_server.database.mongo_client import MongoClientManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def seed_mongodb():
    manager = MongoClientManager()
    
    # Create indexes first
    manager.setup_indexes()

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    # 1. Seed Transactions
    txn_file = os.path.join(base_dir, 'data', 'mongodb', 'transactions.json')
    txn_inserted = 0
    txn_updated = 0 # Using upsert, PyMongo's UpdateResult has matched_count and upserted_id
    if os.path.exists(txn_file):
        with open(txn_file, 'r', encoding='utf-8') as f:
            transactions = json.load(f)
            for txn in transactions:
                if 'txn_id' in txn:
                    res = manager.transactions.update_one(
                        {"txn_id": txn["txn_id"]},
                        {"$set": txn},
                        upsert=True
                    )
                    if res.upserted_id is not None:
                        txn_inserted += 1
                    elif res.matched_count > 0:
                        txn_updated += 1

    # 2. Seed Support Tickets
    ticket_file = os.path.join(base_dir, 'data', 'mongodb', 'tickets.json')
    tkt_inserted = 0
    tkt_updated = 0
    if os.path.exists(ticket_file):
        with open(ticket_file, 'r', encoding='utf-8') as f:
            tickets = json.load(f)
            for ticket in tickets:
                if 'ticket_id' in ticket:
                    res = manager.tickets.update_one(
                        {"ticket_id": ticket["ticket_id"]},
                        {"$set": ticket},
                        upsert=True
                    )
                    if res.upserted_id is not None:
                        tkt_inserted += 1
                    elif res.matched_count > 0:
                        tkt_updated += 1

    # 3. Seed Disputes
    dispute_file = os.path.join(base_dir, 'data', 'mongodb', 'disputes.json')
    dsp_inserted = 0
    dsp_updated = 0
    if os.path.exists(dispute_file):
        with open(dispute_file, 'r', encoding='utf-8') as f:
            disputes = json.load(f)
            for dispute in disputes:
                if 'dispute_id' in dispute:
                    res = manager.disputes.update_one(
                        {"dispute_id": dispute["dispute_id"]},
                        {"$set": dispute},
                        upsert=True
                    )
                    if res.upserted_id is not None:
                        dsp_inserted += 1
                    elif res.matched_count > 0:
                        dsp_updated += 1

    logger.info(f"MongoDB Seed Summary:")
    logger.info(f"Transactions: {txn_inserted} inserted, {txn_updated} updated. Total expected: 360.")
    logger.info(f"Tickets: {tkt_inserted} inserted, {tkt_updated} updated. Total expected: 43.")
    logger.info(f"Disputes: {dsp_inserted} inserted, {dsp_updated} updated. Total expected: 24.")

    # Validate final counts
    txn_count = manager.transactions.count_documents({})
    tkt_count = manager.tickets.count_documents({})
    dsp_count = manager.disputes.count_documents({})
    
    logger.info(f"Total transactions in MongoDB: {txn_count}")
    logger.info(f"Total tickets in MongoDB: {tkt_count}")
    logger.info(f"Total disputes in MongoDB: {dsp_count}")

if __name__ == "__main__":
    logger.info("Seeding MongoDB...")
    try:
        from dotenv import load_dotenv
        load_dotenv()
        seed_mongodb()
        logger.info("MongoDB seeding complete.")
    except Exception as e:
        logger.error(f"Failed to seed MongoDB: {e}")
