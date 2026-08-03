import os
import sys
import json
import logging
from decimal import Decimal

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mcp_server.database.postgres_client import PostgresClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def seed_postgres():
    client = PostgresClient()
    
    create_table_sql = """
    CREATE TABLE IF NOT EXISTS ledger_entries (
        entry_id VARCHAR(50) PRIMARY KEY,
        merchant_id VARCHAR(50) NOT NULL,
        txn_id VARCHAR(50),
        settlement_id VARCHAR(50),
        account VARCHAR(50) NOT NULL,
        direction VARCHAR(10) NOT NULL CHECK (direction IN ('debit', 'credit')),
        amount DECIMAL(12,2) NOT NULL,
        currency VARCHAR(3) NOT NULL,
        posted_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
    );
    """
    
    # Also add useful indexes as requested
    create_indexes_sql = [
        "CREATE INDEX IF NOT EXISTS idx_ledger_merchant ON ledger_entries(merchant_id);",
        "CREATE INDEX IF NOT EXISTS idx_ledger_txn ON ledger_entries(txn_id);",
        "CREATE INDEX IF NOT EXISTS idx_ledger_settlement ON ledger_entries(settlement_id);",
        "CREATE INDEX IF NOT EXISTS idx_ledger_posted_at ON ledger_entries(posted_at);"
    ]

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ledger_file = os.path.join(base_dir, 'data', 'postgres', 'ledger.json')

    # Read data
    entries = []
    if os.path.exists(ledger_file):
        with open(ledger_file, 'r', encoding='utf-8') as f:
            entries = json.load(f)

    # We will build queries
    queries = [(create_table_sql, ())]
    for idx_sql in create_indexes_sql:
        queries.append((idx_sql, ()))

    inserted = 0
    skipped = 0
    debit_total = Decimal('0.0')
    credit_total = Decimal('0.0')

    insert_sql = """
        INSERT INTO ledger_entries (entry_id, merchant_id, txn_id, settlement_id, account, direction, amount, currency, posted_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (entry_id) DO NOTHING;
    """

    for e in entries:
        try:
            amt = Decimal(str(e.get('amount', 0)))
        except:
            amt = Decimal('0.0')
            
        params = (
            e.get('entry_id'),
            e.get('merchant_id'),
            e.get('txn_id'),
            e.get('settlement_id'),
            e.get('account'),
            e.get('direction'),
            amt,
            e.get('currency'),
            e.get('posted_at')
        )
        # We append each row as a query for the transaction block
        queries.append((insert_sql, params))

    # Execute all queries in a single transaction
    try:
        # Note: PostgresClient.execute_transaction does not return row counts per statement easily,
        # so we will compute totals in Python and verify via a SELECT after insertion.
        client.execute_transaction(queries)
        logger.info("Ledger schema, indexes, and UPSERTS executed successfully.")
        
        # Now let's calculate exact counts and totals via SQL to ensure integrity
        with client.get_connection() as conn:
            with conn.cursor() as cur:
                # Count
                cur.execute("SELECT COUNT(*) FROM ledger_entries")
                total_rows = cur.fetchone()['count']
                
                # Totals
                cur.execute("SELECT direction, SUM(amount) as total FROM ledger_entries GROUP BY direction")
                results = cur.fetchall()
                for r in results:
                    if r['direction'] == 'debit':
                        debit_total = r['total'] or Decimal('0.0')
                    elif r['direction'] == 'credit':
                        credit_total = r['total'] or Decimal('0.0')

        logger.info(f"PostgreSQL Seed Summary:")
        logger.info(f"Rows expected: 774, Rows in DB: {total_rows}")
        logger.info(f"Debit Total: {debit_total}")
        logger.info(f"Credit Total: {credit_total}")
        logger.info(f"Balanced Status: {'BALANCED' if debit_total == credit_total else 'UNBALANCED'}")
        
    except Exception as e:
        logger.error(f"Failed to seed PostgreSQL: {e}")

if __name__ == "__main__":
    logger.info("Seeding PostgreSQL...")
    try:
        from dotenv import load_dotenv
        load_dotenv()
        seed_postgres()
        logger.info("PostgreSQL seeding complete.")
    except Exception as e:
        logger.error(f"Failed to seed PostgreSQL: {e}")
