"""A blank yfinance quarter (NaN) must score as missing, not as 'low growth'.

SITM 11-06 (+257%), FLEX 10-28, MKSI, MTSI, CECO, CVCO scored revenue 1 of 5: NaN is truthy, so
NaN growth flowed into NaN acceleration and `score_axis_1_revenue` fell through to its lowest
branch. Blank = missing routes through the signed 'acceleration unknown' path."""
import sys
import types

import pandas as pd

from agents.market_intelligence.catalyst_rubric import score_axis_1_revenue
from agents.market_intelligence.catalyst_rubric_runtime import _augment_with_yfinance_historical


def _frame(rev, eps):
    cols = pd.date_range("2025-01-01", periods=len(rev), freq="QS")[::-1]
    return pd.DataFrame([rev, eps], index=["Total Revenue", "Diluted EPS"], columns=cols)


def test_blank_newest_quarter_leaves_acceleration_unknown_and_scores_as_unknown(monkeypatch):
    nan = float("nan")
    qf = _frame([nan, 120, 110, 100, 90, 80, 70, 60], [nan, 0.5, 0.4, 0.3, 0.2, 0.2, 0.1, 0.1])
    fake = types.SimpleNamespace(Ticker=lambda t: types.SimpleNamespace(quarterly_financials=qf))
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    deltas = {"rev_yoy_q0": 2.57, "rev_yoy_q1": None, "rev_accel": None,
              "eps_yoy_q0": None, "eps_yoy_q1": None, "eps_accel": None}
    out = _augment_with_yfinance_historical("SITM", deltas)
    assert out["rev_yoy_q1"] is None and out["rev_accel"] is None
    assert out.get("eps_yoy_q1") is None
    a1 = score_axis_1_revenue(out)
    assert a1["score"] == 4 and "accel unknown" in a1["reason"]


def test_a_full_history_still_measures_acceleration(monkeypatch):
    qf = _frame([200, 120, 110, 100, 100, 80, 70, 60], [1, 0.5, 0.4, 0.3, 0.2, 0.2, 0.1, 0.1])
    fake = types.SimpleNamespace(Ticker=lambda t: types.SimpleNamespace(quarterly_financials=qf))
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    deltas = {"rev_yoy_q0": 0.27, "rev_yoy_q1": None, "rev_accel": None,
              "eps_yoy_q0": None, "eps_yoy_q1": None, "eps_accel": None}
    out = _augment_with_yfinance_historical("X", deltas)
    assert out["rev_yoy_q1"] == 1.0 and abs(out["rev_accel"] - (0.27 - 1.0)) < 1e-9
