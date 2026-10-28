"""
VILLAINTRADE â€” Base Network Trading Backend
Version: 5.0.0

Features
--------
- FastAPI backend
- Base mainnet connectivity
- Wallet status and ERC-20 balances
- GeckoTerminal market discovery
- 0x Swap API v2 quotes
- Validated transaction execution
- ERC-20 allowance checks and exact-amount approvals
- Transaction signing and broadcasting
- Receipt verification
- Persistent SQLite trade history
- Daily spending limits
- Per-trade spending limits
- Six AI research agents
- Agent monitoring and lifecycle management
- Groq AI chat
- Health and readiness endpoints

SECURITY
--------
- Live trading is disabled by default.
- Use a dedicated trading wallet.
- Never expose this API publicly without authentication.
- Never put private keys in frontend code.
- Do not use this backend with funds you cannot afford to lose.
"""

import os
import json
import hmac
import time
import asyncio
import logging
import sqlite3
import threading

from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from contextlib import asynccontextmanager

import httpx

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware

from pydantic import (
    BaseModel,
    Field,
    field_validator,
    ConfigDict,
)

from web3 import Web3
from eth_account import Account


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

ENV_FILE = BASE_DIR / ".env"

if not ENV_FILE.exists():
    ENV_FILE = BASE_DIR / ".env.py"

load_dotenv(ENV_FILE)

APP_NAME = "VILLAINTRADE"
APP_VERSION = "5.1.0"

CHAIN_ID = 8453

RPC_URL = os.getenv(
    "BASE_RPC_URL",
    "https://mainnet.base.org",
).strip()

ZEROX_API_KEY = os.getenv(
    "ZEROX_API_KEY",
    "",
).strip()

GROQ_API_KEY = os.getenv(
    "GROQ_API_KEY",
    "",
).strip()

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b",
).strip()

TRADING_PRIVATE_KEY = os.getenv(
    "TRADING_PRIVATE_KEY",
    "",
).strip()

# Stage 16 Devnet-only release: even an old local .env that mistakenly says
# TRADING_ENABLED=true must not enable Base mainnet transaction submission.
# Mainnet execution requires a separately audited and explicitly released build.
TRADING_ENABLED = False
ALLOW_WALLET_IMPORT = False

# Optional shared API key for protecting sensitive endpoints.
# Set API_ACCESS_KEY in your environment.
API_ACCESS_KEY = os.getenv(
    "API_ACCESS_KEY",
    "",
).strip()

MAX_TRADE_USD = Decimal(
    os.getenv("MAX_TRADE_USD", "10")
)

MAX_DAILY_SPEND_USD = Decimal(
    os.getenv("MAX_DAILY_SPEND_USD", "50")
)

MAX_SLIPPAGE_BPS = int(
    os.getenv("MAX_SLIPPAGE_BPS", "100")
)

MAX_GAS_PRICE_GWEI = Decimal(
    os.getenv("MAX_GAS_PRICE_GWEI", "5")
)

MAX_GAS_COST_ETH = Decimal(
    os.getenv("MAX_GAS_COST_ETH", "0.01")
)

MIN_TOKEN_LIQUIDITY_USD = Decimal(
    os.getenv("MIN_TOKEN_LIQUIDITY_USD", "0")
)

AGENT_DEFAULT_INTERVAL = int(
    os.getenv("AGENT_DEFAULT_INTERVAL", "60")
)

HTTP_TIMEOUT = float(
    os.getenv("HTTP_TIMEOUT", "25")
)

DB_PATH = Path(
    os.getenv(
        "TRADE_DATABASE_PATH",
        str(BASE_DIR / "villaintrade.db"),
    )
)

ZEROX_QUOTE_URL = (
    "https://api.0x.org/swap/allowance-holder/quote"
)

GECKOTERMINAL_API = (
    "https://api.geckoterminal.com/api/v2"
)

USDC_BASE = Web3.to_checksum_address(
    "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
)

WETH_BASE = Web3.to_checksum_address(
    "0x4200000000000000000000000000000000000006"
)

USDC_DECIMALS = 6

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format=(
        "%(asctime)s | %(levelname)s | "
        "%(name)s | %(message)s"
    ),
)

logger = logging.getLogger("villaintrade")


# ============================================================
# WEB3
# ============================================================

w3 = Web3(
    Web3.HTTPProvider(
        RPC_URL,
        request_kwargs={
            "timeout": 20,
        },
    )
)


# ============================================================
# CONTRACT ABIS
# ============================================================

ERC20_ABI = [
    {
        "type": "function",
        "name": "decimals",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [
            {
                "name": "",
                "type": "uint8",
            }
        ],
    },
    {
        "type": "function",
        "name": "balanceOf",
        "stateMutability": "view",
        "inputs": [
            {
                "name": "account",
                "type": "address",
            }
        ],
        "outputs": [
            {
                "name": "",
                "type": "uint256",
            }
        ],
    },
    {
        "type": "function",
        "name": "allowance",
        "stateMutability": "view",
        "inputs": [
            {
                "name": "owner",
                "type": "address",
            },
            {
                "name": "spender",
                "type": "address",
            },
        ],
        "outputs": [
            {
                "name": "",
                "type": "uint256",
            }
        ],
    },
    {
        "type": "function",
        "name": "approve",
        "stateMutability": "nonpayable",
        "inputs": [
            {
                "name": "spender",
                "type": "address",
            },
            {
                "name": "amount",
                "type": "uint256",
            },
        ],
        "outputs": [
            {
                "name": "",
                "type": "bool",
            }
        ],
    },
]


# ============================================================
# APPLICATION STATE
# ============================================================

AGENTS = [
    {
        "name": "Alpha",
        "strategy": "Momentum",
        "description": (
            "Studies short-term price changes, volume, "
            "and momentum."
        ),
    },
    {
        "name": "Bravo",
        "strategy": "Risk Management",
        "description": (
            "Focuses on liquidity, downside risk, "
            "position sizing, and exposure."
        ),
    },
    {
        "name": "Charlie",
        "strategy": "Trend Following",
        "description": (
            "Studies market trends and potential breakouts."
        ),
    },
    {
        "name": "Delta",
        "strategy": "Value",
        "description": (
            "Studies liquidity and relative valuation."
        ),
    },
    {
        "name": "Echo",
        "strategy": "Short-Term Analysis",
        "description": (
            "Examines short-term volatility and trading costs."
        ),
    },
    {
        "name": "Foxtrot",
        "strategy": "Contrarian",
        "description": (
            "Looks for potential market overreactions."
        ),
    },
]

agent_state = {
    agent["name"]: {
        "running": False,
        "last_action": "HOLD",
        "last_message": "Agent is stopped.",
        "last_run": None,
        "trades_today": 0,
        "errors": [],
        "cycles_completed": 0,
    }
    for agent in AGENTS
}

agent_tasks = {}

agent_settings = {
    agent["name"]: {
        "trade_amount_usd": Decimal("5"),
        "max_trade_usd": Decimal("10"),
        "interval_seconds": AGENT_DEFAULT_INTERVAL,
    }
    for agent in AGENTS
}

trade_lock = asyncio.Lock()

state_lock = threading.RLock()

last_automatic_trade = {}


# ============================================================
# DATABASE
# ============================================================

def get_db():
    """
    Create a database connection.

    SQLite uses a short-lived connection per operation.
    """
    connection = sqlite3.connect(
        str(DB_PATH),
        timeout=15,
    )

    connection.row_factory = sqlite3.Row

    return connection


def init_database():
    """
    Initialize persistent trade history and daily spending.
    """

    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with get_db() as connection:

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                agent TEXT,
                sell_token TEXT NOT NULL,
                buy_token TEXT NOT NULL,
                sell_amount TEXT NOT NULL,
                estimated_usd TEXT,
                status TEXT NOT NULL,
                tx_hash TEXT,
                chain_id INTEGER NOT NULL,
                slippage_bps INTEGER,
                error TEXT,
                receipt_status INTEGER,
                block_number INTEGER
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_trades_timestamp
            ON trades(timestamp)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_trades_tx_hash
            ON trades(tx_hash)
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_spending (
                date TEXT PRIMARY KEY,
                amount_usd TEXT NOT NULL
            )
            """
        )

        connection.commit()


def record_trade(
    *,
    sell_token,
    buy_token,
    sell_amount,
    status,
    agent=None,
    estimated_usd=None,
    tx_hash=None,
    slippage_bps=None,
    error=None,
    receipt_status=None,
    block_number=None,
):
    """
    Persist a trade attempt or confirmed trade.
    """

    with get_db() as connection:

        cursor = connection.execute(
            """
            INSERT INTO trades (
                timestamp,
                agent,
                sell_token,
                buy_token,
                sell_amount,
                estimated_usd,
                status,
                tx_hash,
                chain_id,
                slippage_bps,
                error,
                receipt_status,
                block_number
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_iso(),
                agent,
                sell_token,
                buy_token,
                str(sell_amount),
                (
                    str(estimated_usd)
                    if estimated_usd is not None
                    else None
                ),
                status,
                tx_hash,
                CHAIN_ID,
                slippage_bps,
                error,
                receipt_status,
                block_number,
            ),
        )

        connection.commit()

        return cursor.lastrowid


