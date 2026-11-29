# Read-only check of the code deployed 11-29 00:05 ET, on real data. No writes.
import asyncio, json, time
from datetime import date, timedelta
from collections import Counter
from agents.market_intelligence import ep_detector as ep
from agents.market_intelligence import health_checks as hc
from agents.market_intelligence.collector import et_today
from agents.market_intelligence.db import get_pool
from agents.market_intelligence.trading_calendar import previous_trading_day

async def main():
    out = {}
    snaps = await ep.get_snapshot_all(caller="deployed_check_1129")
    pool = await get_pool()
    async with pool.acquire() as c:
        await c.execute("SET default_transaction_read_only = on")
        ns = {r["ticker"] for r in await c.fetch("SELECT ticker FROM mi_security_types WHERE security_type NOT IN ('CS','ADRC')")}
        ks = {r["ticker"] for r in await c.fetch("SELECT ticker FROM mi_security_types WHERE security_type IN ('CS','ADRC')")}
        # monitor helpers, real bound parameters, the span the 17:30 run uses
        day = date(2026, 11, 27)
        span_start = day - timedelta(days=hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS - 1)
        sup, gap, cs = await hc._lattice_supply_read(c, span_start, day)
        br = await hc._lattice_prev_close_breach_days(c, span_start, day)
        out["monitor"] = {"supply_days": len(sup), "supply_1123": sup.get(date(2026,11,23)),
                          "gap_1123": gap.get(date(2026,11,23)), "cs_1123": cs.get(date(2026,11,23)),
                          "breach": {str(k): v for k, v in (br or {}).items()}}
    out["skip_counts"] = dict(Counter(ep._candidate_skip(t, ks, ns) or "kept" for t in snaps))
    today = et_today(); fd = previous_trading_day(today)
    rows = ep._prev_close_fill_targets(snaps, ks, ns)
    t0 = time.monotonic()
    patched, counts = await ep._fill_missing_prev_closes(rows, today, fd)
    out["fill"] = {"targets": len(rows), "counts": counts, "patched": len(patched),
                   "cold_s": round(time.monotonic() - t0, 2),
                   "state_keys": sorted(ep._prev_close_fill_state.keys())}
    print(json.dumps(out, default=str))
asyncio.run(main())
