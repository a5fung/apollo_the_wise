"""#790 research readings in `breakout_v1`: a FLAT BASE and the WEEKLY bars (2026-12-04).

His 2026-12-02 correction on BB ("local tops and bottoms forming as clean flat base ... it's not erratic") and his
follow-up ("investigate looking at different timeframes to spot patterns"). The readings are PURE and OFF: `v1_gates`
does not compute them, so the nightly list and the paper buy rule are byte-identical. Scored on the fixed scoreboard
in `scripts/probes/_790_flat_base_1204/` (docs/setups/consolidation_breakout.md test log 2026-12-04).
"""
from __future__ import annotations

import csv
import gzip
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from agents.market_intelligence import breakout_v1 as bv
from agents.market_intelligence import consolidation_breakout as cb

FX = Path(__file__).parent / "fixtures" / "qm_breakout_scorecard"


def _psv(name):
    rows = [ln.strip().split("|") for ln in open(FX / name) if ln[:2] == "20"]
    ds = [date.fromisoformat(r[0]) for r in rows]
    o, h, l, c = (np.array([float(r[k]) for r in rows]) for k in (1, 2, 3, 4))
    return ds, o, h, l, c


def _sessions(n, start=date(2024, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _rectangle(n=80, top=10.0, bottom=9.0, period=10):
    """An even flat rectangle: a triangle wave between `bottom` and `top` (period sessions), each bar 1% wide."""
    t = np.arange(n)
    mid = bottom + (top - bottom) * (1 - np.abs((t % period) / (period / 2) - 1))
    h, l = mid * 1.005, mid * 0.995
    return _sessions(n), mid, h, l, mid


# ── the flat reading ─────────────────────────────────────────────────────────────────────────
def test_an_even_flat_rectangle_reads_flat_but_not_narrow():
    """The defect he named: even swings read ~1.0 on the shrink ratio, so a clean flat base never passes narrow."""
    ds, o, h, l, c = _rectangle()
    D = len(h) - 1
    assert bv.swings_shrink_ratio(h, l, D) > 0.9 and not bv.narrow_reading(h, l, D)["pass"]
    m = bv.flat_base_measure(h, l, c, D, 40)
    assert m["n_hi"] >= 2 and m["n_lo"] >= 2
    assert m["hi_band"] < 0.1 and m["lo_band"] < 0.1             # tops all at ~10.05, bottoms all at ~8.955
    assert bv.flat_base_pass(m, 0.5)


def test_rising_tops_or_falling_bottoms_are_not_flat():
    ds, o, h, l, c = _rectangle()
    drift = np.linspace(1.0, 1.25, len(h))                       # a 25% rising channel: tops spread far beyond the band
    m = bv.flat_base_measure(h * drift, l * drift, c * drift, len(h) - 1, 40)
    assert m["hi_band"] > 3 and not bv.flat_base_pass(m, 2.0)


def test_unscored_is_not_flat():
    ds, o, h, l, c = _rectangle()
    assert bv.flat_base_measure(h, l, c, 30, 40) is None          # fewer than 40 bars to D
    assert bv.flat_base_pass(None, 99) is False
    line = np.linspace(10, 20, 80)                                 # a straight line: no swing points
    m = bv.flat_base_measure(line * 1.01, line * 0.99, line, 79, 40)
    assert m["n_hi"] < 2 and not bv.flat_base_pass(m, 99)
    bad = l.copy(); bad[70] = 0.0                                  # a non-finite log low in the window
    assert bv.flat_base_measure(h, bad, c, 79, 40) is None


def test_the_band_unit_is_adr20_and_the_band_is_inclusive():
    ds, o, h, l, c = _rectangle()
    jit = 1 + 0.01 * np.sin(np.arange(len(h)))                     # tops / bottoms a little uneven: bands > 0
    h, l, c = h * jit, l * jit, c * jit
    D = len(h) - 1
    m = bv.flat_base_measure(h, l, c, D, 40)
    assert m["hi_band"] > 0 and m["lo_band"] > 0
    assert m["adr"] == pytest.approx(float(((h[D - 19:D + 1] - l[D - 19:D + 1]) / c[D - 19:D + 1]).mean()))
    edge = max(m["hi_band"], m["lo_band"])
    assert bv.flat_base_pass(m, edge) and not bv.flat_base_pass(m, edge * 0.999)


# ── the weekly bars ─────────────────────────────────────────────────────────────────────────
def test_weekly_bars_group_iso_weeks_and_the_last_week_is_partial_to_d():
    ds = _sessions(12)                                              # Mon 2024-01-01 .. Tue 2024-01-16
    o = np.arange(12, dtype=float) + 100; h = o + 1; l = o - 1; c = o + 0.5
    wo, wh, wl, wc, wk = bv.weekly_bars(ds, o, h, l, c, 11)
    assert len(wh) == 3 and wk[-1] == tuple(ds[11].isocalendar()[:2])
    assert (wo[0], wh[0], wl[0], wc[0]) == (100, 105, 99, 104.5)   # Mon..Fri of week 1
    assert (wo[2], wh[2], wl[2], wc[2]) == (110, 112, 109, 111.5)  # Mon + Tue of week 3 (partial)


def test_weekly_readings_read_no_bar_after_d():
    ds, o, h, l, c = _psv("bb_bars_2026-12-01.psv")
    D = ds.index(date(2026, 11, 25))                                 # a Wednesday: its week is partial
    before = bv.weekly_readings(ds, o, h, l, c, D, 12)
    h2, l2, c2 = h.copy(), l.copy(), c.copy()
    h2[D + 1:] *= 3; l2[D + 1:] *= 0.3; c2[D + 1:] *= 2               # wreck every bar after D
    assert bv.weekly_readings(ds, o, h2, l2, c2, D, 12) == before
    assert bv.weekly_bars(ds, o, h, l, c, D)[1][-1] == h[ds.index(date(2026, 11, 23)):D + 1].max()


def test_swings_shrink_ratio_k_equals_the_live_reading_at_the_live_settings():
    buys = list(csv.DictReader(open(FX / "buys.tsv"), delimiter="\t"))
    by = defaultdict(list)
    with gzip.open(FX / "bars.psv.gz", "rt") as f:
        for r in csv.DictReader(f, delimiter="|"):
            by[r["eid"]].append(r)
    n = 0
    for r in buys:
        rr = sorted(by[r["eid"]], key=lambda x: x["date"])
        h = np.array([float(x["h"]) for x in rr]); l = np.array([float(x["l"]) for x in rr])
        D = [x["date"] for x in rr].index(r["D"])
        assert bv.swings_shrink_ratio_k(h, l, D, bv.NARROW_WINDOW, bv.SWING_K) == bv.swings_shrink_ratio(h, l, D)
        n += 1
    assert n == 269


# ── OFF in the live path ─────────────────────────────────────────────────────────────────────
def test_the_readings_are_not_in_any_gate_list_and_v1_gates_does_not_compute_them(monkeypatch):
    for name in ("flat", "flat_base", "weekly"):
        assert name not in bv.GATES and name not in bv.CONTEXT_GATES and name not in bv.SHAPE_GATES
    called = []
    for fn in ("flat_base_measure", "flat_base_pass", "weekly_bars", "weekly_readings", "swings_shrink_ratio_k"):
        monkeypatch.setattr(bv, fn, lambda *a, _n=fn, **k: called.append(_n))
    ds, o, h, l, c = _psv("vor_bars_2026-11-24.psv")
    b = cb.daily_bars_from_arrays(ds, o, h, l, c, [1e6] * len(ds))
    g = bv.v1_gates(b, len(ds) - 1, rs_best=99.0, raw_close=float(c[-1]))
    assert called == [] and not any("flat" in k or "weekly" in k for k in g)


# ── the labelled charts (read AFTER the band was chosen on the scoreboard; never used to choose it) ──────────
def test_bb_2026_12_01_bridge_narrow_0_96():
    ds, o, h, l, c = _psv("bb_bars_2026-12-01.psv")
    D = ds.index(date(2026, 12, 1))
    assert round(bv.swings_shrink_ratio(h, l, D), 2) == 0.96          # prod's recorded 12-02 reading: 0.96 > 0.60


def test_bb_2026_12_01_reads_flat_at_the_chosen_cell():
    """The cell chosen on the scoreboard's plateau (daily, 40 sessions, band 2.5 ADR20 — score.out.txt), read after
    the choice: BB's two swing highs sit 0.38 ADR apart and its three swing lows 0.59 — a clean flat base."""
    ds, o, h, l, c = _psv("bb_bars_2026-12-01.psv")
    D = ds.index(date(2026, 12, 1))
    m = bv.flat_base_measure(h, l, c, D, 40)
    assert (m["n_hi"], m["n_lo"]) == (2, 3)
    assert round(m["hi_band"], 2) == 0.38 and round(m["lo_band"], 2) == 0.59
    assert bv.flat_base_pass(m, 2.5) and not bv.narrow_reading(h, l, D)["pass"]


def test_vor_his_wide_flat_range_also_reads_flat_at_the_chosen_cell():
    """THE FINDING, pinned so it is never silently "fixed": VOR (his "a wide flat range", a negative) reads flat at
    band 2.5 on every listed night — its swing highs sit ~1.45 ADR apart, so the band alone does not tell his
    BB from his VOR at the chosen width. No second knob was added; it is reported to him."""
    ds, o, h, l, c = _psv("vor_bars_2026-11-24.psv")
    for n in ("2026-11-13", "2026-11-20", "2026-11-23", "2026-11-24"):
        m = bv.flat_base_measure(h, l, c, ds.index(date.fromisoformat(n)), 40)
        assert bv.flat_base_pass(m, 2.5) and m["hi_band"] > 1.4, n
