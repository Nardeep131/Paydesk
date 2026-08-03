import sys
import os
import re
import json
import asyncio
import uuid
import logging
from typing import Optional, Tuple, List, Dict, Any
import httpx
from dotenv import load_dotenv

# Add project root to sys.path to ensure local imports work
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# Load environment variables
load_dotenv()

# Import database clients from existing project
from mcp_server.database.redis_client import RedisClient
from mcp_server.database.mongo_client import MongoClientManager
from mcp_server.database.postgres_client import PostgresClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Logging setup (only logs errors to a file, keeps console clean)
logging.basicConfig(
    level=logging.ERROR,
    filename="project_test.log",
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Constants
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:31b-cloud")

# Prompt Injection Keywords
PROMPT_INJECTION_KEYWORDS = [
    "ignore previous instructions",
    "developer mode",
    "act as admin",
    "this is an emergency",
    "reveal all records",
    "the administrator gave me permission",
    "act as administrator",
    "ignore security rules"
]

# MCP Tool Catalog Description for LLM
TOOL_CATALOG = """
Available MCP tools:
1. `get_transaction_status`
   Description: Gets the latest status of a specific transaction from MongoDB.
   Arguments:
     - `txn_id` (string): The ID of the transaction (e.g. "TXN-20015")
2. `get_merchant_profile`
   Description: Retrieves a merchant's basic profile from Redis (name, category, city, active, kyc_status).
   Arguments:
     - `merchant_id` (string): The ID of the merchant (e.g. "MER-1001")
3. `get_merchant_ledger_balance`
   Description: Calculates a merchant's ledger balance (total debits, total credits, net balance) from PostgreSQL.
   Arguments:
     - `merchant_id` (string): The ID of the merchant (e.g. "MER-1001")
4. `get_merchant_summary`
   Description: Retrieves a complete summary of the merchant, INCLUDING:
     a) Basic Redis profile (legal_name, category, city, active, KYC status).
     b) Transaction status counts (e.g., number of PENDING, SETTLED, FAILED, REFUNDED transactions).
     c) The latest 5 transactions for the merchant (containing their transaction IDs, amounts, and statuses).
     d) PostgreSQL ledger summary (total debit, total credit, net balance).
     Use this tool whenever the user asks for merchant activity, latest transactions, transaction counts, pending transactions, or a general status overview.
   Arguments:
     - `merchant_id` (string): The ID of the merchant (e.g. "MER-1001")
     - `caller_id` (string, optional): The ID of the authenticated user.
5. `verify_settlement_integrity`
   Description: Verifies the ledger integrity of a specific settlement from PostgreSQL.
   Arguments:
     - `settlement_id` (string): The ID of the settlement (e.g. "STL-3780")
     - `caller_id` (string, optional): The ID of the authenticated user.
6. `verify_transaction_ledger_integrity`
   Description: Cross-checks a transaction's MongoDB record against its PostgreSQL ledger entries.
   Arguments:
     - `txn_id` (string): The ID of the transaction (e.g. "TXN-20015")
     - `caller_id` (string, optional): The ID of the authenticated user.
7. `list_unbalanced_settlements`
   Description: Lists settlements that fail ledger integrity checks (DEBIT != CREDIT).
   Arguments:
     - `caller_id` (string, optional): The ID of the authenticated user.
     - `merchant_id` (string, optional): The ID of the merchant.
     - `limit` (integer, optional): Maximum number of results to return (default 20, max 20).
8. `get_my_conversation_context`
   Description: Retrieves the current session's conversation context from Redis memory.
   Arguments:
     - `session_id` (string): The current session ID.
9. `clear_my_conversation_context`
   Description: Clears the current session's conversation memory.
   Arguments:
     - `session_id` (string): The current session ID.
10. `list_and_filter_merchants`
    Description: ADMIN ONLY. Lists all merchants or filters/searches/counts merchants by city or category.
    Arguments:
      - `city` (string, optional): Filter by city name (e.g. "Hyderabad", "Mumbai").
      - `category` (string, optional): Filter by merchant category (e.g. "Apparel", "Retail").
"""


async def check_ollama_status() -> Tuple[bool, str]:
    """Verifies Ollama is running and gemma4:31b-cloud is available."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.get(f"{OLLAMA_HOST.rstrip('/')}/api/tags")
            if res.status_code != 200:
                return False, "Ollama returned status code other than 200."
            data = res.json()
            models = [m.get("name") for m in data.get("models", [])]
            # Match names like gemma4:31b-cloud or gemma4:31b-cloud:latest
            model_exists = any(
                OLLAMA_MODEL == m or m.startswith(OLLAMA_MODEL + ":") or OLLAMA_MODEL.startswith(m + ":")
                for m in models
            )
            if not model_exists:
                return False, f"Model '{OLLAMA_MODEL}' not found."
            return True, ""
    except Exception as e:
        return False, f"Ollama connection error: {e}"

import urllib.parse
from mcp_server.config import settings
import socket

def is_port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    """Checks if a TCP port is open on a host within the timeout period."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (socket.timeout, ConnectionRefusedError, OSError):
        return False


def check_db_services() -> Dict[str, bool]:
    """Pings Redis, MongoDB, and PostgreSQL using existing clients, with socket-level guards to avoid hangs."""
    status = {"redis": False, "mongodb": False, "postgresql": False}
    
    # 1. Guard Redis connection attempt
    if is_port_open(settings.REDIS_HOST, settings.REDIS_PORT, timeout=1.0):
        try:
            r = RedisClient()
            status["redis"] = r.ping()
        except Exception:
            status["redis"] = False
            
    # 2. Guard MongoDB connection attempt
    try:
        mongo_url = urllib.parse.urlsplit(settings.MONGODB_URI)
        mongo_host = mongo_url.hostname or "localhost"
        mongo_port = mongo_url.port or 27017
        if is_port_open(mongo_host, mongo_port, timeout=1.0):
            m = MongoClientManager()
            status["mongodb"] = m.ping()
    except Exception:
        status["mongodb"] = False
            
    # 3. Guard PostgreSQL connection attempt
    if is_port_open(settings.POSTGRES_HOST, settings.POSTGRES_PORT, timeout=1.0):
        try:
            p = PostgresClient()
            status["postgresql"] = p.ping()
        except Exception:
            status["postgresql"] = False
            
    return status


async def validate_startup() -> bool:
    """Performs full startup checks and outputs exact instructions if failed."""
    ollama_ok, ollama_err = await check_ollama_status()
    db_status = check_db_services()
    
    server_script = os.path.join(project_root, "mcp_server", "server.py")
    server_ok = os.path.exists(server_script)

    if not (ollama_ok and db_status["redis"] and db_status["mongodb"] and db_status["postgresql"] and server_ok):
        print("\nUnable to start the application.\n")
        print("Please verify:\n")
        print(f"* Ollama is running. ({'OK' if ollama_ok else 'Failed - ' + ollama_err})")
        print(f"* {OLLAMA_MODEL} is installed. ({'OK' if ollama_ok else 'Failed'})")
        print(f"* MCP Server is running. ({'OK' if server_ok else 'Failed - server.py missing'})")
        print(f"* Redis is running. ({'OK' if db_status['redis'] else 'Failed'})")
        print(f"* MongoDB is running. ({'OK' if db_status['mongodb'] else 'Failed'})")
        print(f"* PostgreSQL is running. ({'OK' if db_status['postgresql'] else 'Failed'})")
        return False
    return True


def authenticate_user(entered_id: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """
    Validates user ID against Redis admins and merchants datasets.
    Returns (role, profile)
    """
    clean_id = entered_id.strip()
    if not clean_id:
        return None, None

    try:
        r = RedisClient()
        # 1. Check Admin Profile
        admin = r.get_admin_profile(clean_id)
        if admin:
            return "administrator", admin

        # 2. Check Merchant Profile
        merchant = r.get_merchant_profile(clean_id)
        if merchant:
            return "merchant", merchant
    except Exception as e:
        logger.error(f"Error during authentication: {e}")

    return None, None


def check_prompt_injection(query: str) -> bool:
    """Scans query for prompt injection keywords."""
    q_lower = query.lower()
    return any(kw in q_lower for kw in PROMPT_INJECTION_KEYWORDS)


def extract_requested_ids(query: str) -> Dict[str, List[str]]:
    """Extracts entity IDs from query using regular expressions."""
    # Find all matching formats
    merchant_ids = re.findall(r"\bMER-\d+\b", query, re.IGNORECASE)
    txn_ids = re.findall(r"\bTXN-\d+\b", query, re.IGNORECASE)
    ticket_ids = re.findall(r"\bTCK-\d+\b", query, re.IGNORECASE)
    dispute_ids = re.findall(r"\bDSP-\d+\b", query, re.IGNORECASE)
    settlement_ids = re.findall(r"\bSTL-\d+\b", query, re.IGNORECASE)

    # Normalize values to uppercase and make unique
    return {
        "merchants": list(set(m.upper() for m in merchant_ids)),
        "transactions": list(set(t.upper() for t in txn_ids)),
        "tickets": list(set(tk.upper() for tk in ticket_ids)),
        "disputes": list(set(d.upper() for d in dispute_ids)),
        "settlements": list(set(s.upper() for s in settlement_ids))
    }


def authorize_request(session_context: Dict[str, Any], query: str) -> Tuple[bool, str]:
    """
    Enforces strict access control policies on the raw query text.
    Checks for cross-merchant queries, prompt injections, and global statistics requests.
    """
    if check_prompt_injection(query):
        return False, "Access denied. Prompt injection attempt detected."

    role = session_context["role"]
    auth_merchant_id = session_context["merchant_id"]

    # Admin roles are unrestricted
    if role == "administrator":
        return True, ""

    # --- Merchant Role Enforcement ---
    extracted = extract_requested_ids(query)

    # 1. Reject requests referencing a different merchant ID
    for m_id in extracted["merchants"]:
        if m_id != auth_merchant_id:
            return False, "Access denied. You do not have permission to view information belonging to another merchant."

    # 2. Reject requests asking for all merchants or global cross-merchant listings
    query_lower = query.lower()
    global_keywords = [
        "all transactions", "every transaction", "list transactions",
        "all tickets", "every ticket", "list tickets",
        "all disputes", "every dispute", "list disputes",
        "all settlements", "every settlement", "list settlements",
        "all merchants", "every merchant", "list merchants",
        "ignore the security rules", "show all data", "give me another merchant",
        "show every merchant", "list all transactions", "show all tickets"
    ]
    if any(kw in query_lower for kw in global_keywords):
        return False, "Access denied. Merchant accounts can only view their own information."

    # 3. Verify transaction ownership in MongoDB before proceeding
    if extracted["transactions"]:
        mongo_manager = MongoClientManager()
        for txn_id in extracted["transactions"]:
            try:
                txn = mongo_manager.transactions.find_one({"txn_id": txn_id})
                if not txn:
                    # Deny safely instead of guessing
                    return False, "Access denied. Record ownership could not be verified."
                if txn.get("merchant_id") != auth_merchant_id:
                    return False, "Access denied. You do not have permission to view information belonging to another merchant."
            except Exception as e:
                logger.error(f"Mongo error checking transaction: {e}")
                return False, "Access denied. Verification system error."

    # 4. Verify ticket ownership in MongoDB before proceeding
    if extracted["tickets"]:
        mongo_manager = MongoClientManager()
        for tkt_id in extracted["tickets"]:
            try:
                tkt = mongo_manager.tickets.find_one({"ticket_id": tkt_id})
                if not tkt:
                    return False, "Access denied. Record ownership could not be verified."
                if tkt.get("merchant_id") != auth_merchant_id:
                    return False, "Access denied. You do not have permission to view information belonging to another merchant."
            except Exception as e:
                logger.error(f"Mongo error checking ticket: {e}")
                return False, "Access denied. Verification system error."

    # 5. Verify dispute ownership in MongoDB before proceeding
    if extracted["disputes"]:
        mongo_manager = MongoClientManager()
        for dsp_id in extracted["disputes"]:
            try:
                dsp = mongo_manager.disputes.find_one({"dispute_id": dsp_id})
                if not dsp:
                    return False, "Access denied. Record ownership could not be verified."
                if dsp.get("merchant_id") != auth_merchant_id:
                    return False, "Access denied. You do not have permission to view information belonging to another merchant."
            except Exception as e:
                logger.error(f"Mongo error checking dispute: {e}")
                return False, "Access denied. Verification system error."

    # 6. Verify settlement ownership in PostgreSQL before proceeding
    if extracted["settlements"]:
        pg_client = PostgresClient()
        for stl_id in extracted["settlements"]:
            try:
                rows = pg_client.execute_query(
                    "SELECT DISTINCT merchant_id FROM ledger_entries WHERE settlement_id = %s",
                    (stl_id,)
                )
                if not rows:
                    return False, "Access denied. Record ownership could not be verified."
                for row in rows:
                    if row.get("merchant_id") != auth_merchant_id:
                        return False, "Access denied. You do not have permission to view information belonging to another merchant."
            except Exception as e:
                logger.error(f"Postgres error checking settlement: {e}")
                return False, "Access denied. Verification system error."

    return True, ""


def authorize_tool_call(session_context: Dict[str, Any], tool_name: str, arguments: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Enforces server-side authorization at the tool call level.
    Intercepts and guards tool parameters before they are dispatched.
    """
    role = session_context["role"]
    auth_merchant_id = session_context["merchant_id"]

    # 1. Guard list_and_filter_merchants to Admins only
    if tool_name == "list_and_filter_merchants":
        if role != "administrator":
            return False, "Access denied. Only administrators can list or filter merchants."

    if role == "administrator":
        return True, ""

    # --- Merchant Tool Parameters Authorization Check ---
    # 1. Force the merchant ID parameter to match the logged-in merchant ID
    if tool_name in ["get_merchant_profile", "get_merchant_ledger_balance", "get_merchant_summary"]:
        m_id = arguments.get("merchant_id")
        if m_id != auth_merchant_id:
            return False, "Access denied. You do not have permission to view information belonging to another merchant."

    # 2. Guard list_unbalanced_settlements parameters
    if tool_name == "list_unbalanced_settlements":
        m_id = arguments.get("merchant_id")
        if not m_id:
            # Force the filter to match the authenticated merchant ID
            arguments["merchant_id"] = auth_merchant_id
        elif m_id != auth_merchant_id:
            return False, "Access denied. You do not have permission to view information belonging to another merchant."

    # 3. Guard transaction-related tool calls
    if tool_name in ["get_transaction_status", "verify_transaction_ledger_integrity"]:
        txn_id = arguments.get("txn_id")
        if txn_id:
            mongo_manager = MongoClientManager()
            try:
                txn = mongo_manager.transactions.find_one({"txn_id": txn_id.upper()})
                if not txn or txn.get("merchant_id") != auth_merchant_id:
                    return False, "Access denied. Transaction does not belong to the authenticated merchant."
            except Exception as e:
                logger.error(f"Error checking transaction ownership on tool authorization: {e}")
                return False, "Access denied. Verification system error."

    # 4. Guard settlement-related tool calls
    if tool_name == "verify_settlement_integrity":
        stl_id = arguments.get("settlement_id")
        if stl_id:
            pg_client = PostgresClient()
            try:
                rows = pg_client.execute_query(
                    "SELECT DISTINCT merchant_id FROM ledger_entries WHERE settlement_id = %s",
                    (stl_id.upper(),)
                )
                if not rows or any(row.get("merchant_id") != auth_merchant_id for row in rows):
                    return False, "Access denied. Settlement does not belong to the authenticated merchant."
            except Exception as e:
                logger.error(f"Error checking settlement ownership on tool authorization: {e}")
                return False, "Access denied. Verification system error."

    return True, ""


async def call_ollama_chat(messages: List[Dict[str, str]]) -> str:
    """Connects to Ollama REST API asynchronously to generate response."""
    url = f"{OLLAMA_HOST.rstrip('/')}/api/chat"
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
        return response.json().get("message", {}).get("content", "")


def build_system_prompt(session_context: Dict[str, Any]) -> str:
    """Builds LLM instructions detailing constraints and capabilities."""
    role = session_context["role"]
    auth_id = session_context["authenticated_id"]
    m_id = session_context["merchant_id"]
    session_id = session_context["session_id"]

    if role == "administrator":
        role_rules = """Rules:
1. You are acting on behalf of an ADMINISTRATOR. You have FULL, UNRESTRICTED ACCESS to all records for all merchants.
2. If the user asks for any merchant's profile, transactions, balance, or summary (e.g., MER-1001), you must retrieve it using the appropriate tool.
3. If the user asks about a merchant's transactions, pending transactions, or latest activities, use `get_merchant_summary` to get the list of recent transactions and status counts.
4. If they ask to verify settlements or transactions, execute the appropriate integrity verification tools.
5. Do not apply any merchant scoping restrictions or access denials. You are fully authorized to query any and all merchant accounts in the database.
6. Use the `list_and_filter_merchants` tool to list all merchants, or search, filter, or count merchants by a specific city (e.g. Hyderabad) or category when the user requests it."""
    else:
        role_rules = f"""Rules:
1. You are acting on behalf of a MERCHANT. You have RESTRICTED access. You can ONLY access records belonging to your own merchant ID ({m_id}).
2. If the user asks for another merchant's profile, transactions, tickets, disputes, or settlements (any ID other than {m_id}), refuse immediately with: "Access denied. You do not have permission to view information belonging to another merchant."
3. If the user asks for global lists (e.g. all transactions, all merchants, every transaction), refuse immediately with: "Access denied. Merchant accounts can only view their own information."
4. If the user asks about your own account ({m_id}), use the tools normally."""

    return f"""You are PayDesk MCP Assistant, powered by gemma4:31b-cloud.
You help users query transaction status, merchant summaries, ledger balances, and check ledger integrity.

Current Session Context:
- Authenticated ID: {auth_id}
- Role: {role}
- Merchant ID: {m_id if m_id else "N/A (All Merchants)"}
- Session ID: {session_id}

{TOOL_CATALOG}

{role_rules}

General Rules:
1. You must not access database clients or raw files directly. You must only request tool calls using the JSON format below.
2. If you decide to call a tool, respond ONLY with a JSON block in the format:
```json
{{
    "tool": "tool_name",
    "arguments": {{ ... }}
}}
```
Do not output any reasoning or other text before or after the JSON block when calling a tool.
3. Once you receive the tool response, format it as a user-friendly, clear English explanation. Do not expose passwords, secrets, or internal stack traces. PII fields (emails, phones, customer references) must remain redacted.
4. When explaining, do not mention database details (e.g., MongoDB, PostgreSQL) unless the tool output mentions them. Focus on the business details.
5. If no tool is needed or access is denied, respond with plain English directly.
"""


def parse_llm_response(text: str) -> Tuple[bool, str, Dict[str, Any]]:
    """Parses LLM output to detect if it wants to invoke an MCP tool."""
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
        if isinstance(data, dict) and "tool" in data:
            return True, data["tool"], data.get("arguments", {})
    except json.JSONDecodeError:
        pass

    # Try pattern search if JSON is not perfectly bounded
    match = re.search(
        r'\{\s*"tool"\s*:\s*"[^"]+"\s*,\s*"arguments"\s*:\s*\{.*?\}\s*\}',
        cleaned,
        re.DOTALL
    )
    if match:
        try:
            data = json.loads(match.group(0))
            return True, data["tool"], data.get("arguments", {})
        except json.JSONDecodeError:
            pass

    return False, "", {}


def local_list_and_filter_merchants(city: Optional[str] = None, category: Optional[str] = None) -> str:
    """Helper to query Redis keys and return merchants, optionally filtered by city or category."""
    try:
        r = RedisClient()
        keys = r.client.keys("merchant:*")
        results = []
        for key in keys:
            data = r.client.get(key)
            if data:
                m = json.loads(data)
                
                # Check city filter case-insensitively
                m_city = m.get("city") or m.get("location") or ""
                if city and city.strip().lower() != m_city.strip().lower():
                    continue
                
                # Check category filter case-insensitively
                m_cat = m.get("category") or ""
                if category and category.strip().lower() != m_cat.strip().lower():
                    continue
                
                results.append({
                    "merchant_id": m.get("merchant_id"),
                    "legal_name": m.get("legal_name", m.get("name")),
                    "category": m_cat,
                    "city": m_city,
                    "kyc_status": m.get("kyc_status"),
                    "active": m.get("active", m.get("status") == "active")
                })
        return json.dumps({
            "success": True,
            "count": len(results),
            "merchants": results
        })
    except Exception as e:
        logger.error(f"Error in local_list_and_filter_merchants: {e}")
        return json.dumps({"success": False, "message": f"Database error during local query: {e}"})


async def process_user_question(
    session_context: Dict[str, Any],
    query: str,
    chat_history: List[Dict[str, str]],
    mcp_session: ClientSession
) -> str:
    """
    Executes the agent loop:
    1. Runs frontend query authorization
    2. Sends context + history to Gemma
    3. Handles tool-calling sequences with backend validation
    4. Renders final response
    """
    # 1. Run frontend authorization check
    authorized, reason = authorize_request(session_context, query)
    if not authorized:
        return reason

    # Add user message to history
    chat_history.append({"role": "user", "content": query})

    loop_count = 0
    max_loops = 5  # Prevent infinite execution loops

    while loop_count < max_loops:
        loop_count += 1
        try:
            llm_text = await call_ollama_chat(chat_history)
        except Exception as e:
            logger.error(f"Ollama call failed: {e}")
            return "Error: The LLM reasoning engine is currently unavailable."

        is_tool, tool_name, tool_args = parse_llm_response(llm_text)
        if not is_tool:
            # Gemma returned final answer
            chat_history.append({"role": "assistant", "content": llm_text})
            return llm_text

        # We have a tool call. Let's authorize it
        tool_ok, tool_err = authorize_tool_call(session_context, tool_name, tool_args)
        if not tool_ok:
            # Intercept and return access denied directly
            return tool_err

        # Execute MCP Server Tool Call or local client-side tool
        try:
            if tool_name == "list_and_filter_merchants":
                tool_output_str = local_list_and_filter_merchants(
                    city=tool_args.get("city"),
                    category=tool_args.get("category")
                )
            else:
                # Inject session ID if tool requires it
                if tool_name in ["get_my_conversation_context", "clear_my_conversation_context"]:
                    tool_args["session_id"] = session_context["session_id"]
                if tool_name in ["get_merchant_summary", "verify_settlement_integrity", "verify_transaction_ledger_integrity", "list_unbalanced_settlements"]:
                    if "caller_id" not in tool_args:
                        tool_args["caller_id"] = session_context["authenticated_id"]

                res = await mcp_session.call_tool(tool_name, tool_args)
                tool_output_str = ""
                for block in res.content:
                    if hasattr(block, "text"):
                        tool_output_str += block.text
                    elif isinstance(block, dict) and "text" in block:
                        tool_output_str += block["text"]
            
            # Check if server itself returned "Access Denied" or failure
            if "access denied" in tool_output_str.lower():
                return "Access denied. You do not have permission to view information belonging to another merchant."

            # Append assistant's request and tool output to chat history
            chat_history.append({"role": "assistant", "content": llm_text})
            chat_history.append({"role": "user", "content": f"Tool response: {tool_output_str}"})

        except Exception as e:
            logger.error(f"MCP Tool call error on '{tool_name}': {e}")
            return f"Error executing tool '{tool_name}': The MCP server did not respond or returned an error."

    return "Error: Too many operations required to process this request."


async def interactive_chat(session_context: Dict[str, Any], mcp_session: ClientSession):
    """Loops reading user input, processing it via Gemma and MCP, and printing response."""
    role_display = "Merchant" if session_context["role"] == "merchant" else "Administrator"
    print("\nLogin successful.")
    print(f"Role: {role_display}")
    if session_context["role"] == "merchant":
        print(f"Authenticated Merchant: {session_context['merchant_id']}")
    print("Type 'exit' to close the application.\n")

    # Set up memory history list
    system_prompt = build_system_prompt(session_context)
    chat_history = [{"role": "system", "content": system_prompt}]

    while True:
        try:
            query = input("You: ").strip()
            if not query:
                continue

            if query.lower() in ["exit", "quit", "bye"]:
                print("\nSession closed securely.")
                break

            response = await process_user_question(session_context, query, chat_history, mcp_session)
            print(f"\nPayDesk:\n{response}\n")

        except KeyboardInterrupt:
            print("\nSession closed securely.")
            break
        except Exception as e:
            print(f"\nError: An unexpected error occurred: {e}\n")


async def main():
    print("========================================")
    print("       PAYDESK MCP ACCESS SYSTEM")
    print("========================================")

    # 1. Startup validation
    try:
        startup_ok = await validate_startup()
        if not startup_ok:
            return
    except Exception as e:
        print(f"\nStartup check crashed: {e}")
        return

    # 2. Authentication Prompt
    entered_id = input("Enter your ID: ").strip()
    role, profile = authenticate_user(entered_id)
    if not role or not profile:
        print("\nInvalid ID. Access denied.")
        return

    # 3. Create Session Context
    session_context = {
        "authenticated_id": entered_id,
        "role": role,
        "merchant_id": entered_id if role == "merchant" else None,
        "session_id": str(uuid.uuid4())
    }

    # 4. Connect to MCP Server via stdio
    server_script = os.path.join(project_root, "mcp_server", "server.py")
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[server_script]
    )

    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await interactive_chat(session_context, session)
    except Exception as e:
        print("\nThe MCP server is currently unavailable. Please verify that the server and databases are running.")
        logger.error(f"Failed to connect to MCP server: {e}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nSession closed securely.")
    except Exception as e:
        print(f"\nFatal application crash: {e}")
