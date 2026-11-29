"""#736 (2026-11-28) — OFFLINE replay of the catalyst-tier monitor's trigger (b)
('high_conversion_drop') over every day 2026-08-24..2026-11-27, under the rule as shipped
(OLD) and the candidate fixes. $0, no DB: reads history.out / breach.out (read-only prod
pulls, see history.sql / breach.sql) and IMPORTS the monitor's own pure helpers
(_lattice_era_windows, _evaluate_lattice_high_drop, the window constants) so the replay
cannot drift from the code it is replaying.

  OLD      supply = every ticker past the floors (funds/ETFs included)        [supply_all]
  NEW-A    supply = CS/ADRC only, untyped excluded                            [supply_stock]
  NEW-B    drop days with SPY open gap >= +2% from numerator AND denominator
  NEW-C    drop #736 breach days (ep_candidate_parse_error, >= 1000 rows prev_close missing)
  NEW-ALL  A + B + C

Run:  python scripts/probes/_lattice_fix_1128/replay.py   (writes replay_out.md beside it)
"""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from agents.market_intelligence import health_checks as hc  # noqa: E402

SPY_GAP_EXCLUDE_PCT = 2.0
BREACH_MIN_ROWS = 1000
# MIN(scan_date) WHERE live_side='lattice' — health_checks.py's own #666 note: "148
# live_side='lattice' rows in the table's history (2026-08-24 onward)". 08-22 (the hardcoded
# fallback, a Saturday) yields identical windows.
FLIP_DATE = date(2026, 8, 24)
START, END = date(2026, 8, 24), date(2026, 11, 27)


def _parse():
    supply, alerts, pages, section = {}, {}, [], ""
    for line in (HERE / "history.out").read_text().splitlines():
        if line.startswith("==="):
            section = line
            continue
        p = line.split("|")
        if not re.match(r"\d{4}-\d{2}-\d{2}", p[0]):
            continue
        if "per-day history" in section:
            supply[date.fromisoformat(p[0])] = {
                "rows": int(p[1]), "all": int(p[2]), "stock": int(p[3]),
                "untyped": int(p[4]), "spy": float(p[5]), "qqq": float(p[6])}
        elif "live alerts" in section:
            alerts[date.fromisoformat(p[0])] = (int(p[1]), int(p[2]))
        elif "pages" in section:
            pages.append((date.fromisoformat(p[0][:10]), p[2].split(": ", 1)[1]))
    breach = {}
    for line in (HERE / "breach.out").read_text().splitlines():
        p = line.split("|")
        m = re.search(r"(\d+) with prev_close 0/missing", p[2]) if len(p) == 3 else None
        if m:
            breach[date.fromisoformat(p[0])] = int(m.group(1))
    return supply, alerts, pages, breach


def evaluate(day, supply, alerts, breach, *, stock_only, drop_spy, drop_breach):
    """Trigger (b) exactly as run_catalyst_lattice_monitor computes it (health_checks.py
    ~5690-5725), with the candidate exclusions applied the way an unmeasured day already is."""
    recent_td, prior_td, scoped = hc._lattice_era_windows(day, FLIP_DATE)
    if not (recent_td and prior_td):
        return None, "no windows"
    if scoped and len(recent_td) < hc._LATTICE_MIN_POST_FLIP_TRADING_DAYS:
        return None, "post-flip floor"
    key = "stock" if stock_only else "all"

    def ok(d):
        s = supply.get(d)
        if s is None or s["rows"] < hc._LATTICE_SUPPLY_MIN_UNIVERSE_ROWS:
            return False
        if drop_spy and s["spy"] >= SPY_GAP_EXCLUDE_PCT:
            return False
        if drop_breach and breach.get(d, 0) >= BREACH_MIN_ROWS:
            return False
        return True

    rm, pm = [d for d in recent_td if ok(d)], [d for d in prior_td if ok(d)]
    rs, ps = sum(supply[d][key] for d in rm), sum(supply[d][key] for d in pm)
    if not rm or not pm or not rs or not ps:
        return None, "supply unmeasurable"
    rh = sum(alerts.get(d, (0, 0))[1] for d in rm)
    ph = sum(alerts.get(d, (0, 0))[1] for d in pm)
    drop = hc._evaluate_lattice_high_drop(rh / rs, ph / ps)
    return drop, f"{rh}/{rs} vs {ph}/{ps}" + (f" drop {drop['drop_pct']}%" if drop else "")