def update_trade(
    trade_id,
    *,
    status,
    tx_hash=None,
    error=None,
    receipt_status=None,
    block_number=None,
):
    with get_db() as connection:

        connection.execute(
            """
            UPDATE trades
            SET status = ?,
                tx_hash = COALESCE(?, tx_hash),
                error = ?,
                receipt_status = ?,
                block_number = ?
            WHERE id = ?
            """,
            (
                status,
                tx_hash,
                error,
                receipt_status,
                block_number,
                trade_id,
            ),
        )

        connection.commit()


def get_daily_spend():
    """
    Read today's UTC spending from persistent storage.
    """

    today = datetime.now(
        timezone.utc
    ).date().isoformat()

    with get_db() as connection:

        row = connection.execute(
            """
            SELECT amount_usd
            FROM daily_spending
            WHERE date = ?
            """,
            (today,),
        ).fetchone()

    if not row:
        return Decimal("0")

    try:
        return Decimal(row["amount_usd"])
    except InvalidOperation:
        return Decimal("0")


def add_daily_spend(amount):
    """
    Persist confirmed spending.

    Only call this after a successful transaction receipt.
    """

    amount = Decimal(str(amount))

    today = datetime.now(
        timezone.utc
    ).date().isoformat()

    with get_db() as connection:

        row = connection.execute(
            """
            SELECT amount_usd
            FROM daily_spending
            WHERE date = ?
            """,
            (today,),
        ).fetchone()

        current = (
            Decimal(row["amount_usd"])
            if row
            else Decimal("0")
        )

        updated = current + amount

        connection.execute(
            """
            INSERT INTO daily_spending (date, amount_usd)
            VALUES (?, ?)
            ON CONFLICT(date)
            DO UPDATE SET amount_usd = excluded.amount_usd
            """,
            (
                today,
                str(updated),
            ),
        )

        connection.commit()

    return updated


# ============================================================
# REQUEST MODELS
# ============================================================

class QuoteRequest(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True,
    )

    sell_token: str
    buy_token: str
    sell_amount: str

    chain_id: int = CHAIN_ID

    slippage_bps: int = Field(
        default=100,
        ge=1,
        le=500,
    )

    @field_validator("sell_amount")
    @classmethod
    def validate_amount(cls, value):

        try:
            amount = Decimal(value)

        except (
            InvalidOperation,
            ValueError,
            TypeError,
        ):
            raise ValueError(
                "Invalid token amount."
            )

        if not amount.is_finite() or amount <= 0:
            raise ValueError(
                "Amount must be a positive finite number."
            )

        if amount > Decimal("1000000000000"):
            raise ValueError(
                "Amount exceeds the permitted limit."
            )

        return format(amount, "f")

    @field_validator(
        "sell_token",
        "buy_token",
    )
    @classmethod
    def validate_address(cls, value):

        if not Web3.is_address(value):
            raise ValueError(
                "Invalid EVM token address."
            )

        return Web3.to_checksum_address(value)


class ChatRequest(BaseModel):

    agent: str = "Alpha"

    message: str = Field(
        min_length=1,
        max_length=2000,
    )

    history: list[dict] = Field(
        default_factory=list,
    )


class AgentSettings(BaseModel):

    trade_amount_usd: Decimal = Field(
        default=Decimal("5"),
        gt=0,
        le=100000,
    )

    max_trade_usd: Decimal = Field(
        default=Decimal("10"),
        gt=0,
        le=100000,
    )

    interval_seconds: int = Field(
        default=60,
        ge=30,
        le=3600,
    )


class WalletImportRequest(BaseModel):

    private_key: str = Field(
        min_length=64,
        max_length=66,
    )


class ManualTradeRequest(QuoteRequest):

    confirm: bool = False

    @field_validator("slippage_bps")
    @classmethod
    def validate_slippage(cls, value):

        if value > MAX_SLIPPAGE_BPS:
            raise ValueError(
                "Slippage exceeds MAX_SLIPPAGE_BPS."
            )

        return value


# ============================================================
# GENERAL HELPERS
# ============================================================

def now_iso():
    return datetime.now(
        timezone.utc
    ).isoformat()


def rpc_connected():

    try:
        return (
            bool(RPC_URL)
            and w3.is_connected()
        )

    except Exception:
        return False


def get_account():

    if not TRADING_PRIVATE_KEY:
        return None

    try:
        return Account.from_key(
            TRADING_PRIVATE_KEY
        )

    except Exception:
        return None


def require_rpc():

    if not rpc_connected():
        raise HTTPException(
            status_code=503,
            detail="Base RPC is unavailable.",
        )

    try:
        chain = w3.eth.chain_id

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to verify RPC chain ID.",
        )

    if chain != CHAIN_ID:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Wrong network. Expected Base chain "
                f"{CHAIN_ID}, received {chain}."
            ),
        )


def require_trading_wallet():

    account = get_account()

    if account is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "No valid trading wallet is configured."
            ),
        )

    return account


def require_trading_enabled():

    if not TRADING_ENABLED:
        raise HTTPException(
            status_code=403,
            detail=(
                "Live trading is disabled. Set "
                "TRADING_ENABLED=true only after testing "
                "and reviewing all execution safeguards."
            ),
        )


def verify_api_key(
    x_api_key: str | None = Header(default=None),
):
    """Require a configured API key for protected endpoints."""

    # Reject the shipped example placeholder; it is not a usable secret.
    if not API_ACCESS_KEY or API_ACCESS_KEY.startswith("REPLACE_WITH_"):
        raise HTTPException(
            status_code=503,
            detail="API authentication is not configured.",
        )

    if not x_api_key or not hmac.compare_digest(x_api_key, API_ACCESS_KEY):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key.",
        )


async def fetch_json(
    url,
    params=None,
    headers=None,
):

    try:

        async with httpx.AsyncClient(
            timeout=HTTP_TIMEOUT,
        ) as client:

            response = await client.get(
                url,
                params=params,
                headers=headers,
            )

            response.raise_for_status()

            return response.json()

    except httpx.HTTPStatusError as exc:

        logger.error(
            "External provider HTTP %s",
            exc.response.status_code,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "External provider returned HTTP "
                f"{exc.response.status_code}."
            ),
        )

    except (
        httpx.RequestError,
        ValueError,
    ):

        logger.exception(
            "External API request failed."
        )

        raise HTTPException(
            status_code=502,
            detail="External API unavailable.",
        )


async def token_decimals(token_address):

    require_rpc()

    try:

        contract = w3.eth.contract(
            address=Web3.to_checksum_address(
                token_address
            ),
            abi=ERC20_ABI,
        )

        decimals = await asyncio.to_thread(
            lambda: contract.functions.decimals().call()
        )

        if not isinstance(decimals, int):
            raise ValueError(
                "Invalid token decimals."
            )

        if not 0 <= decimals <= 36:
            raise ValueError(
                "Unsupported token decimals."
            )

        return decimals

    except Exception:

        logger.exception(
            "Failed to read token decimals."
        )

        raise HTTPException(
            status_code=400,
            detail=(
                "Could not read token decimals. "
                "Verify the token contract on Base."
            ),
        )


async def token_balance(
    token_address,
    wallet_address,
):

    require_rpc()

    contract = w3.eth.contract(
        address=Web3.to_checksum_address(
            token_address
        ),
        abi=ERC20_ABI,
    )

    try:

        raw = await asyncio.to_thread(
            lambda: contract.functions.balanceOf(
                Web3.to_checksum_address(
                    wallet_address
                )
            ).call()
        )

        decimals = await token_decimals(
            token_address
        )

        return {
            "raw": raw,
            "decimals": decimals,
            "balance": str(
                Decimal(raw)
                / (Decimal(10) ** decimals)
            ),
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Failed to read token balance."
        )

        raise HTTPException(
            status_code=502,
            detail="Failed to read token balance.",
        )


