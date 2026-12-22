"""WIDE frame (his "ok" 2026-12-21): every candidate day of the older store, not only his 156 call days. Era-A driver that NEVER opens apollo_data/cb702/ (the store that holds 2025-26 rows).

Same engine as rows 0 / S1 (`_705_qm_replay_1023/01_replay.py`: walk_event, make_trade, simulate, imported). His 236 calls come from the repo
file `_scoreboard_s1_1129/his_calls_on_our_list.tsv` instead of the stream-label files, every bar from cb702_pre_v2 (2016-01-04 .. 2022-06-30).
Any open() under /cb702/ raises."""
import bisect, builtins, csv, gzip, importlib.util, io, os, sys
from datetime import date
SEALED = "/apollo_data/cb702/"
def _deny(p):
    if isinstance(p, (str, bytes, os.PathLike)) and SEALED in os.path.abspath(os.fsdecode(p)) + "/":
        raise PermissionError(f"sealed store: {p}")
_open, _io_open, _gz = builtins.open, io.open, gzip.open
def _w(f):
    def g(p, *a, **k):
        _deny(p); return f(p, *a, **k)
    return g
builtins.open, io.open, gzip.open = _w(_open), _w(_io_open), _w(_gz)
sys.addaudithook(lambda ev, a: _deny(a[0]) if ev == "open" and a else None)   # C-level opens too (pandas, numpy)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
S1DIR = os.path.join(REPO, "scripts/probes/_scoreboard_s1_1129")
def _load(p, n):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); sys.modules[n] = m; s.loader.exec_module(m); return m
S1 = _load(os.path.join(S1DIR, "s1_run.py"), "s1_run_mod")
A, AR, cb = S1.A, S1.AR, S1.cb

def tsv(p):
    with open(p) as fh: return list(csv.DictReader(fh, delimiter="\t"))

def load(years=None, days_in=None):
    """S for EVERY candidate day of the older store (the wide frame). years = keep only these years of E; days_in = only these E dates."""
    his = {(r["ticker"], r["E"]) for r in tsv(os.path.join(S1DIR, "his_calls_on_our_list.tsv"))}
    assert len(his) == 236
    cand, _ = A.read_tsv(A.FILES["cand_A"], A.CAND_COLS, keep=A.cand_keep_A)
    evs, seen = [], set()
    for r in cand.itertuples(index=False):
        k = (r.ticker, r.E)
        if k in seen or (years is not None and int(r.E[:4]) not in years) or (days_in is not None and r.E not in days_in): continue
        seen.add(k)
        evs.append(A.Event(era="A", ticker=r.ticker, D=r.D, E=r.E, base_id=r.base_id, retrigger=int(r.retrigger), pivot=float(r.pivot),
                           adr20=float(r.adr20), his=k in his, ctl=k not in his, year=int(r.E[:4]), month=r.E[:7], early_close=r.E in A.EARLY_CLOSE))
    if years is None and days_in is None: assert sum(e.his for e in evs) == 236
    DA, info = A.load_daily_subset(A.FILES["export_A"], keep={e.ticker for e in evs} | {"QQQ"})
    assert DA.cal[-1].isoformat() == S1.SEAL
    done, _ = A.load_done(A.FILES["done_A"]); guard = AR.load_breaks(A.FILES["guard_A"]); files = AR.minute_date_files(A.MINUTES["A"])
    S1.stamp_event_facts(evs, DA, guard, done, files, AR.bars_for(DA, DA.tid["QQQ"]))
    return dict(evs=evs, extras=[], Ds={"A": DA, "B": None}, guards={"A": guard, "B": {}}, files={"A": files, "B": {}})

def account(S, keys_trades, start_E):
    cal = S["Ds"]["A"].cal
    return A.simulate(keys_trades, A.PRIMARY_CONFIG, cal, bisect.bisect_left(cal, date.fromisoformat(start_E)))
