import asyncio, json, importlib.util, sys
from agents.market_intelligence import ep_detector as new
from agents.market_intelligence.db import get_pool
spec = importlib.util.spec_from_file_location("ep_old", "/app/ep_old_45270a4a.py"); old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
async def main():
    snaps = await new.get_snapshot_all(caller="cmp_1129")
    pool = await get_pool()
    async with pool.acquire() as c:
        ns = {r["ticker"] for r in await c.fetch("SELECT ticker FROM mi_security_types WHERE security_type NOT IN ('CS','ADRC')")}
        ks = {r["ticker"] for r in await c.fetch("SELECT ticker FROM mi_security_types WHERE security_type IN ('CS','ADRC')")}
    a = set(old._prev_close_fill_targets(snaps, ks, ns)); b = set(new._prev_close_fill_targets(snaps, ks, ns))
    print(json.dumps({"snapshot_rows": len(snaps), "old": len(a), "new": len(b), "only_old": sorted(a-b)[:20], "only_new": sorted(b-a)[:20]}))
asyncio.run(main())
