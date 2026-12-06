"""COT family, the 2026-12-06 news-gap fixes, replayed against stored prod answers.

Fixture: scripts/probes/_cot_gaps_1206/replay_1204.json (build_replay.py) = every alert since the family went live (39)
and every news-watch row of 11-27..12-11 (72) as the 12-04 18:30 ET export held them, prod's calendar 11-28..12-12, and
the news_sign / release_label of main BEFORE these changes. Each test checks that EVERYTHING outside the change replays
identically and that the change itself is exactly the derived set (so it fails on the old code).
"""
import json
from datetime import date
from pathlib import Path

from agents.market_intelligence import cot_family as cf

REPO = Path(__file__).resolve().parent.parent
REPLAY = json.loads((REPO / "scripts/probes/_cot_gaps_1206/replay_1204.json").read_text())

# ── item 1: copper and platinum take gold / silver's sign on US inflation news and the Fed rate ──
RATES_TYPES = frozenset(cf._INFLATION) | {"FOMC"}
RATES_METALS = ("copper", "platinum")


def _changed_pair(et: str, m: str) -> bool:
    return m in RATES_METALS and et in RATES_TYPES


def _cls(et, m, direction, day, z):
    """news_class re-derived from a STORED surprise z (the value the alert / watch row was scored on)."""
    src = cf._EIA_OF.get(m) if et == "EIA_PETRO" else et
    return cf.news_class(et, m, direction, day, {(day, src): {"z": z, "text": ""}})["cls"]


def test_the_sign_table_differs_from_main_in_exactly_the_copper_platinum_rates_pairs():
    old = {tuple(k.split("|")): v for k, v in REPLAY["main_news_sign"].items()}
    changed = {p for p, v in old.items() if cf.news_sign(*p) != v}
    assert changed == {p for p in old if _changed_pair(*p)}
    assert len(changed) == 2 * len(RATES_TYPES) == 10
    for et, m in changed:
        assert old[(et, m)] == 0 and cf.news_sign(et, m) == cf.news_sign(et, "gold") == -1
    # growth data and palladium keep the research's reading
    for et in cf._GROWTH:
        assert cf.news_sign(et, "copper") == 1 and cf.news_sign(et, "platinum") == 0
    assert all(cf.news_sign(et, "palladium") == 0 for et in RATES_TYPES | set(cf._GROWTH))


def test_replay_every_stored_alert_is_unchanged_outside_copper_and_platinum_rates_items():
    changed_alerts, n_items = set(), 0
    for a in REPLAY["alerts"]:
        day = date.fromisoformat(a["alert_date"])
        new = []
        for it in a["news"]:
            if it["z"] is None:                       # no consensus figure: nothing to re-derive
                new.append(it["class"])
                continue
            c = _cls(it["event"], a["market"], a["direction"], day, it["z"])
            n_items += 1
            if not _changed_pair(it["event"], a["market"]):
                assert c == it["class"], (a["alert_date"], a["market"], it["event"])
            new.append(c)
        if a["news"] and cf.overall_class(new) != a["news_class"]:
            changed_alerts.add((a["alert_date"], a["market"], a["news_class"], cf.overall_class(new)))
    assert n_items >= 40
    # the alert-level label moves on three stored alerts, all copper / platinum. 11-25: hotter core PCE (z 0.31) reads
    # bearish for both, as it already did for gold and silver that day. 12-03: cooler ISM services prices paid reads
    # bullish platinum, so its up close followed the news (it read "no clear read" before).
    assert changed_alerts == {("2026-11-25", "copper", "AGAINST", "WITH"), ("2026-11-25", "platinum", "AMBIG", "WITH"),
                              ("2026-12-03", "platinum", "AMBIG", "AGAINST")}


def test_replay_every_stored_watch_row_is_unchanged_outside_copper_and_platinum_rates_rows():
    moved = set()
    for w in REPLAY["watch"]:
        et, m, d = w["event"], w["market"], w["direction"]
        day = date.fromisoformat(w["event_date"])
        read = cf.watch_read(et, m)
        c = _cls(et, m, d, day, w["surprise_z"]) if w["surprise_z"] is not None else w["news_class"]
        v = cf.watch_verdict(w["close_z"], d, c, w["first_minute"]) if w["verdict"] else (None, None)
        same = read == w["read"] and (not w["verdict"] or (c == w["news_class"] and v == (w["verdict"], w["strict"])))
        if not _changed_pair(et, m):
            assert same, (w["event_date"], et, m)
        elif not same:
            moved.add((w["event_date"], et, m, w["read"], read, w["verdict"], v[0]))
    assert moved == {
        ("2026-12-01", "ISM_PRICES", "copper", "ambiguous", "mapped", "against_unread", "against_unread"),   # in line
        ("2026-12-03", "ISM_PRICES", "copper", "ambiguous", "mapped", "against_unread", "followed_news"),
        ("2026-12-01", "ISM_PRICES", "platinum", "ambiguous", "mapped", "no_failure", "no_failure"),
        ("2026-12-03", "ISM_PRICES", "platinum", "ambiguous", "mapped", "against_unread", "followed_news"),
        ("2026-12-09", "FOMC", "copper", "ambiguous", "mapped", None, None),
        ("2026-12-09", "FOMC", "platinum", "ambiguous", "mapped", None, None),
        ("2026-12-10", "CPI", "copper", "ambiguous", "mapped", None, None),
        ("2026-12-10", "CPI", "platinum", "ambiguous", "mapped", None, None)}
    # the week he said held no metals news failure (12-01..12-04) gains none: no copper / platinum row becomes one
    assert not any(v in ("failure", "failure_full") for *_x, v in moved)


def test_copper_and_platinum_cards_now_carry_the_watch_sentence_for_fomc_and_cpi():
    for m in RATES_METALS:
        for et in ("FOMC", "CPI", "PCE", "ISM_PRICES", "PPI"):
            s = cf.crowd_outcome_words(et, m, "long", [])
            mk = cf.name_of(m).title()
            assert s.split(". A failure")[0].endswith(f"pays no interest and is priced in dollars → bearish {mk}"), (et, m, s)
            assert "then a close UP" in s
        assert cf.why_words("CPI", m, 1.0).endswith(f"→ bearish {cf.name_of(m).title()}")
        assert cf.why_words("CPI", m, -1.0).endswith(f"→ bullish {cf.name_of(m).title()}")
    assert cf.why_words("ISM", "copper", 1.0).endswith("→ bullish Copper")           # growth: unchanged (demand)
    assert cf.why_words("NFP", "platinum", 1.0) == "" and cf.why_words("CPI", "palladium", 1.0) == ""
