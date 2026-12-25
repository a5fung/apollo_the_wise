"""Local, no database. If a day ends with R x normal volume and the close is over the flag high, how often had the
5-minute scan's last look (15:55 ET, pace = volume so far x 390/385) already reached normal volume?
Universe: every ticker that was a watchable flag or an EP-type mover in our saved lists is not needed - the share of a
day's volume done by 15:55 is a market fact, so a spread of 90 mid-size, liquid names over 60 days is used."""
import yfinance as yf, numpy as np
T = """KOD REPL FIGS LFTO VRDN CBIO SMMT XNCR CRWD OKTA SNOW RBRK XMTR NET SHOP AMC NAVN ETON AXGN FFIV PINS XENE APEI MRNA ENTG
CBRL KYMR KSS QLYS TTWO ARQT APP IOVA CDNA RIOT CORZ MARA CLSK HUT IREN HIMS CELH ELF DUOL SOFI AFRM UPST HOOD RKLB ASTS LUNR ACHR
JOBY IONQ RGTI QBTS SOUN BBAI AI PATH TOST CAVA SG WING BROS ANF URBN GAP AEO CROX DECK ONON SMCI VRT CRDO ALAB AAOI LITE COHR
VKTX CRSP NTLA BEAM TGTX INSM EXAS NTRA GH TWST PACB RXRX""".split()
m = yf.download(T, period="60d", interval="5m", prepost=True, group_by="ticker", progress=False, threads=8)
d = yf.download(T, period="6mo", interval="1d", group_by="ticker", progress=False, threads=8, auto_adjust=False)
share, up = [], []
for t in T:
    try:
        x = m[t].dropna(subset=["Close"]).tz_convert("America/New_York"); dd = d[t].dropna(subset=["Close"])
    except Exception: continue
    adv = dd.Volume.shift(1).rolling(20).median()
    for day, g in x.groupby(x.index.date):
        k = [i for i in dd.index if i.date() == day]
        if not k or not dd.Volume[k[0]] or not adv[k[0]] > 0: continue
        if len(g.between_time("09:30", "15:59")) < 70: continue
        by = g[g.index.strftime("%H:%M") < "15:55"].Volume.sum()
        R = dd.Volume[k[0]] / adv[k[0]]; pace = by * 390 / 385 / adv[k[0]]
        share.append((R, pace, by / dd.Volume[k[0]]))
a = np.array(share); print("ticker-days", len(a), "share by 15:55 p1/p5/p25/median", np.percentile(a[:, 2], [1, 5, 25, 50]).round(3))
for lo, hi in [(1, 1.1), (1.1, 1.25), (1.25, 1.35), (1.35, 1.5), (1.5, 1.75), (1.75, 2), (2, 99)]:
    s = a[(a[:, 0] >= lo) & (a[:, 0] < hi)]
    print(f"day ended {lo}-{hi}x normal: n {len(s):4d}  scan would have seen normal volume by 15:55: {100 * (s[:, 1] >= 1).mean():.1f}%")
