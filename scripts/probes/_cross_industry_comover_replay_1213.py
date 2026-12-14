"""Replay of the pre-registered Lane-2 co-mover rule (R1 named-in-story + R2 tape),
docs/analysis/cross_industry_theme_early_2026-12-13.md (pre-registration commit c18ec2dd).

READ-ONLY, $0, no model call, no DB. Reads the 2026-12-13 prod extracts (psv) and extends the
narrative rows prod actually wrote each night. Imports the live primitives as-is:
compute_name_attribution / compute_co_movement (theme_axis_shadow), the market-adjusted
correlation maths, cohort_overlap, the birth gate's find_join_target.

Run:  python scripts/probes/_cross_industry_comover_replay_1213.py <data_dir> <names_tsv> [out.json] [r1]
      (`r1` = the second replay: story-backed R1 only, the tape arm dropped. The birth-gate
      check always uses the live find_join_target, so it carries the 2026-12-13 Fading rule.)

Stated limits (pre-registered): stored text cut to 500 chars; no SPY series (market leg = the
equal-weight mean return of the scored universe); 41 sessions, not 60; daily move = close to
close; company names from a local names file, not prod's cache.
"""
from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, timedelta

from agents.market_intelligence import market_adjusted_correlation as mac
from agents.market_intelligence.coverage_probe import _families_agree, cohort_overlap
from agents.market_intelligence.theme_axis_shadow import (
    compute_co_movement, compute_name_attribution,
)
from agents.market_intelligence.theme_birth_gate import find_join_target

MIN_GAP_PCT = 9.0             # ep_detector.MIN_GAP_PCT (not imported: that module needs the app env)
ASSIGN_COMOVE_BAR = 0.35      # theme_engine.ASSIGN_COMOVE_BAR
PROMOTE_WINDOW_DAYS = 3       # theme_engine._PROMOTE_WINDOW_DAYS
PROMOTE_MIN_MEMBERS = 3       # theme_engine._PROMOTE_MIN_MEMBERS
MAX_MEMBERS = 12              # theme_engine.LANE2_REGISTRY_MAX_MEMBERS

csv.field_size_limit(10 ** 9)
_SHARE_CLASS_RE = re.compile(
    r"\s+(class [a-z]\b.*|common stock.*|ordinary shares.*|american depositary.*|"
    r"depositary shares.*|common shares.*)$", re.I)


def load(path: str) -> list[dict]:
    body = open(path).read().split("\n", 1)[1]
    return list(csv.DictReader(body.splitlines(), delimiter="|"))


def d_(s: str) -> date:
    return date.fromisoformat(s[:10])