async def get_usd_price(token_address):

    payload = await fetch_json(
        f"{GECKOTERMINAL_API}/networks/base/tokens/"
        f"{token_address}",
        headers={
            "Accept": "application/json",
        },
    )

    attributes = (
        payload.get("data") or {}
    ).get("attributes") or {}

    price = attributes.get("price_usd")

    if price is None:
        return None

    try:

        result = Decimal(str(price))

        if not result.is_finite() or result <= 0:
            return None

        return result

    except InvalidOperation:
        return None


async def estimate_trade_usd(
    token_address,
    amount,
):

    price = await get_usd_price(
        token_address
    )

    if price is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unable to obtain a valid USD reference "
                "price. Trade execution is blocked."
            ),
        )

    return price * Decimal(str(amount))


# ============================================================
# RISK MANAGEMENT
# ============================================================

def check_trade_limits(estimated_usd):

    estimated_usd = Decimal(
        str(estimated_usd)
    )

    if (
        not estimated_usd.is_finite()
        or estimated_usd <= 0
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid estimated trade value.",
        )

    if estimated_usd > MAX_TRADE_USD:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Trade exceeds MAX_TRADE_USD "
                f"({MAX_TRADE_USD})."
            ),
        )

    current_daily_spend = get_daily_spend()

    if (
        current_daily_spend + estimated_usd
        > MAX_DAILY_SPEND_USD
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Daily spending limit would be exceeded. "
                f"Used: {current_daily_spend}; "
                f"limit: {MAX_DAILY_SPEND_USD}."
            ),
        )


def check_agent_trade_limits(
    agent_name,
    estimated_usd,
):

    if agent_name not in agent_settings:
        raise HTTPException(
            status_code=404,
            detail="Agent not found.",
        )

    settings = agent_settings[agent_name]

    if (
        Decimal(str(estimated_usd))
        > settings["max_trade_usd"]
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Trade exceeds this agent's configured "
                "maximum trade value."
            ),
        )


# ============================================================
# 0x QUOTE GENERATION
# ============================================================

async def get_quote(
    request: QuoteRequest,
    taker=None,
):

    if request.chain_id != CHAIN_ID:
        raise HTTPException(
            status_code=400,
            detail="Only Base mainnet is supported.",
        )

    if (
        request.sell_token.lower()
        == request.buy_token.lower()
    ):
        raise HTTPException(
            status_code=400,
            detail="Sell and buy tokens must differ.",
        )

    if request.slippage_bps > MAX_SLIPPAGE_BPS:
        raise HTTPException(
            status_code=400,
            detail="Slippage exceeds configured limit.",
        )

    if not ZEROX_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="ZEROX_API_KEY is not configured.",
        )

    require_rpc()

    decimals = await token_decimals(
        request.sell_token
    )

    amount = Decimal(
        request.sell_amount
    )

    base_amount = amount * (
        Decimal(10) ** decimals
    )

    if (
        base_amount
        != base_amount.to_integral_value()
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Sell amount has more decimal places "
                "than the token supports."
            ),
        )

    params = {
        "chainId": CHAIN_ID,
        "sellToken": request.sell_token,
        "buyToken": request.buy_token,
        "sellAmount": str(int(base_amount)),
        "slippageBps": request.slippage_bps,
    }

    if taker:
        params["taker"] = Web3.to_checksum_address(
            taker
        )

    headers = {
        "0x-api-key": ZEROX_API_KEY,
        "0x-version": "v2",
    }

    try:

        async with httpx.AsyncClient(
            timeout=30,
        ) as client:

            response = await client.get(
                ZEROX_QUOTE_URL,
                params=params,
                headers=headers,
            )

        if response.status_code >= 400:

            logger.error(
                "0x API returned HTTP %s.",
                response.status_code,
            )

            raise HTTPException(
                status_code=502,
                detail={
                    "message": "0x quote request failed.",
                    "provider_status": response.status_code,
                    "provider_error": response.text[:500],
                },
            )

        quote = response.json()

        if not isinstance(quote, dict):
            raise ValueError(
                "Invalid quote response."
            )

        transaction = quote.get(
            "transaction"
        ) or {}

        return {
            "status": "quote_ready",
            "chain_id": CHAIN_ID,
            "sell_token": request.sell_token,
            "buy_token": request.buy_token,
            "sell_amount": request.sell_amount,
            "sell_amount_base_units": str(
                int(base_amount)
            ),
            "sell_token_decimals": decimals,
            "buy_amount_base_units": quote.get(
                "buyAmount"
            ),
            "minimum_buy_amount_base_units": quote.get(
                "minBuyAmount"
            ),
            "price": quote.get("price"),
            "gas": quote.get("gas"),
            "issues": quote.get("issues"),
            "allowance_target": (
                (quote.get("issues") or {})
                .get("allowance") or {}
            ).get("spender"),
            "transaction": {
                "to": transaction.get("to"),
                "data": transaction.get("data"),
                "value": transaction.get("value"),
                "gas": transaction.get("gas"),
            },
            "message": (
                "Quote only. No transaction was sent."
            ),
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Quote generation failed."
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Quote generation failed. Check the "
                "token contract, Base RPC, and 0x API."
            ),
        )


# ============================================================
# TRANSACTION VALIDATION
# ============================================================

def validate_transaction_payload(
    quote,
    expected_taker,
):

    transaction = quote.get(
        "transaction"
    )

    if not isinstance(transaction, dict):
        raise HTTPException(
            status_code=502,
            detail="Quote contains no transaction.",
        )

    destination = transaction.get("to")

    if (
        not destination
        or not Web3.is_address(destination)
    ):
        raise HTTPException(
            status_code=502,
            detail="Invalid transaction destination.",
        )

    calldata = transaction.get("data")

    if (
        not isinstance(calldata, str)
        or not calldata.startswith("0x")
        or len(calldata) < 10
    ):
        raise HTTPException(
            status_code=502,
            detail="Invalid transaction calldata.",
        )

    try:

        bytes.fromhex(
            calldata[2:]
        )

    except ValueError:

        raise HTTPException(
            status_code=502,
            detail="Transaction calldata is not valid hex.",
        )

    raw_value = transaction.get(
        "value",
        "0",
    )

    try:

        value = int(raw_value or 0)

    except (
        ValueError,
        TypeError,
    ):

        raise HTTPException(
            status_code=502,
            detail="Invalid transaction value.",
        )

    if value < 0:
        raise HTTPException(
            status_code=502,
            detail="Negative transaction value.",
        )

    if transaction.get("from"):

        if (
            transaction["from"].lower()
            != expected_taker.lower()
        ):
            raise HTTPException(
                status_code=502,
                detail=(
                    "Quote transaction sender does not "
                    "match the configured wallet."
                ),
            )

    return {
        "to": Web3.to_checksum_address(
            destination
        ),
        "data": calldata,
        "value": value,
        "raw": transaction,
    }


# ============================================================
# TOKEN APPROVALS
# ============================================================

