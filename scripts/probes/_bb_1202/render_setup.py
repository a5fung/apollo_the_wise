import asyncio
from agents.market_intelligence.db import get_ticker_setup_timeline
from agents.market_intelligence.agent import _condense_setup_timeline
async def main():
    r = await get_ticker_setup_timeline("BB", 180)
    print("\n".join(_condense_setup_timeline(r["events"])))
asyncio.run(main())
