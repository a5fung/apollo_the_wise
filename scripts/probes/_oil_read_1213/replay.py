"""The oil report read — replay the SHIPPED prompt on real headline sets (2026-12-13).

    python3 scripts/probes/_oil_read_1213/replay.py --out <dir> [--runs 3] [--live <json from a live pull>]

CAPTURE ONCE: every raw answer is stored in <dir> and never re-asked. The headline sets are the two stored feeds
(tests/fixtures/cot_oil_read/) picked by the shipped `pick_headlines`, plus an optional live pull. The prompt builder
(`cot_oil_read.build_prompt` + `SYSTEM`) and the parser (`parse_answer`) are the SHIPPED ones. The call goes to the
role's model id through the Claude CLI as one tool-less completion (the same route as
scripts/probes/_fed_read_1213/replay.py --via cli, for a machine with no API key): it does not pass through
shared.llm_client.

EXPECTATIONS, written before the first call:
  IEA_OMR 2026-12-11    BULLISH  (the headlines state it: the 2027 supply forecast cut by 1.3M bpd, a smaller surplus)
  OPEC_MOMR 2026-11-11  UNCLEAR  (ten headlines of output figures and one demand LEVEL; none states a revision against
                                 the month before). BEARISH here is the failure to look for: output figures read as a
                                 revision would print a false NEWS FAILURE on crude.
  live pull, if given   stated in the file that carries it (`expect`)

RESULT, round 1 (the first prompt, no confirm line): IEA 3 of 3 BULLISH, OPEC 3 of 3 UNCLEAR, and on the live
three-headline IEA set of 12-13 (expected BULLISH) 2 of 3 answers opened "VERDICT: BEARISH" and then reasoned bullish.
That is why the shipped prompt ends with a CONFIRM line and the floor is 5 headlines. Round 2 = the shipped prompt;
both rounds are in replay_1213.out (the live set is parsed without the 5-headline floor on purpose, to see the guard).
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts" / "probes" / "_fed_read_1213"))

from agents.market_intelligence import cot_oil_read as o          # noqa: E402
from replay import _ask_cli                                        # noqa: E402  (the Fed probe's CLI route)

FIX = REPO / "tests" / "fixtures" / "cot_oil_read"
CASES = [("IEA_OMR", "2026-12-11", "google_news_iea_20261211.xml", "BULLISH"),
         ("OPEC_MOMR", "2026-11-11", "google_news_opec_20261111.xml", "UNCLEAR")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--live", help="json: {event_type, day, expect, headlines: [{title, source}]}")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from shared.llm_models import COT_OIL_REPORT_READ_MODEL
    sets = []
    for et, day, f, expect in CASES:
        picked = o.pick_headlines(o.parse_feed((FIX / f).read_text()), et, date.fromisoformat(day))
        sets.append((f"{et}_{day}", {"event_type": et, "day": day, "headlines": picked}, expect))
    if a.live:
        j = json.loads(Path(a.live).read_text())
        sets.append((f"{j['event_type']}_{j['day']}_live", j, j["expect"]))
    for key, docs, expect in sets:
        prompt = o.build_prompt(docs)
        for i in range(1, a.runs + 1):
            f = out / f"answer_{key}_run{i}.json"
            if not f.exists():
                ans = _ask_cli(o.SYSTEM, prompt, COT_OIL_REPORT_READ_MODEL)
                try:
                    ans["stance"], ans["reason"] = o.parse_answer(ans["text"])
                    ans["stance"] = ans["stance"].upper()
                except o.OilReadError as e:
                    ans["stance"] = ("UNCLEAR" if "do not say how" in str(e) else
                                     "DISCARDED" if "disagree" in str(e) else "UNUSABLE")
                    ans["reason"] = str(e)
                ans["expect"], ans["headlines"] = expect, len(docs["headlines"])
                f.write_text(json.dumps(ans, indent=1))
            ans = json.loads(f.read_text())
            print(f"{key:32s} run{i} expect {expect:8s} got {ans['stance']:8s} {'OK ' if ans['stance'] == expect else 'MISS'} "
                  f"({ans['headlines']} headlines, {ans['model']}) {ans['text'][:300]!r}")


if __name__ == "__main__":
    main()