async def ensure_allowance(
    token_address,
    owner_address,
    spender_address,
    required_amount,
):

    if not Web3.is_address(spender_address):
        raise HTTPException(
            status_code=502,
            detail="Invalid token allowance spender.",
        )

    if (
        token_address.lower()
        == "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
    ):
        return None

    account = require_trading_wallet()

    contract = w3.eth.contract(
        address=Web3.to_checksum_address(
            token_address
        ),
        abi=ERC20_ABI,
    )

    spender = Web3.to_checksum_address(
        spender_address
    )

    owner = Web3.to_checksum_address(
        owner_address
    )

    try:

        allowance = await asyncio.to_thread(
            lambda: contract.functions.allowance(
                owner,
                spender,
            ).call()
        )

        if allowance >= required_amount:
            return None

        # This function is only called by the explicitly
        # enabled live-execution path.
        require_trading_enabled()

        require_rpc()

        # Approve only the exact required amount.
        # Some tokens require resetting an existing allowance
        # to zero before changing it.
        if allowance > 0:

            reset_tx = contract.functions.approve(
                spender,
                0,
            ).build_transaction({
                "from": owner,
                "nonce": w3.eth.get_transaction_count(
                    owner,
                    "pending",
                ),
                "chainId": CHAIN_ID,
            })

            reset_tx = await prepare_transaction(
                reset_tx,
                account,
            )

            signed_reset = account.sign_transaction(
                reset_tx
            )

            reset_hash = await asyncio.to_thread(
                lambda: w3.eth.send_raw_transaction(
                    signed_reset.raw_transaction
                )
            )

            reset_receipt = await asyncio.to_thread(
                lambda: w3.eth.wait_for_transaction_receipt(
                    reset_hash,
                    timeout=120,
                )
            )

            if reset_receipt["status"] != 1:
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "Allowance reset transaction failed."
                    ),
                )

        approve_tx = contract.functions.approve(
            spender,
            required_amount,
        ).build_transaction({
            "from": owner,
            "nonce": w3.eth.get_transaction_count(
                owner,
                "pending",
            ),
            "chainId": CHAIN_ID,
        })

        approve_tx = await prepare_transaction(
            approve_tx,
            account,
        )

        signed_approval = account.sign_transaction(
            approve_tx
        )

        approval_hash = await asyncio.to_thread(
            lambda: w3.eth.send_raw_transaction(
                signed_approval.raw_transaction
            )
        )

        receipt = await asyncio.to_thread(
            lambda: w3.eth.wait_for_transaction_receipt(
                approval_hash,
                timeout=120,
            )
        )

        if receipt["status"] != 1:
            raise HTTPException(
                status_code=502,
                detail="Token approval transaction failed.",
            )

        confirmed_allowance = await asyncio.to_thread(
            lambda: contract.functions.allowance(
                owner,
                spender,
            ).call()
        )

        if confirmed_allowance < required_amount:
            raise HTTPException(
                status_code=502,
                detail=(
                    "Approval transaction was mined, "
                    "but the required allowance is missing."
                ),
            )

        return {
            "approval_tx_hash": approval_hash.hex(),
            "approved_amount": str(required_amount),
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Token allowance check or approval failed."
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Unable to establish the required token "
                "allowance. Swap was not submitted."
            ),
        )


# ============================================================
# GAS AND SIGNING HELPERS
# ============================================================

async def prepare_transaction(
    transaction,
    account,
):

    require_rpc()

    tx = dict(transaction)

    tx["from"] = account.address
    tx["chainId"] = CHAIN_ID

    if "nonce" not in tx:
        tx["nonce"] = await asyncio.to_thread(
            lambda: w3.eth.get_transaction_count(
                account.address,
                "pending",
            )
        )

    latest_block = await asyncio.to_thread(
        lambda: w3.eth.get_block("latest")
    )

    base_fee = latest_block.get(
        "baseFeePerGas"
    )

    gas_price = await asyncio.to_thread(
        lambda: w3.eth.gas_price
    )

    if base_fee is not None:

        priority_fee = await asyncio.to_thread(
            lambda: w3.to_wei(
                Decimal("0.01"),
                "gwei",
            )
        )

        max_fee = (
            int(base_fee) * 2
            + int(priority_fee)
        )

        if (
            Decimal(max_fee)
            > Web3.to_wei(
                MAX_GAS_PRICE_GWEI,
                "gwei",
            )
        ):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Estimated transaction fee exceeds "
                    "MAX_GAS_PRICE_GWEI."
                ),
            )

        tx.pop("gasPrice", None)

        tx["maxPriorityFeePerGas"] = int(
            priority_fee
        )

        tx["maxFeePerGas"] = int(
            max_fee
        )

    else:

        if (
            Decimal(gas_price)
            > Web3.to_wei(
                MAX_GAS_PRICE_GWEI,
                "gwei",
            )
        ):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Gas price exceeds configured limit."
                ),
            )

        tx["gasPrice"] = int(gas_price)

        tx.pop(
            "maxFeePerGas",
            None,
        )

        tx.pop(
            "maxPriorityFeePerGas",
            None,
        )

    try:

        estimated_gas = await asyncio.to_thread(
            lambda: w3.eth.estimate_gas(tx)
        )

    except Exception:

        logger.exception(
            "Transaction simulation failed."
        )

        raise HTTPException(
            status_code=422,
            detail=(
                "Transaction simulation failed. "
                "The transaction was not submitted."
            ),
        )

    supplied_gas = tx.get("gas")

    if supplied_gas is not None:

        try:
            supplied_gas = int(supplied_gas)

        except (
            ValueError,
            TypeError,
        ):
            raise HTTPException(
                status_code=502,
                detail="Invalid gas limit.",
            )

        if supplied_gas < estimated_gas:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Quoted gas limit is below the "
                    "estimated execution requirement."
                ),
            )

    # Add a modest buffer to the estimated gas requirement.
    tx["gas"] = max(
        int(estimated_gas * 1.15),
        int(supplied_gas or 0),
    )

    fee_per_gas = int(
        tx.get(
            "maxFeePerGas",
            tx.get("gasPrice", 0),
        )
    )

    max_gas_cost_wei = (
        int(tx["gas"]) * fee_per_gas
    )

    max_gas_cost_eth = Decimal(
        str(
            Web3.from_wei(
                max_gas_cost_wei,
                "ether",
            )
        )
    )

    if max_gas_cost_eth > MAX_GAS_COST_ETH:
        raise HTTPException(
            status_code=403,
            detail=(
                "Estimated maximum gas cost exceeds "
                "MAX_GAS_COST_ETH."
            ),
        )

    native_balance = await asyncio.to_thread(
        lambda: w3.eth.get_balance(
            account.address
        )
    )

    if native_balance < max_gas_cost_wei:
        raise HTTPException(
            status_code=400,
            detail="Insufficient native ETH for gas.",
        )

    return tx


# ============================================================
# LIVE SWAP EXECUTION
# ============================================================

