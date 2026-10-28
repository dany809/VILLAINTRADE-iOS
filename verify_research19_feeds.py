"""Read-only public Research30 feed acceptance; never opens a study database."""
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from research30_resilient.feeds import client_factory, discover, quote_batches


async def main():
    report = {
        "checked_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Actual public HTTP reads through Research30 adapters; no journal opened",
        "study_database_touched": False,
        "financial_transactions": 0,
        "checks": [],
    }
    async with client_factory() as client:
        profiles, errors = await discover(client, maximum=60)
        report["checks"].append({
            "name": "Solana token discovery", "provider": "DexScreener",
            "passed": bool(profiles), "tokens_found": len(profiles), "errors": errors,
            "sample_mints": list(profiles)[:3],
            "bias": "Profile, paid-boost and community-takeover listings are promotional selection, not an unbiased token universe.",
        })
        if any(e in ("RATE_LIMIT", "ACCESS_REJECTED") for e in errors.values()):
            report["checks"].append({"name": "Public token quote", "passed": False,
                "skipped": True, "reason": "Provider access/rate denial; no additional request attempted."})
        else:
            mint = "So11111111111111111111111111111111111111112"
            quotes, quote_errors = await quote_batches(client, [mint])
            report["checks"].append({
                "name": "Public wrapped-SOL token quote", "mint": mint,
                "passed": mint in quotes, "errors": quote_errors,
                "observation": asdict(quotes[mint]) if mint in quotes else None,
                "timestamp_note": "seen_utc is HTTP receipt time, not a verified market-event timestamp.",
            })
    report["all_checks_passed"] = all(c["passed"] for c in report["checks"])
    destination = Path(__file__).resolve().parent / "docs" / "RESEARCH19_LIVE_FEED_CHECK.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