NOTES = """
## Why OLD is not a perfect reproduction (16 of 17 real rows — read before trusting the rest)

- **09-18 fires in replay; the real row is dated 09-19 (Sat 11:34).** Same event. Every
  17:13-00:16 intelligence job on 09-18 died on a pool block (commit 84f537c4, #672) and
  Friday's audit was re-run on Saturday with the date pinned to 09-18. Evaluating 09-19 as
  its own day gives 4/88 vs 12/155 = no fire, so the Saturday row can only be the pinned
  09-18 run.
- **09-25 fires in replay at 51.9% (bar 50%), no real row. UNEXPLAINED, marginal.** 2/90 vs
  3/65. Four fewer gapping names in the recent window, or one more HIGH alert, and it does
  not fire. Both inputs can drift after the fact: tests/test_611 pins 08-31 supply as 3 as
  read on 09-01, and history.out reads 4 for the same day today. Late-arriving
  mi_daily_closes rows are the likely cause; not provable offline.
- Every other real trigger-(b) row is reproduced on its own date, incl. the 11-26 holiday.
- "Real audit row" is the audit log, not Telegram: a row whose revert was withheld is
  written but not sent (2026-09-23 noise gate), so rows over-count what he actually saw.

## What the replay says about each rule

- **NEW-A alone fires MORE, not less.** Counting only common stocks removes the fund noise
  but shrinks the denominator to single digits on quiet days, so one or two alerts swing the
  rate. It adds 09-04, 09-17, 09-29, 09-30, 10-05 and removes 10-15, 11-11, 11-12.
- **NEW-B is what silences 11-23..11-26.** SPY >= +2% hits 11-23 ONLY in this data (next
  largest SPY open gap: +1.28% on 11-27), so 2% is a line drawn on one observation.
- **NEW-C changes nothing on its own** (11-27 still fires on the 11-23 distortion); it is
  what silences 11-27 once B is applied. Only 11-27 clears 1000 rows; 10-07 (139) does not.
- **NEW-ALL is not a pure reduction** — the five NEW-A additions stay. See Totals.
"""

RULES = {
    "OLD": dict(stock_only=False, drop_spy=False, drop_breach=False),
    "NEW-A": dict(stock_only=True, drop_spy=False, drop_breach=False),
    "NEW-B": dict(stock_only=False, drop_spy=True, drop_breach=False),
    "NEW-C": dict(stock_only=False, drop_spy=False, drop_breach=True),
    "NEW-ALL": dict(stock_only=True, drop_spy=True, drop_breach=True),
}
# The rule actually SHIPPED (orchestrator decision 2026-11-28): A was dropped because it made
# the monitor fire MORE; supply counts ALL tickers, with the B and C exclusions.
SHIPPED = dict(stock_only=False, drop_spy=True, drop_breach=True)