async def execute_swap(request):

    """
    Execute a fresh 0x quote.

    Important:
    - The caller must explicitly enable live trading.
    - The caller must confirm the operation.
    - Trade and daily spending limits are checked.
    - A fresh quote is generated for the configured wallet.
    - ERC-20 balance and allowance are verified.
    - The transaction is simulated before submission.
    - The result is successful only after a successful receipt.

    This implementation does not constitute a full smart-contract
    audit. It relies on the configured 0x API and RPC providers.
    """

    require_trading_enabled()

    account = require_trading_wallet()

    require_rpc()

    if (
        request.sell_token.lower()
        == request.buy_token.lower()
    ):
        raise HTTPException(
            status_code=400,
            detail="Sell and buy tokens must differ.",
        )

    if request.slippage_bps > MAX_SLIPPAGE_BPS:
        raise HTTPException(
            status_code=403,
            detail="Slippage exceeds configured maximum.",
        )

    # Obtain a USD reference estimate.
    estimated_usd = await estimate_trade_usd(
        request.sell_token,
        request.sell_amount,
    )

    check_trade_limits(
        estimated_usd
    )

    # Obtain a fresh quote for this wallet.
    quote = await get_quote(
        request,
        taker=account.address,
    )

    transaction = validate_transaction_payload(
        quote,
        account.address,
    )

    try:

        sell_decimals = int(
            quote["sell_token_decimals"]
        )

        sell_base_units = int(
            quote["sell_amount_base_units"]
        )

    except (
        KeyError,
        ValueError,
        TypeError,
    ):

        raise HTTPException(
            status_code=502,
            detail="Invalid quote amount fields.",
        )

    sell_contract = w3.eth.contract(
        address=Web3.to_checksum_address(
            request.sell_token
        ),
        abi=ERC20_ABI,
    )

    # The API accepts token contract addresses only.
    # Native ETH trading requires a separate explicit path.
    try:

        raw_balance = await asyncio.to_thread(
            lambda: sell_contract.functions.balanceOf(
                account.address
            ).call()
        )

    except Exception:

        raise HTTPException(
            status_code=422,
            detail=(
                "Unable to verify the sell-token balance."
            ),
        )

    if raw_balance < sell_base_units:
        raise HTTPException(
            status_code=400,
            detail="Insufficient sell-token balance.",
        )

    issues = quote.get(
        "issues"
    ) or {}

    allowance_issue = issues.get(
        "allowance"
    ) or {}

    allowance_spender = allowance_issue.get(
        "spender"
    )

    if not allowance_spender:

        # A valid quote for an allowance-holder swap should
        # identify the appropriate allowance target when
        # allowance is required.
        current_allowance = await asyncio.to_thread(
            lambda: sell_contract.functions.allowance(
                account.address,
                transaction["to"],
            ).call()
        )

        if current_allowance < sell_base_units:

            raise HTTPException(
                status_code=422,
                detail=(
                    "Quote did not provide an allowance target "
                    "and the transaction destination is not "
                    "currently authorized for the required "
                    "amount. Refusing to guess the spender."
                ),
            )

    approval_result = None

    trade_id = record_trade(
        sell_token=request.sell_token,
        buy_token=request.buy_token,
        sell_amount=request.sell_amount,
        estimated_usd=estimated_usd,
        status="preparing",
        slippage_bps=request.slippage_bps,
    )

    try:

        if allowance_spender:

            approval_result = await ensure_allowance(
                request.sell_token,
                account.address,
                allowance_spender,
                sell_base_units,
            )

        # Build transaction from the fresh 0x payload.
        tx = {
            "from": account.address,
            "to": transaction["to"],
            "data": transaction["data"],
            "value": transaction["value"],
            "chainId": CHAIN_ID,
        }

        # Simulate the exact transaction before signing.
        tx = await prepare_transaction(
            tx,
            account,
        )

        # Final limit check immediately before signing.
        check_trade_limits(
            estimated_usd
        )

        # The execution path serializes within this process.
        # Multi-worker deployments require a shared distributed
        # lock and a shared database transaction.
        signed = account.sign_transaction(
            tx
        )

        tx_hash = await asyncio.to_thread(
            lambda: w3.eth.send_raw_transaction(
                signed.raw_transaction
            )
        )

        tx_hash_hex = tx_hash.hex()

        update_trade(
            trade_id,
            status="pending",
            tx_hash=tx_hash_hex,
        )

        # Do not claim success until the receipt is verified.
        try:

            receipt = await asyncio.to_thread(
                lambda: w3.eth.wait_for_transaction_receipt(
                    tx_hash,
                    timeout=180,
                )
            )

        except Exception:

            # The transaction may still be pending.
            update_trade(
                trade_id,
                status="pending",
                tx_hash=tx_hash_hex,
                error=(
                    "Receipt not available before timeout. "
                    "Check the transaction hash on a Base explorer."
                ),
            )

            return {
                "status": "pending",
                "trade_id": trade_id,
                "tx_hash": tx_hash_hex,
                "estimated_usd": str(
                    estimated_usd
                ),
                "approval": approval_result,
                "message": (
                    "Transaction broadcast, but a final "
                    "receipt has not yet been confirmed. "
                    "Do not resubmit blindly."
                ),
            }

        receipt_status = int(
            receipt["status"]
        )

        block_number = int(
            receipt["blockNumber"]
        )

        if receipt_status != 1:

            update_trade(
                trade_id,
                status="failed",
                tx_hash=tx_hash_hex,
                error="Transaction reverted.",
                receipt_status=receipt_status,
                block_number=block_number,
            )

            return {
                "status": "failed",
                "trade_id": trade_id,
                "tx_hash": tx_hash_hex,
                "receipt_status": receipt_status,
                "block_number": block_number,
                "message": (
                    "Transaction reverted. "
                    "The swap was not successful."
                ),
            }

        add_daily_spend(
            estimated_usd
        )

        update_trade(
            trade_id,
            status="confirmed",
            tx_hash=tx_hash_hex,
            receipt_status=receipt_status,
            block_number=block_number,
        )

        return {
            "status": "confirmed",
            "trade_id": trade_id,
            "tx_hash": tx_hash_hex,
            "block_number": block_number,
            "receipt_status": receipt_status,
            "sell_token": request.sell_token,
            "buy_token": request.buy_token,
            "sell_amount": request.sell_amount,
            "estimated_usd": str(
                estimated_usd
            ),
            "approval": approval_result,
            "message": (
                "Transaction receipt confirms successful "
                "execution. Verify token balance changes "
                "to determine the actual amounts received."
            ),
        }

    except HTTPException as exc:

        update_trade(
            trade_id,
            status="failed",
            error=str(exc.detail)[:500],
        )

        raise

    except Exception:

        logger.exception(
            "Swap execution failed."
        )

        update_trade(
            trade_id,
            status="failed",
            error="Unexpected execution failure.",
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Swap execution failed. Check trade history "
                "and the wallet transaction history before "
                "attempting another trade."
            ),
        )


# ============================================================
# APPLICATION LIFESPAN
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    init_database()

    initialize_pairing()

    logger.info(
        "%s version %s starting",
        APP_NAME,
        APP_VERSION,
    )

    logger.info(
        "Live trading enabled: %s",
        TRADING_ENABLED,
    )

    account = get_account()

    if account:

        logger.warning(
            "A trading wallet is configured: %s",
            account.address,
        )

        logger.warning(
            "Never expose its private key."
        )

    else:

        logger.info(
            "No trading wallet is configured."
        )

    yield

    for name, task in list(
        agent_tasks.items()
    ):

        if task and not task.done():
            task.cancel()

    if agent_tasks:

        await asyncio.gather(
            *agent_tasks.values(),
            return_exceptions=True,
        )

    # Shut down the opt-in, Devnet-only laboratory on process exit.
    import devnet_lab
    if devnet_lab._lab is not None:
        await devnet_lab._lab.stop(emergency=True)

    logger.info(
        "%s shutting down",
        APP_NAME,
    )


# ============================================================
# FASTAPI APPLICATION
# ============================================================

app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description=(
        "Base network trading backend with AI agents, "
        "market discovery, wallet management, risk controls, "
        "and transaction monitoring."
    ),
    lifespan=lifespan,
)

# Stage 16 replaces four missing optional legacy routers with safe research
# compatibility facades. They do NOT restore the unreviewed transaction code.
# Keep other modules and the previously isolated Devnet lab untouched.
import importlib
SOLANA_ROUTE_STATUS = {}
for _module_name in (
    "solana_routes", "solana_agents", "solana_ai_engine", "solana_trade_coordinator"
):
    try:
        _solana_module = importlib.import_module(_module_name)
        app.include_router(_solana_module.router)
        SOLANA_ROUTE_STATUS[_module_name] = "loaded"
    except (ModuleNotFoundError, ImportError) as _missing:
        SOLANA_ROUTE_STATUS[_module_name] = "unavailable"
        logger.warning("Optional Solana router unavailable: %s (%s)", _module_name, type(_missing).__name__)

# Stage 10: local-only API credential manager; no wallet secrets or trade execution.
from local_settings import router as local_settings_router, set_runtime_globals, initialize_pairing
set_runtime_globals(globals(), BASE_DIR)
app.include_router(local_settings_router)

# FastAPI's default request validation response may echo rejected input values.
# Redact all invalid credentials from local-settings validation responses;
# preserve existing validation behavior everywhere else.
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse

@app.exception_handler(RequestValidationError)
async def redact_local_credentials_validation(request, exc):
    if request.url.path.startswith('/local-settings/'):
        return JSONResponse(status_code=422, content={'detail': 'Invalid local settings input.'})
    return await request_validation_exception_handler(request, exc)

# Stage 3: optional, read-only Solana market research. Never submits transactions.
from solana_research_routes import router as solana_research_router
app.include_router(solana_research_router)

# Stage 8: independent Solana RPC readiness (read only, no transaction signing).
from solana_readiness import router as solana_readiness_router
app.include_router(solana_readiness_router)

# Stage 6: explicit-start, authenticated public-observation monitor and isolated journal.
from solana_monitor_routes import router as solana_monitor_router
app.include_router(solana_monitor_router)

# Stage 11: automated observation controls and independent research reference sizes.
# Does not import wallet signers, swap providers or execution modules.
from solana_workbench import router as solana_workbench_router
app.include_router(solana_workbench_router)

# Stage 12: independent Devnet-only transaction self-checks; no mainnet, Phantom or swaps.
from devnet_lab import router as devnet_lab_router
app.include_router(devnet_lab_router)

# Stage 5: optional isolated public Phantom balance reader. No wallet signing.
# Avoid registering duplicate balance paths when an existing source router is present.
from solana_wallet_readonly import router as readonly_wallet_router
if not any(getattr(route, "path", None) == "/solana/balance/{address}" for route in app.routes):
    app.include_router(readonly_wallet_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-API-Key",
    ],
)


# Stage 13: offline, authenticated historical evaluation (no trading).
from strategy_validation_routes import router as strategy_lab_router
app.include_router(strategy_lab_router)

# Stage 18: authenticated session-local sandbox ON/OFF. No wallet or execution paths.
from sandbox_control import router as sandbox_router
app.include_router(sandbox_router)

# Stage 19: bounded, evidence-limited Groq War Room (no transaction access).
from warroom.routes import router as warroom_router
app.include_router(warroom_router)

