import os
import sys

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mcp_server.database.redis_client import RedisClient
from mcp_server.database.mongo_client import MongoClientManager
from mcp_server.database.postgres_client import PostgresClient

def validate_seeding():
    results = {
        'redis': {},
        'mongodb': {},
        'postgres': {},
        'errors': {'redis': [], 'mongodb': [], 'postgres': []},
        'success': True
    }

    # 1. Validate Redis
    try:
        redis_client = RedisClient().client
        merchant_keys = redis_client.keys("merchant:*")
        admin_keys = redis_client.keys("admin:*")
        
        results['redis']['merchants'] = len(merchant_keys)
        results['redis']['admins'] = len(admin_keys)

        if len(merchant_keys) != 20:
            results['errors']['redis'].append(f"Expected 20 merchants, found {len(merchant_keys)}")
        if len(admin_keys) != 5:
            results['errors']['redis'].append(f"Expected 5 admins, found {len(admin_keys)}")
    except Exception as e:
        results['errors']['redis'].append(str(e))

    # 2. Validate MongoDB
    try:
        mongo_manager = MongoClientManager()
        txn_count = mongo_manager.transactions.count_documents({})
        tkt_count = mongo_manager.tickets.count_documents({})
        dsp_count = mongo_manager.disputes.count_documents({})

        results['mongodb']['transactions'] = txn_count
        results['mongodb']['tickets'] = tkt_count
        results['mongodb']['disputes'] = dsp_count

        if txn_count != 360:
            results['errors']['mongodb'].append(f"Expected 360 transactions, found {txn_count}")
        if tkt_count != 43:
            results['errors']['mongodb'].append(f"Expected 43 tickets, found {tkt_count}")
        if dsp_count != 24:
            results['errors']['mongodb'].append(f"Expected 24 disputes, found {dsp_count}")
            
        # Verify indexes exist
        txn_indexes = mongo_manager.transactions.index_information()
        if not any('txn_id' in idx for idx in txn_indexes):
            results['errors']['mongodb'].append("txn_id index missing on transactions")

    except Exception as e:
        results['errors']['mongodb'].append(str(e))

    # 3. Validate PostgreSQL
    try:
        pg_client = PostgresClient()
        with pg_client.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) as count FROM ledger_entries")
                ledger_count = cur.fetchone()['count']
                
                cur.execute("""
                    SELECT 
                        SUM(CASE WHEN direction = 'debit' THEN amount ELSE 0 END) as total_debits,
                        SUM(CASE WHEN direction = 'credit' THEN amount ELSE 0 END) as total_credits
                    FROM ledger_entries
                """)
                totals = cur.fetchone()
                debits = totals['total_debits'] or 0
                credits = totals['total_credits'] or 0
                
                results['postgres']['ledger_rows'] = ledger_count
                results['postgres']['debit_total'] = float(debits)
                results['postgres']['credit_total'] = float(credits)
                results['postgres']['balanced'] = (debits == credits)

                if ledger_count != 774:
                    results['errors']['postgres'].append(f"Expected 774 ledger rows, found {ledger_count}")
                if debits != credits:
                    results['errors']['postgres'].append(f"Ledger is unbalanced! Debits ({debits}) != Credits ({credits})")

    except Exception as e:
        results['errors']['postgres'].append(str(e))

    # Determine overall success
    results['success'] = all(len(errs) == 0 for errs in results['errors'].values())

    return results

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    res = validate_seeding()
    if res['success']:
        print("Validation successful!")
    else:
        print("Validation failed:", res['errors'])
        sys.exit(1)
