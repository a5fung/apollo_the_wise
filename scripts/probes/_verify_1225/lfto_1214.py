"""Local, no database: would the 5-minute flag-break scan have fired on LFTO, 2026-12-14? (Yahoo 1-minute bars)"""
import yfinance as yf
BASE, ADV = 27.49, 2428198
d = yf.Ticker("LFTO").history(start="2026-12-14", end="2026-12-15", interval="1m", prepost=True).tz_convert("America/New_York")
pre = int(d.between_time("04:00", "09:29").Volume.sum()); r = d.between_time("09:30", "15:59")
print("bars", len(r), "premarket vol", pre, "regular vol", int(r.Volume.sum()), "first over", r[r.High > BASE].index.min())
best = 0
for h in range(9, 16):
    for m in range(0, 60, 5):
        k = (h - 9) * 60 + m - 30
        if not 5 <= k <= 385: continue
        x = r[r.index < f"2026-12-14 {h:02d}:{m:02d}:00-05:00"]
        if x.empty: continue
        px = x.Close.iloc[-1]; v = int(x.Volume.sum()); pace = v * 390 / k / ADV; pp = (v + pre) * 390 / k / ADV
        if px > BASE:
            best = max(best, pp); print(f"{h:02d}:{m:02d} price {px:.2f} pace {pace:.2f} with premarket {pp:.2f}", "FIRE" if pp >= 1 else "")
print("best pace while over the high", round(best, 3))