# Stage 12 security: deny-by-default login, TOTP, sessions and protected UI.
# Browser no longer needs an API key: the server injects it only for a valid session.
from security_gate import install_gate
install_gate(app, lambda: API_ACCESS_KEY)



@app.get("/system/stage16/solana-modules")
def stage16_solana_module_status(_auth=Depends(verify_api_key)):
    """Conservative compatibility status; no network, signer or wallet read."""
    return {
        "modules": SOLANA_ROUTE_STATUS,
        "mode": "READ_ONLY_COMPATIBILITY",
        "legacy_execution_restored": False,
        "solana_mainnet_signing_enabled": False,
        "base_mainnet_trading_enabled": TRADING_ENABLED,
        "real_devnet_transaction_verified_by_this_status": False,
        "devnet_chain_audit": "/devnet-lab/chain-audit",
    }


# Stage 17 — read-only acceptance snapshot for the six independent workstations.
# This verifies code wiring, NOT that a real network test or market strategy passed.
@app.get("/system/stage17/agent-readiness")
def stage17_agent_readiness(_auth=Depends(verify_api_key)):
    expected = ("Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot")
    by_name = {agent["name"]: agent for agent in AGENTS}
    agents = [{
        "name": name,
        "registered": name in by_name,
        "monitoring_state": (
            "MONITORING" if agent_state.get(name, {}).get("running") is True
            else "STOPPED" if name in by_name else "UNAVAILABLE"
        ),
    } for name in expected]
    return {
        "mode": "READ_ONLY_ACCEPTANCE_CHECK",
        "agents": agents,
        "registered_count": sum(a["registered"] for a in agents),
        "solana_modules": dict(SOLANA_ROUTE_STATUS),
        "mainnet_execution_enabled": bool(TRADING_ENABLED),
        "devnet_execution_verified": False,
        "research_strategy_profitability_verified": False,
        "proof_notice": "Agent registration is not evidence of profitability or Devnet confirmation.",
    }


# Stage 15 — read-only and redacted setup diagnostics. The session gate
# protects this endpoint; verify_api_key provides the existing API boundary.
from stage15_diagnostics import build_report as _stage15_build_report

@app.get("/system/stage15/diagnostics")
def stage15_diagnostics(_auth=Depends(verify_api_key)):
    return _stage15_build_report(
        root=BASE_DIR,
        db_path=DB_PATH,
        auth_key_configured=bool(API_ACCESS_KEY) and not API_ACCESS_KEY.startswith("REPLACE_WITH_"),
        login_configured=(BASE_DIR / ".security_auth.json").is_file(),
        agent_names=[a["name"] for a in AGENTS],
        mainnet_enabled=TRADING_ENABLED,
        groq_key_present=bool(GROQ_API_KEY),
        zerox_key_present=bool(ZEROX_API_KEY),
    )


# ============================================================
# ROOT, HEALTH, READINESS
# ============================================================

@app.get("/")
def root():

    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "status": "running",
        "docs": "/docs",
        "health": "/health",
    }


# Authenticated diagnostic: never returns, logs, or echoes API_ACCESS_KEY.
# This allows the frontend to distinguish a healthy backend from authorized access.
@app.get("/auth/check")
def auth_check(_auth=Depends(verify_api_key)):
    return {"authenticated": True, "agent_mode": "monitoring_only"}


@app.get("/auth/status")
def auth_status():
    """Public local diagnostic: booleans only, no access key or hashes."""
    configured = bool(API_ACCESS_KEY) and not API_ACCESS_KEY.startswith("REPLACE_WITH_")
    return {
        "authentication_required": True,
        "configured": configured,
        "verification_endpoint": "/auth/check",
    }


@app.get("/system/capabilities")
def system_capabilities():
    """Configuration *presence* and integration boundaries, never credentials.

    This is an informational endpoint: 'configured' is not 'provider tested'.
    """
    return {
        "version": APP_VERSION,
        "base": {
            "chain_id": CHAIN_ID,
            "rpc_connected": rpc_connected(),
            "server_wallet_configured": get_account() is not None,
            "zerox_key_present": bool(ZEROX_API_KEY),
            "zerox_required_for_solana_research": False,
        },
        "solana": {
            "network": "mainnet-beta",
            "rpc_check_endpoint": "/solana/readiness",
            "public_balance_endpoint": "/solana/balance/{address}",
            "phantom_wallet_state": "client_side_only",
            "research_mode": "read_only",
            "research_endpoint": "/solana/research/{mint}",
            "legacy_modules": SOLANA_ROUTE_STATUS,
            "automatic_live_execution_ready": False,
        },
        "ai": {
            "groq_key_present": bool(GROQ_API_KEY),
            "groq_provider_verified": False,
            "chat_requires_key": True,
        },
        "agent_mode": "monitoring_only",
        "credentials_are_returned": False,
    }


@app.get("/health")
def health():

    account = get_account()

    return {
        "status": "ok",
        "version": APP_VERSION,
        "chain_id": CHAIN_ID,
        "rpc_connected": rpc_connected(),
        "groq_configured": bool(GROQ_API_KEY),
        "zerox_configured": bool(ZEROX_API_KEY),
        "wallet_configured": account is not None,
        "wallet_address": (
            account.address
            if account
            else None
        ),
        "automatic_trading_enabled": TRADING_ENABLED,
    }


@app.get("/ready")
def readiness():

    connected = rpc_connected()

    return {
        "ready": connected,
        "rpc_connected": connected,
        "chain_id": CHAIN_ID,
        "trading_enabled": TRADING_ENABLED,
        "wallet_configured": (
            get_account() is not None
        ),
        "zerox_configured": bool(
            ZEROX_API_KEY
        ),
        "message": (
            "RPC is ready."
            if connected
            else "RPC is unavailable."
        ),
    }


@app.get("/rpc/status")
def rpc_status():

    connected = rpc_connected()

    result = {
        "configured": bool(RPC_URL),
        "connected": connected,
        "expected_chain_id": CHAIN_ID,
    }

    if connected:

        try:

            result["actual_chain_id"] = (
                w3.eth.chain_id
            )

            result["latest_block"] = (
                w3.eth.block_number
            )

        except Exception:

            logger.exception(
                "RPC status failed."
            )

    return result


# ============================================================
# WALLET STATUS
# ============================================================

@app.get("/wallet")
async def wallet_status(
    _auth=Depends(verify_api_key),
):

    account = get_account()

    if not account:

        return {
            "configured": False,
            "address": None,
            "native_balance": None,
            "message": (
                "Configure a dedicated trading wallet."
            ),
        }

    require_rpc()

    native_balance = await asyncio.to_thread(
        lambda: w3.eth.get_balance(
            account.address
        )
    )

    return {
        "configured": True,
        "address": account.address,
        "chain_id": CHAIN_ID,
        "native_balance": str(
            Web3.from_wei(
                native_balance,
                "ether",
            )
        ),
        "native_balance_wei": str(
            native_balance
        ),
        "note": (
            "Native ETH balance. ERC-20 balances "
            "are available from /wallet/token/{address}."
        ),
    }


@app.get("/wallet/token/{token_address}")
async def wallet_token_balance(
    token_address: str,
    _auth=Depends(verify_api_key),
):

    account = require_trading_wallet()

    if not Web3.is_address(token_address):
        raise HTTPException(
            status_code=400,
            detail="Invalid token address.",
        )

    balance = await token_balance(
        Web3.to_checksum_address(
            token_address
        ),
        account.address,
    )

    return {
        "wallet": account.address,
        "token": Web3.to_checksum_address(
            token_address
        ),
        "chain_id": CHAIN_ID,
        **balance,
    }


@app.post("/wallet/replace")
def replace_wallet(
    request: WalletImportRequest,
    _auth=Depends(verify_api_key),
):

    global TRADING_PRIVATE_KEY

    if not ALLOW_WALLET_IMPORT:
        raise HTTPException(
            status_code=403,
            detail=(
                "Wallet import is disabled. "
                "Configure a dedicated wallet through "
                "the environment instead."
            ),
        )

    try:

        account = Account.from_key(
            request.private_key.strip()
        )

    except Exception:

        raise HTTPException(
            status_code=400,
            detail="Invalid private key.",
        )

    TRADING_PRIVATE_KEY = (
        request.private_key.strip()
    )

    logger.warning(
        "Wallet replaced in memory: %s",
        account.address,
    )

    return {
        "configured": True,
        "address": account.address,
        "message": (
            "Wallet replaced in memory. "
            "Restarting restores the environment configuration."
        ),
    }


