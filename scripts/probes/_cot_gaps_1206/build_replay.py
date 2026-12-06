"""Build replay_1204.json: the stored prod answers the 2026-12-06 COT changes are replayed against.

Inputs (read-only):
  - portfolio-app2/apollo_cot_snapshot.json, the nightly export of 2026-12-04 18:30 ET: every alert since the family
    went live (39) with its stored news items, and every news-watch row of 11-27..12-11 (72).
  - q.out in this folder: prod's mi_cot_calendar 11-28..12-12 (pulled 2026-12-06 17:39Z, read-only).
  - the cot_family.py of main BEFORE these changes (argv[2]): its news_sign for every (event, market) pair the calendar
    can attach and its release_label per type, as the golden the new code is diffed against.

Run: python scripts/probes/_cot_gaps_1206/build_replay.py <snapshot.json> <old cot_family.py>
"""
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))


def _old_module(path: str):
    spec = importlib.util.spec_from_file_location("cot_family_main", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _calendar(qout: Path) -> list[dict]:
    lines = qout.read_text().splitlines()
    i = lines.index("== calendar 11-28..12-12")
    head = lines[i + 1].split("|")
    out = []
    for ln in lines[i + 2:]:
        if ln.startswith("("):
            break
        r = dict(zip(head, ln.split("|")))
        out.append({k: r[k] or None for k in ("event_date", "event_type", "release_et", "source")})
    return out


def main(snapshot: str, old_path: str) -> None:
    snap = json.loads(Path(snapshot).read_text())
    old = _old_module(old_path)
    alerts = [{k: a.get(k) for k in ("alert_date", "market", "direction", "kind", "news_class", "z")}
              | {"news": [{k: n.get(k) for k in ("event", "class", "z", "first_minute")} for n in (a.get("news") or [])]}
              for a in snap["alerts"]]
    watch = [{k: e.get(k) for k in ("event_date", "event", "direction", "level", "read", "news_class", "surprise_z",
                                     "first_minute", "close_z", "close_against", "verdict", "strict", "alerted")}
             | {"market": m["market"]}
             for m in snap["markets"] for e in (m.get("news_watch") or [])]
    pairs = sorted({(et, mk) for et in set(old.EVENT_MARKETS) | {f"EARN_{t}" for t in old.EARNINGS_TICKERS}
                    for mk in old.markets_for_event(et)})
    # every calendar row main's builders make from the stored answers and rules: (event_date, type, release_et, source)
    from datetime import date
    probes = REPO / "scripts" / "probes" / "_cot_events_1117"
    rows = []
    for country in ("united-states", "australia"):
        rows += old.calendar_rows_from_fx(json.loads((probes / f"{country}.json").read_text()), country)
    rows += old.calendar_rows_from_usda_exports(date(2023, 8, 1), date(2027, 3, 31))
    rows += old.calendar_rows_from_opec()
    rows += old.calendar_rows_from_wasde([date(2026, 12, 10), date(2027, 1, 12)])
    keying = sorted({(str(r["event_date"]), r["event_type"], r["release_et"].isoformat() if r["release_et"] else None,
                      r["source"]) for r in rows})
    out = {
        "source": f"apollo_cot_snapshot.json generated {snap['generated_at']}; mi_cot_calendar from q.out",
        "main_calendar_keying": [list(k) for k in keying],
        "alerts": alerts,
        "watch": watch,
        "calendar": _calendar(HERE / "q.out"),
        "main_news_sign": {f"{et}|{mk}": old.news_sign(et, mk) for et, mk in pairs},
        "main_release_label": {et: old.release_label(et) for et in sorted(set(old.EVENT_MARKETS) | {"EARN_NVDA"})},
    }
    (HERE / "replay_1204.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n")
    print(len(alerts), "alerts", len(watch), "watch rows", len(out["calendar"]), "calendar rows", len(pairs), "pairs")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