def main():
    supply, alerts, pages, breach = _parse()
    actual_b = {d for d, kinds in pages if "high_conversion_drop" in kinds}
    # the job's cron is Mon-Fri 17:30 ET with no holiday skip (scheduler.py; 11-26
    # Thanksgiving has a real audit row), so replay every WEEKDAY and mark the holidays
    days = [START + timedelta(days=i) for i in range((END - START).days + 1)
            if (START + timedelta(days=i)).weekday() < 5]
    res = {d: {n: evaluate(d, supply, alerts, breach, **kw) for n, kw in RULES.items()}
           for d in days}
    fires = {n: {d for d in days if res[d][n][0]} for n in RULES}
    tdays = {d for d in days if hc._is_trading_day(d)}

    L = ["# Trigger (b) replay — 2026-08-24..2026-11-27 (#736, built 2026-11-28)", "",
         f"Flip date used: {FLIP_DATE} (shadow acting record). Windows/threshold imported from "
         "health_checks.py. Data: history.out, breach.out.", "",
         "## Days that fire (replay vs the real audit rows)", "",
         "| day | trading day | real audit row | OLD | NEW-A | NEW-B | NEW-C | NEW-ALL | "
         "OLD: recent HIGH/supply vs prior | NEW-ALL: recent HIGH/supply vs prior |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for d in sorted(actual_b | set().union(*fires.values())):
        if d not in res:
            L.append(f"| {d} | - | PAGE | outside replay span | | | | | | |")
            continue
        L.append(f"| {d} | {'y' if d in tdays else 'NO'} | {'PAGE' if d in actual_b else '-'} | "
                 + " | ".join("FIRE" if d in fires[n] else "-" for n in RULES)
                 + f" | {res[d]['OLD'][1]} | {res[d]['NEW-ALL'][1]} |")
    L += ["", "## Totals", "",
          "| rule | weekday evenings firing | of those trading days | in 11-23..11-27 |",
          "|---|---|---|---|"]
    for n in RULES:
        L.append(f"| {n} | {len(fires[n])} | {len(fires[n] & tdays)} | "
                 f"{len([d for d in fires[n] if d >= date(2026, 11, 23)])} |")
    span_actual = {d for d in actual_b if START <= d <= END}
    L += ["", "## Does OLD reproduce the real audit rows?", "",
          f"- real trigger-(b) audit rows in span: {len(span_actual)}; OLD replay fires: "
          f"{len(fires['OLD'])}; both: {len(span_actual & fires['OLD'])}",
          f"- replay fires, no real row: {sorted(map(str, fires['OLD'] - span_actual)) or 'none'}",
          f"- real row, replay silent: {sorted(map(str, span_actual - fires['OLD'])) or 'none'}",
          "", "## Exclusion coverage in this data", "",
          f"- SPY open gap >= +{SPY_GAP_EXCLUDE_PCT}%: "
          f"{sorted(str(d) for d, s in supply.items() if s['spy'] >= SPY_GAP_EXCLUDE_PCT)}",
          f"- breach days (>= {BREACH_MIN_ROWS} rows prev_close missing): "
          f"{sorted(str(d) for d, n in breach.items() if n >= BREACH_MIN_ROWS)}; all breach "
          f"days: { {str(d): n for d, n in breach.items()} }", ""]
    L += NOTES.splitlines()
    L += ["", "## Next week under the SHIPPED rule B+C, all-ticker supply (arithmetic, not a forecast)", "",
          "| run evening | recent days already traded and judged | their HIGH / supply "
          "supply (all tickers) | prior HIGH / supply (days traded so far) | stays silent only if |",
          "|---|---|---|---|---|"]
    for day in (date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3),
                date(2026, 12, 4)):
        recent_td, prior_td, _ = hc._lattice_era_windows(day, FLIP_DATE)

        def ok(d):
            s_ = supply.get(d)
            return (s_ is not None and s_["spy"] < SPY_GAP_EXCLUDE_PCT
                    and breach.get(d, 0) < BREACH_MIN_ROWS)
        rm, pm = [d for d in recent_td if ok(d)], [d for d in prior_td if ok(d)]
        n_future = len([d for d in recent_td if d > END])
        rh = sum(alerts.get(d, (0, 0))[1] for d in rm)
        rs = sum(supply[d]["all"] for d in rm)
        ph = sum(alerts.get(d, (0, 0))[1] for d in pm)
        ps = sum(supply[d]["all"] for d in pm)
        half = 0.5 * ph / ps
        L.append(f"| {day} | {', '.join(str(d)[5:] for d in sorted(rm)) or 'none'} "
                 f"(+{n_future} new day(s)) | {rh}/{rs} | {ph}/{ps} | the new days' H HIGH "
                 f"alerts on S gapping tickers keep ({rh}+H)/({rs}+S) >= {half:.3f} "
                 f"(about 1 HIGH per {1 / half:.0f}) |")
    L.append("")
    ship = {d: evaluate(d, supply, alerts, breach, **SHIPPED) for d in days}
    sf = {d for d in days if ship[d][0]}
    L += ["", "## SHIPPED RULE (B+C)", "",
          "All-ticker supply (exactly as on main) + drop SPY open gap >= +2% days + drop "
          "#736 breach days. NEW-A (common-stock-only supply) was dropped: it made the "
          "monitor fire MORE. Common-stock supply is reported only.", "",
          "| day | trading day | real audit row | OLD | SHIPPED | OLD recent vs prior | "
          "SHIPPED recent vs prior |", "|---|---|---|---|---|---|---|"]
    for d in sorted(fires["OLD"] | sf):
        L.append(f"| {d} | {'y' if d in tdays else 'NO'} | {'PAGE' if d in actual_b else '-'} "
                 f"| {'FIRE' if d in fires['OLD'] else '-'} | {'FIRE' if d in sf else '-'} "
                 f"| {res[d]['OLD'][1]} | {ship[d][1]} |")
    L += ["", f"- SHIPPED fires: {len(sf)} weekday evenings ({len(sf & tdays)} trading days); "
          f"OLD fires: {len(fires['OLD'])} ({len(fires['OLD'] & tdays)}).",
          f"- in 11-23..11-27: SHIPPED {len([d for d in sf if d >= date(2026, 11, 23)])}, "
          f"OLD {len([d for d in fires['OLD'] if d >= date(2026, 11, 23)])}.",
          f"- added vs OLD: {sorted(str(d) for d in sf - fires['OLD']) or 'none'}; "
          f"removed vs OLD: {sorted(str(d) for d in fires['OLD'] - sf) or 'none'}.",
          f"- SHIPPED fires with no real audit row: "
          f"{sorted(str(d) for d in sf - actual_b) or 'none'}", ""]
    (HERE / "replay_out.md").write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
