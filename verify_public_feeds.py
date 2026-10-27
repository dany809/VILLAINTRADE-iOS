"""Read-only public connectivity/research check. Never imports execution code."""
import asyncio
import json
import time
from pathlib import Path
from vtcore.market import MarketService
from vtcore.brokers import SolanaReadOnly
from vtcore.backtest import backtest


async def verify(output):
    service = MarketService()
    results = {"checked_at": time.time(), "transactions_submitted": False, "checks": {}}

    async def check(name, operation):
        try:
            value = await asyncio.wait_for(operation, timeout=20)
            results["checks"][name] = {"status": "passed", "data": value}
            return value
        except Exception as exc:
            results["checks"][name] = {"status": "unavailable", "error_type": type(exc).__name__, "message": "Public provider request did not complete successfully; no live data is claimed for this check."}
            return None

    _, candles, _, _ = await asyncio.gather(
        check("kraken_ticker", service.quote("crypto", "SOLUSD")),
        check("kraken_ohlcv", service.candles("crypto", "SOLUSD", "5m", 720)),
        check("solana_pool_snapshot", service.quote("crypto", "So11111111111111111111111111111111111111112")),
        check("public_solana_rpc", SolanaReadOnly().account("11111111111111111111111111111111")))
    if candles:
        try:
            results["historical_research"] = backtest(candles, {"higher_factor": 12, "lower_interval_seconds": 300, "fee_bps": 26, "spread_bps": 10, "slippage_bps": 10, "strategy": {"market": "crypto"}})
            results["historical_research"]["provenance"] = {"source": "kraken-public", "symbol": "SOLUSD", "timeframe": "5m", "fetched_at": time.time(), "costs": "Explicit conservative research assumptions; no actual account fee schedule supplied", "edge_established": False}
        except Exception as exc:
            results["historical_research"] = {"status": "unavailable", "error_type": type(exc).__name__, "edge_established": False}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"checks": {k:v["status"] for k,v in results["checks"].items()}, "report": str(output), "transactions_submitted": False}))


if __name__ == "__main__":
    asyncio.run(verify(Path(__file__).resolve().parent / "docs" / "PUBLIC_FEED_VERIFICATION.json"))