def main(data_dir: str, names_tsv: str, out_path: str | None, r1_only: bool = False) -> None:
    D = data_dir.rstrip("/") + "/"
    scan, scores, alerts = load(D + "scanlog.psv"), load(D + "scores.psv"), load(D + "ep_alerts.psv")
    cands, stories, themes = load(D + "cand_shadow.psv"), load(D + "catalyst.psv"), load(D + "themes.psv")

    names: dict[str, str] = {}
    sic: dict[str, str] = {}
    for f in names_tsv.split(","):
        for r in csv.DictReader(open(f), delimiter="\t"):
            nm = _SHARE_CLASS_RE.sub("", (r.get("name") or "").strip())
            if nm:
                names[r["ticker"]] = nm
            sic[r["ticker"]] = r.get("sic_code") or ""

    closes: dict[str, dict[date, float]] = defaultdict(dict)
    scored_on: dict[date, set] = defaultdict(set)
    for r in scores:
        try:
            c = float(r["close"])
        except (TypeError, ValueError):
            continue
        dd = d_(r["score_date"])
        closes[r["ticker"]][dd] = c
        scored_on[dd].add(r["ticker"])
    sessions = sorted(scored_on)

    # market proxy: equal-weight mean simple return of the scored universe, as an index level
    level, market = 100.0, {sessions[0]: 100.0}
    for a, b in zip(sessions, sessions[1:]):
        rets = [cl[b] / cl[a] - 1 for cl in closes.values() if a in cl and b in cl and cl[a] > 0]
        level *= 1 + (sum(rets) / len(rets) if rets else 0.0)
        market[b] = level
    closes[mac.MARKET_TICKER] = market

    def day_move(tk: str, dd: date) -> float | None:
        i = sessions.index(dd)
        if i == 0:
            return None
        c0, c1 = closes[tk].get(sessions[i - 1]), closes[tk].get(dd)
        return (c1 / c0 - 1) * 100 if c0 and c1 else None

    alerted: dict[date, dict[str, str]] = defaultdict(dict)
    for r in alerts:
        alerted[d_(r["alert_date"])][r["ticker"]] = r.get("catalyst") or ""
    story: dict[tuple, str] = {}
    for r in stories:
        story[(d_(r["scan_date"]), r["ticker"])] = " ".join(
            x for x in (r.get("news_summary"), r.get("grounded_head")) if x)
    pool_on: dict[date, set] = defaultdict(set)
    for r in scan:
        dd = d_(r["scan_date"])
        try:
            g = float(r["gap"])
        except (TypeError, ValueError):
            continue
        if g >= MIN_GAP_PCT and r["ticker"] in scored_on.get(dd, ()):
            pool_on[dd].add(r["ticker"])
    board: dict[date, list[dict]] = defaultdict(list)
    ever_live: dict[str, date] = {}
    for r in themes:
        dd = d_(r["theme_date"])
        board[dd].append({"name": r["name"], "stage": r["stage"],
                          "tickers": [t for t in (r["tickers"] or "").split(",") if t]})
        ever_live.setdefault(r["name"], dd)
        ever_live[r["name"]] = min(ever_live[r["name"]], dd)

    rows = sorted(({"date": d_(r["run_date"]), "name": r["name"],
                    "tickers": [t for t in r["tickers"].split(",") if t]}
                   for r in cands if r["source"] == "narrative_cogap"),
                  key=lambda x: (x["date"], x["name"]))

    def text_of(tk: str, dd: date) -> str:
        return " ".join(x for x in (alerted[dd].get(tk), story.get((dd, tk))) if x)

    def tape(members: list[str], cand: str, before: date):
        sess = mac.session_index(market, before)
        mret = mac.log_returns(market, sess)
        ex = mac.excess_returns({t: closes[t] for t in set(members) | {cand}}, sess, mret)
        b = mac.build_baskets([{"name": "n", "stage": "x", "tickers": members}], ex, ("x",))
        if not b or cand not in ex:
            return None, 0, 0
        return mac.correlate(ex[cand], b[0], exclude=cand)

    comov: dict[str, list[str]] = defaultdict(list)     # carried per narrative name
    comov_r1: dict[str, list[str]] = defaultdict(list)  # the R1 subset — R2's basket uses only these
    admissions: list[dict] = []
    nightly: list[dict] = []
    r2_trace: list[dict] = []

    def admit(row: dict, tk: str, arm: str, on: date, detail: dict) -> None:
        if tk in row["tickers"] or tk in comov[row["name"]]:
            return
        if len(set(row["tickers"]) | set(comov[row["name"]])) >= MAX_MEMBERS:
            detail = {**detail, "capped": True}
            admissions.append({"night": str(on), "pool_day": str(row["date"]), "narrative": row["name"],
                               "ticker": tk, "arm": arm, "admitted": False, **detail})
            return
        comov[row["name"]].append(tk)
        if arm == "R1":
            comov_r1[row["name"]].append(tk)
        admissions.append({"night": str(on), "pool_day": str(row["date"]), "narrative": row["name"],
                           "ticker": tk, "arm": arm, "admitted": True,
                           "has_story": bool(story.get((row["date"], tk))),
                           "story": (text_of(tk, row["date"]) or "")[:220], **detail})

    for dd in sessions:
        todays = [r for r in rows if r["date"] == dd]
        mkt_move = day_move(mac.MARKET_TICKER, dd)
        for row in todays:
            anchors = [t for t in row["tickers"] if t in alerted[dd]]
            pool = sorted(pool_on[dd] - set(row["tickers"]))
            row["anchors"], row["pool_n"] = anchors, len(pool)
            anchor_moves = [m - (mkt_move or 0) for m in (day_move(a, dd) for a in anchors) if m is not None]
            for tk in pool:                                                   # ── R1
                fwd = [a for a in anchors if compute_name_attribution(
                    text_of(a, dd), a, [tk], names)[0] >= 1]
                rev = compute_name_attribution(text_of(tk, dd), tk, anchors, names)[2]
                p1 = len(fwd) + len(rev)
                mv = day_move(tk, dd)
                _, co = compute_co_movement(None if mv is None else mv - (mkt_move or 0), anchor_moves)
                if _families_agree(p1, co):
                    admit(row, tk, "R1", dd, {"named_in": fwd, "names": rev})
        # ── R2 on the touch night and while the row is inside the promote window
        for row in rows:
            if r1_only:      # second replay (operator 2026-12-13): the tape arm is dropped
                break
            if not (row["date"] <= dd <= row["date"] + timedelta(days=PROMOTE_WINDOW_DAYS)):
                continue
            # the pre-registered basket: the lane's members plus R1 names — never R2 names
            members = list(dict.fromkeys(row["tickers"] + comov_r1[row["name"]]))
            scored = []
            for tk in sorted(pool_on[row["date"]] - set(members) - set(comov[row["name"]])):
                corr, n, used = tape(members, tk, dd)
                r2_trace.append({"night": str(dd), "pool_day": str(row["date"]), "narrative": row["name"],
                                 "ticker": tk, "corr": None if corr is None else round(corr, 3),
                                 "sessions": n, "basket": used})
                if corr is not None and corr >= ASSIGN_COMOVE_BAR:
                    scored.append((corr, tk, n, used))
            for corr, tk, n, used in sorted(scored, reverse=True):
                admit(row, tk, "R2", dd, {"corr": round(corr, 3), "sessions": n, "basket": used})
        # ── promote view for tonight: latest row per name inside the window
        latest: dict[str, dict] = {}
        for row in rows:
            if dd - timedelta(days=PROMOTE_WINDOW_DAYS) <= row["date"] <= dd:
                latest[row["name"]] = row
        for name, row in latest.items():
            base = list(dict.fromkeys(row["tickers"]))
            # cap: alert-derived members are never evicted; carried co-movers fill the room left
            room = max(0, MAX_MEMBERS - len(base))
            kept = [t for t in comov[name] if t not in base][:room]
            wide = list(dict.fromkeys(base + kept))
            if wide == base:
                continue
            live_board = [t for t in board.get(dd, []) if t["name"] != name]
            jt, jov = find_join_target(wide, live_board)
            jt0, jov0 = find_join_target(base, live_board)
            nightly.append({
                "night": str(dd), "narrative": name, "alert_members": base, "comovers": kept,
                "n_base": len(base), "n_wide": len(wide),
                "crosses_floor": len(base) < PROMOTE_MIN_MEMBERS <= len(wide),
                "on_board_before": name in ever_live and ever_live[name] <= dd,
                "gate_wide": "join" if jt else "not_join", "join_target": jt,
                "join_overlap": None if jov is None else round(jov, 3),
                "gate_alert_only": "join" if jt0 else "not_join",
            })

    out = {"rows": [{**r, "date": str(r["date"])} for r in rows], "admissions": admissions,
           "nightly": nightly, "r2_trace": r2_trace, "sic": {a["ticker"]: sic.get(a["ticker"], "") for a in admissions},
           "judge_payload_rows_changed": 0}   # `tickers` is never written — by construction
    if out_path:
        json.dump(out, open(out_path, "w"), indent=1)
    adm = [a for a in admissions if a["admitted"]]
    print(f"narrative rows {len(rows)} | admissions {len(adm)} "
          f"(R1 {sum(a['arm'] == 'R1' for a in adm)}, R2 {sum(a['arm'] == 'R2' for a in adm)}) "
          f"| refused at the 12 cap {len(admissions) - len(adm)}")
    for a in adm:
        ev = a.get("named_in") or a.get("names") or a.get("corr")
        print(f"  {a['night']} [{a['arm']}] {a['ticker']:6s} sic={sic.get(a['ticker'], '?'):5s} -> "
              f"{a['narrative'][:42]:42s} ev={ev} story={'Y' if a['has_story'] else '-'}")
    print("promote view (nights where a cohort is wider than its alert members):")
    for n in nightly:
        print(f"  {n['night']} {n['narrative'][:42]:42s} {n['n_base']}->{n['n_wide']} "
              f"crosses_floor={n['crosses_floor']} gate={n['gate_wide']} "
              f"target={n['join_target']} ov={n['join_overlap']} comovers={n['comovers']}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None,
         r1_only=(len(sys.argv) > 4 and sys.argv[4] == "r1"))
