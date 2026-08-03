import psycopg
from psycopg.rows import dict_row
from contextlib import contextmanager
from mcp_server.config import settings
import logging

logger = logging.getLogger(__name__)

class PostgresClient:
    def __init__(self):
        self.conn_string = (
            f"host={settings.POSTGRES_HOST} "
            f"port={settings.POSTGRES_PORT} "
            f"dbname={settings.POSTGRES_DATABASE} "
            f"user={settings.POSTGRES_USER} "
            f"password={settings.POSTGRES_PASSWORD}"
        )

    @contextmanager
    def get_connection(self):
        """Context manager to yield a psycopg connection safely."""
        conn = None
        try:
            conn = psycopg.connect(self.conn_string, row_factory=dict_row)
            yield conn
        except psycopg.Error as e:
            logger.error(f"PostgreSQL connection error: {e}")
            raise
        finally:
            if conn:
                conn.close()

    def ping(self) -> bool:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    return True
        except Exception:
            return False

    def execute_query(self, query: str, params: tuple = None) -> list:
        """Executes a parameterized SQL query and returns the fetched rows."""
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, params or ())
                # Return limited results for safety, though query should ideally use LIMIT
                results = cur.fetchall()
                return results[:settings.MAX_TOOL_RESULTS]

    def execute_transaction(self, queries: list[tuple[str, tuple]]):
        """Executes multiple queries within a single ACID transaction."""
        with self.get_connection() as conn:
            try:
                with conn.cursor() as cur:
                    for query, params in queries:
                        cur.execute(query, params or ())
                conn.commit()
            except Exception as e:
                conn.rollback()
                logger.error(f"Transaction failed and rolled back: {e}")
                raise