# ============================================================
# MARKET DISCOVERY
# ============================================================

@app.get("/search_coins")
async def search_coins(q: str):

    if not q.strip():
        raise HTTPException(
            status_code=400,
            detail="Provide a coin name or symbol.",
        )

    payload = await fetch_json(
        f"{GECKOTERMINAL_API}/search/pools",
        params={
            "query": q.strip(),
            "page": 1,
        },
        headers={
            "Accept": "application/json",
        },
    )

    results = []

    for item in payload.get(
        "data",
        [],
    )[:30]:

        attrs = (
            item.get("attributes") or {}
        )

        relationships = (
            item.get("relationships") or {}
        )

        network = (
            (
                relationships.get("network")
                or {}
            ).get("data")
            or {}
        ).get("id")

        results.append({
            "id": item.get("id"),
            "pool_address": attrs.get("address"),
            "pool_name": attrs.get("name"),
            "network": network,
            "price_usd": attrs.get(
                "base_token_price_usd"
            ),
            "price_change_24h": (
                attrs.get(
                    "price_change_percentage"
                ) or {}
            ).get("h24"),
            "volume_usd": (
                attrs.get("volume_usd")
            ),
            "liquidity_usd": (
                attrs.get("reserve_in_usd")
            ),
        })

    return {
        "query": q,
        "count": len(results),
        "results": results,
    }


@app.get("/crypto/trending")
async def trending():

    payload = await fetch_json(
        (
            f"{GECKOTERMINAL_API}"
            "/networks/base/trending_pools"
        ),
        params={
            "page": 1,
        },
        headers={
            "Accept": "application/json",
        },
    )

    return {
        "network": "base",
        "results": payload.get(
            "data",
            [],
        ),
    }


@app.get("/market/price/{token_address}")
async def market_price(
    token_address: str,
):

    if not Web3.is_address(token_address):
        raise HTTPException(
            status_code=400,
            detail="Invalid token address.",
        )

    price = await get_usd_price(
        Web3.to_checksum_address(
            token_address
        )
    )

    if price is None:
        raise HTTPException(
            status_code=404,
            detail="USD reference price unavailable.",
        )

    return {
        "token": Web3.to_checksum_address(
            token_address
        ),
        "price_usd": str(price),
        "network": "base",
        "source": "GeckoTerminal",
        "warning": (
            "Reference price only. Actual execution "
            "price and slippage may differ."
        ),
    }


# ============================================================
# SWAP QUOTES
# ============================================================

@app.post("/swap/quote")
async def swap_quote(
    request: QuoteRequest,
    _auth=Depends(verify_api_key),
):

    account = get_account()

    return await get_quote(
        request,
        taker=(
            account.address
            if account
            else None
        ),
    )


# ============================================================
# SWAP EXECUTION
# ============================================================

@app.post("/swap/execute")
async def swap_execute(
    request: ManualTradeRequest,
    _auth=Depends(verify_api_key),
):

    if not request.confirm:
        raise HTTPException(
            status_code=400,
            detail=(
                "Set confirm=true only after reviewing "
                "the trade details and understanding the risks."
            ),
        )

    async with trade_lock:

        return await execute_swap(
            request
        )


# ============================================================
# READ-ONLY PNL ACCOUNTING (missing fill data => None, never zero)
# ============================================================

@app.get("/portfolio/pnl")
def get_portfolio_pnl(_auth=Depends(verify_api_key)):
    from portfolio_pnl import summarize_trade_journal
    with get_db() as connection:
        rows = connection.execute("""
            SELECT status, tx_hash, receipt_status, block_number
            FROM trades
        """).fetchall()
    return summarize_trade_journal([dict(row) for row in rows])


# ============================================================
# TRADE HISTORY
# ============================================================

