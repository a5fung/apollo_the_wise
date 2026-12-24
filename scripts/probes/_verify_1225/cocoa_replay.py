"""Local, no database: what cocoa (close set-up, short) would have read on 12-24 had its prices loaded."""
from datetime import date
from agents.market_intelligence import cot_family as c
D = date(2026, 12, 24)
ms = sorted(c._with_peers({"cocoa": ("short", "close")}))
z = {}; feat = None
for m in ms:
    t = c.ticker_of(m)
    b = c.fetch_daily_bars(t)
    try: mn = c.fetch_minute_bars(t)
    except Exception as e: mn = []; print(m, "minutes failed", type(e).__name__)
    f = c.close_feat(b, mn, D, m)
    print(m, t, "daily bars", len(b), "last", b[-1][0] if b else None, "z", round(f["z"], 3) if f else None, f and f["close_source"])
    if f: z[m] = f["z"]
    if m == "cocoa": feat = f
print("cocoa reading:", feat)
print("alert with no news event:", c.detect("cocoa", "short", feat, [], z) if feat else "no reading")