@app.get("/trades")
def get_trades(
    limit: int = 100,
    offset: int = 0,
    _auth=Depends(verify_api_key),
):

    limit = max(
        1,
        min(limit, 500),
    )

    offset = max(
        0,
        offset,
    )

    with get_db() as connection:

        total = connection.execute(
            "SELECT COUNT(*) AS total FROM trades"
        ).fetchone()["total"]

        rows = connection.execute(
            """
            SELECT *
            FROM trades
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (
                limit,
                offset,
            ),
        ).fetchall()

    return {
        "count": total,
        "limit": limit,
        "offset": offset,
        "trades": [
            dict(row)
            for row in rows
        ],
    }


@app.get("/trades/{trade_id}")
def get_trade(
    trade_id: int,
    _auth=Depends(verify_api_key),
):

    with get_db() as connection:

        row = connection.execute(
            """
            SELECT *
            FROM trades
            WHERE id = ?
            """,
            (trade_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Trade not found.",
        )

    return {
        "trade": dict(row),
    }


@app.get("/trading/status")
def trading_status(
    _auth=Depends(verify_api_key),
):

    daily_spend = get_daily_spend()

    return {
        "trading_enabled": TRADING_ENABLED,
        "wallet_configured": (
            get_account() is not None
        ),
        "rpc_connected": rpc_connected(),
        "chain_id": CHAIN_ID,
        "daily_spend_usd": str(
            daily_spend
        ),
        "max_daily_spend_usd": str(
            MAX_DAILY_SPEND_USD
        ),
        "max_trade_usd": str(
            MAX_TRADE_USD
        ),
        "max_slippage_bps": (
            MAX_SLIPPAGE_BPS
        ),
        "agents": {
            name: state["running"]
            for name, state in agent_state.items()
        },
        "message": (
            "Live execution is enabled."
            if TRADING_ENABLED
            else "Live execution is disabled."
        ),
    }


# ============================================================
# GROQ AI CHAT
# ============================================================

def groq_client():

    if not GROQ_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="GROQ_API_KEY is not configured.",
        )

    try:

        from groq import Groq

        return Groq(
            api_key=GROQ_API_KEY
        )

    except ImportError:

        raise HTTPException(
            status_code=503,
            detail=(
                "Install the Groq package: "
                "pip install groq"
            ),
        )


@app.post("/chat")
def chat(
    request: ChatRequest,
    _auth=Depends(verify_api_key),
):

    selected = next(
        (
            agent
            for agent in AGENTS
            if agent["name"] == request.agent
        ),
        None,
    )

    if selected is None:
        raise HTTPException(
            status_code=400,
            detail="Unknown agent.",
        )

    client = groq_client()

    messages = [
        {
            "role": "system",
            "content": (
                f"You are {selected['name']}, a crypto "
                "research agent for VILLAINTRADE. "
                f"Strategy: {selected['strategy']}. "
                f"{selected['description']} "
                "Explain the reasoning behind your analysis. "
                "Distinguish verified data from assumptions. "
                "Do not fabricate prices, balances, transactions, "
                "or execution results. "
                "Never request private keys or seed phrases. "
                "Never claim to have submitted a trade unless "
                "the backend confirms a transaction receipt. "
                "Your analysis is not a guarantee of profit."
            ),
        }
    ]

    for item in request.history[-12:]:

        role = item.get("role")

        content = item.get("content")

        if (
            role in {"user", "assistant"}
            and isinstance(content, str)
        ):

            messages.append({
                "role": role,
                "content": content[:2000],
            })

    messages.append({
        "role": "user",
        "content": request.message,
    })

    try:

        result = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.3,
            max_tokens=800,
        )

        reply = (
            result.choices[0].message.content
            or ""
        )

        return {
            "agent": request.agent,
            "reply": reply,
            "trade_executed": False,
        }

    except Exception as exc:

        # Never return provider response bodies: they can include supplied
        # user content, credentials, internal request details or stack traces.
        provider_status = getattr(exc, "status_code", None)
        if provider_status == 401:
            code, guidance = "GROQ_AUTH", "Groq rejected the configured API key."
        elif provider_status == 404:
            code, guidance = "GROQ_MODEL", "Model unavailable. Verify GROQ_MODEL for this account."
        elif provider_status == 429:
            code, guidance = "GROQ_RATE_LIMIT", "Groq rate limit reached. Retry later."
        elif isinstance(provider_status, int) and provider_status >= 500:
            code, guidance = "GROQ_PROVIDER", "Groq service unavailable."
        elif "timeout" in type(exc).__name__.lower():
            code, guidance = "GROQ_TIMEOUT", "Groq request timed out."
        else:
            code, guidance = "GROQ_FAILURE", "Check the local Groq configuration and server logs."
        logger.warning("Groq failure category=%s provider_http=%s", code, provider_status)
        raise HTTPException(status_code=502, detail={"code": code, "message": guidance}) from None


# ============================================================
# AGENT LISTING AND SETTINGS
# ============================================================

@app.get("/agents")
def list_agents(
    _auth=Depends(verify_api_key),
):

    results = []

    for agent in AGENTS:

        name = agent["name"]

        settings = agent_settings[name]

        results.append({
            **agent,
            **agent_state[name],
            "settings": {
                key: (
                    str(value)
                    if isinstance(
                        value,
                        Decimal,
                    )
                    else value
                )
                for key, value in settings.items()
            },
        })

    return {
        "agents": results,
    }


@app.post("/agents/{name}/settings")
def update_agent_settings(
    name: str,
    request: AgentSettings,
    _auth=Depends(verify_api_key),
):

    if name not in agent_settings:
        raise HTTPException(
            status_code=404,
            detail="Agent not found.",
        )

    if (
        request.trade_amount_usd
        > request.max_trade_usd
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Trade amount cannot exceed the "
                "configured maximum trade amount."
            ),
        )

    agent_settings[name] = {
        "trade_amount_usd": (
            request.trade_amount_usd
        ),
        "max_trade_usd": (
            request.max_trade_usd
        ),
        "interval_seconds": (
            request.interval_seconds
        ),
    }

    return {
        "agent": name,
        "settings": {
            key: (
                str(value)
                if isinstance(
                    value,
                    Decimal,
                )
                else value
            )
            for key, value in agent_settings[
                name
            ].items()
        },
    }


# ============================================================
# AGENT MONITORING
# ============================================================

async def agent_loop(name):

    """
    Monitoring-only agent.

    This loop records its activity and health.
    It does not automatically submit live trades.

    AI analysis alone is not a trading signal. An actual
    automated strategy needs validated market data, explicit
    entry/exit rules, position tracking, and independent
    risk controls.
    """

    logger.info(
        "Agent %s started.",
        name,
    )

    try:

        while agent_state[name]["running"]:

            state = agent_state[name]

            state["last_run"] = now_iso()

            state["last_action"] = "HOLD"

            state["last_message"] = (
                "Monitoring active. "
                "No automatic trade submitted."
            )

            state["cycles_completed"] += 1

            try:

                # Check the RPC without blocking the event loop.
                connected = await asyncio.to_thread(
                    rpc_connected
                )

                if not connected:

                    state["last_message"] = (
                        "Monitoring continues, but Base RPC "
                        "is unavailable. No trade was submitted."
                    )

                elif not ZEROX_API_KEY:

                    state["last_message"] = (
                        "RPC is available. 0x API key is "
                        "missing, so quotes are unavailable."
                    )

                else:

                    state["last_message"] = (
                        "RPC health checked. Agent is in "
                        "monitoring-only mode."
                    )

            except Exception as exc:

                logger.exception(
                    "Agent monitoring check failed: %s",
                    name,
                )

                state["errors"].append({
                    "timestamp": now_iso(),
                    "message": str(exc)[:300],
                })

                # Keep only the latest 50 errors.
                state["errors"] = (
                    state["errors"][-50:]
                )

            await asyncio.sleep(
                agent_settings[name][
                    "interval_seconds"
                ]
            )

    except asyncio.CancelledError:

        logger.info(
            "Agent %s cancelled.",
            name,
        )

        raise

    except Exception as exc:

        logger.exception(
            "Agent %s failed.",
            name,
        )

        agent_state[name]["errors"].append({
            "timestamp": now_iso(),
            "message": str(exc)[:300],
        })

    finally:

        agent_state[name]["running"] = False

        current_task = agent_tasks.get(
            name
        )

        if (
            current_task
            is asyncio.current_task()
        ):
            agent_tasks.pop(
                name,
                None,
            )

        logger.info(
            "Agent %s stopped.",
            name,
        )


# ============================================================
# AGENT CONTROLS
# ============================================================

@app.post("/agents/{name}/start")
async def start_agent(
    name: str,
    _auth=Depends(verify_api_key),
):

    if name not in agent_state:
        raise HTTPException(
            status_code=404,
            detail="Agent not found.",
        )

    existing = agent_tasks.get(
        name
    )

    if (
        existing
        and not existing.done()
    ):

        return {
            "agent": name,
            "running": True,
            "message": "Agent is already running.",
        }

    agent_state[name]["running"] = True

    task = asyncio.create_task(
        agent_loop(name),
        name=f"villaintrade-agent-{name}",
    )

    agent_tasks[name] = task

    return {
        "agent": name,
        "running": True,
        "message": (
            "Agent started in monitoring-only mode. "
            "It will not submit live trades."
        ),
    }


@app.post("/agents/{name}/stop")
async def stop_agent(
    name: str,
    _auth=Depends(verify_api_key),
):

    if name not in agent_state:
        raise HTTPException(
            status_code=404,
            detail="Agent not found.",
        )

    agent_state[name]["running"] = False

    task = agent_tasks.get(
        name
    )

    if task and not task.done():

        task.cancel()

        await asyncio.gather(
            task,
            return_exceptions=True,
        )

    return {
        "agent": name,
        "running": False,
        "message": "Agent stopped.",
    }


@app.post("/agents/start-all")
async def start_all_agents(
    _auth=Depends(verify_api_key),
):

    started = []

    for agent in AGENTS:

        name = agent["name"]

        existing = agent_tasks.get(
            name
        )

        if (
            existing
            and not existing.done()
        ):
            continue

        agent_state[name]["running"] = True

        task = asyncio.create_task(
            agent_loop(name),
            name=f"villaintrade-agent-{name}",
        )

        agent_tasks[name] = task

        started.append(name)

    return {
        "message": (
            "Monitoring agents started."
        ),
        "started": started,
        "agents": {
            name: state["running"]
            for name, state in agent_state.items()
        },
    }


@app.post("/agents/stop-all")
async def stop_all_agents(
    _auth=Depends(verify_api_key),
):

    tasks = []

    for name in agent_state:

        agent_state[name]["running"] = False

        task = agent_tasks.get(
            name
        )

        if task and not task.done():

            task.cancel()

            tasks.append(
                task
            )

    if tasks:

        await asyncio.gather(
            *tasks,
            return_exceptions=True,
        )

    return {
        "message": "All monitoring agents stopped.",
        "agents": {
            name: state["running"]
            for name, state in agent_state.items()
        },
    }


# ============================================================
# OPTIONAL RECEIPT REFRESH
# ============================================================

@app.post("/trades/{trade_id}/refresh")
async def refresh_trade(
    trade_id: int,
    _auth=Depends(verify_api_key),
):

    require_rpc()

    with get_db() as connection:

        row = connection.execute(
            """
            SELECT *
            FROM trades
            WHERE id = ?
            """,
            (trade_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Trade not found.",
        )

    trade = dict(row)

    tx_hash = trade.get(
        "tx_hash"
    )

    if not tx_hash:

        return {
            "trade_id": trade_id,
            "status": trade["status"],
            "message": (
                "No transaction hash is recorded."
            ),
        }

    try:

        receipt = await asyncio.to_thread(
            lambda: w3.eth.get_transaction_receipt(
                tx_hash
            )
        )

    except Exception:

        return {
            "trade_id": trade_id,
            "status": "pending",
            "tx_hash": tx_hash,
            "message": (
                "No receipt is currently available. "
                "The transaction may still be pending."
            ),
        }

    status = int(
        receipt["status"]
    )

    block_number = int(
        receipt["blockNumber"]
    )

    if status == 1:

        new_status = "confirmed"

    else:

        new_status = "failed"

    update_trade(
        trade_id,
        status=new_status,
        tx_hash=tx_hash,
        receipt_status=status,
        block_number=block_number,
        error=(
            None
            if status == 1
            else "Transaction reverted."
        ),
    )

    return {
        "trade_id": trade_id,
        "status": new_status,
        "tx_hash": tx_hash,
        "receipt_status": status,
        "block_number": block_number,
    }


# ============================================================
# END
# ============================================================

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(
        "main:app",
        host=os.getenv(
            "HOST",
            "127.0.0.1",
        ),
        port=int(
            os.getenv(
                "PORT",
                "8000",
            )
        ),
        reload=False,
    )


# Desktop R1: authenticated read-only Research30 integration.
from desktop_routes import router as desktop_router
app.include_router(desktop_router)
