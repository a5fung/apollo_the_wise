"""Labelled eval of the judge-named extractor on rejected vs own groups (bug fix 2026-12-31).

Calls `judge_named_themes.extract_named_themes` as shipped, RUNS times per case in cases.jsonl.
PAID. Refuses to spend without --go; --dry-run prints the estimate and spends nothing.

    python scripts/probes/_rejected_group_1231/run_eval.py --dry-run
    python scripts/probes/_rejected_group_1231/run_eval.py --go

Every call's raw tool output goes to results_<UTC time>.jsonl beside this file, before scoring.
The spend-log and credit-alert side effects are stubbed, so a run touches no database and pages
nobody; cost is printed from the response usage.

Labels are regexes over "name canonical_key" (lower case). Per run and per expected group:
  wrongly dropped = an expected-kept group the model flagged false (and did not keep)
  not listed      = an expected-kept group in neither list
  wrongly kept    = an expected-rejected group among the kept ones
  unlabelled kept = a kept group matching no label: counted and listed at the end, to be read by hand
PASS BAR (written 2026-12-31, before any run): 0 wrongly dropped on own / own_not_listed / mixed
cases across all three runs; FCX rejected in 3 of 3; 0 failed calls; and every unlabelled kept group
read by hand is a group its rationale says the stock moves with. FAIL = the fix is reverted or
corrected before Monday 2027-01-04 18:20 ET. Rationales marked truncated_in_source were
cut at 600 or 1000 characters in the capture they came from.

RUN 1 (2027-01-01, `results_20270101T172611Z.jsonl`, $0.10): FAIL. 3 wrongly dropped (SNOW, 3 of 3),
and unlabelled kept groups that name no group (IMAX buyout talk, ETON "Lane 1 theme participation",
OKTA "adjacent hot theme"). FCX rejected 3 of 3, 0 failed, 0 of 417 expected-rejected kept. SEDG's own
story was dropped in 2 of 3 runs, the SNOW shape again: a story of its own plus "joins no cohort".
RUN 2 uses the SAME bar, on cases.jsonl AND on cases_holdout_0101.jsonl: 26 cases labelled 2027-01-01
before any model answer on them, 11 of them that shape. Each file must meet the bar by itself.
RUN 2 (2027-01-01, `results_20270101T175024Z.jsonl`, $0.13, reworded yes/no flag): FAIL, 12 wrongly
dropped (5 + 7), 0 of 477 expected-rejected kept. More wording did not help: the yes/no question itself
reads "we track no cohort for it" as no.
RUN 3 replaces the flag with three named answers (own_story / joins / set_apart). SAME bar; the 26 cases
of run 2 are now seen, so cases_holdout2_0101.jsonl adds sentences of other alerts, labelled before any
model answer on them. If run 3 fails too, no fourth wording: he rules between the known miss rate and a revert.
RUN 3 (`results_20270101T181617Z.jsonl`, $0.14): FAIL, 9 wrongly dropped, 3 not listed (RUN3_2027-01-01.md).
RUN 4 changes the MODEL, not the words: haiku -> sonnet tier, same prompt, cases and bar.

Case set (cases.jsonl): judge_rationale rows from _533c_capture.psv, taken from
_expct_alerts.tsv where that copy is longer, plus the FCX sentence. Hand-picked and
hand-labelled: rationales that turn down a named group (kind reject / mixed), same-sector
turn-downs a reader could dispute (debatable, totalled apart), and stocks in their own group
(own / own_not_listed). Rationales that name no group are left out; it is not every rationale.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from contextvars import ContextVar
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))

RUNS = 3


def runs_of(case: dict) -> int:
    """3 for FCX and every case with a story to keep; 1 for the other reject / debatable cases (0 of
    1,371 expected-rejected groups were kept over runs 1-3, so repeats there buy nothing)."""
    return RUNS if case["expect_kept"] or case["ticker"] == "FCX" else 1


CASE_FILES = ("cases.jsonl", "cases_holdout_0101.jsonl", "cases_holdout2_0101.jsonl")
TOOL_OVERHEAD_TOKENS = 600   # the API's tool-use preamble, rounded up
TYPICAL_OUTPUT_TOKENS = 250


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env")
    except Exception:
        pass  # key may already be in the shell env


def load_cases() -> list[dict]:
    return [json.loads(l) | {"file": name} for name in CASE_FILES
            for l in (HERE / name).read_text(encoding="utf-8").splitlines() if l]


def estimate(cases: list[dict]) -> str:
    from agents.market_intelligence import judge_named_themes as jnt
    from shared.llm_models import pricing_for
    from shared.output_ceilings import max_tokens_for
    fixed = len(jnt._SYSTEM) + len(json.dumps(jnt.EXTRACT_TOOL))
    tok_in = sum(
        runs_of(c) * ((fixed + len(jnt.build_prompt(c["ticker"], c["date"], c["rationale"]))) // 4 + TOOL_OVERHEAD_TOKENS)
        for c in cases)
    calls = sum(runs_of(c) for c in cases)
    price = pricing_for(jnt.JUDGE_NAMED_THEMES_MODEL)

    def usd(tok_out: int) -> float:
        return jnt._cost_usd(jnt.JUDGE_NAMED_THEMES_MODEL, tok_in, tok_out)
    return (f"{calls} calls ({len(cases)} cases, 3 runs where there is a story to keep) on {jnt.JUDGE_NAMED_THEMES_MODEL} at "
            f"${price['input']}/${price['output']} per MTok: ~{tok_in} input tokens, estimated "
            f"${usd(calls * TYPICAL_OUTPUT_TOKENS):.4f}, ceiling "
            f"${usd(calls * max_tokens_for('judge_named_themes')):.4f}")


def _hits(pattern: str, groups: list[dict]) -> bool:
    return any(re.search(pattern, f"{g['name']} {g['canonical_key']}".lower()) for g in groups)


def score(case: dict, out: dict) -> dict:
    kept, rejected = out["groups"], out["rejected"]
    dropped = [p for p in case["expect_kept"] if not _hits(p, kept) and _hits(p, rejected)]
    unlisted = [p for p in case["expect_kept"] if not _hits(p, kept) and not _hits(p, rejected)]
    wrongly_kept = [p for p in case["expect_rejected"] if _hits(p, kept)]
    return {"wrongly_dropped": dropped, "not_listed": unlisted, "wrongly_kept": wrongly_kept}


async def run(cases: list[dict], path: Path) -> int:
    from agents.market_intelligence import judge_named_themes as jnt
    from agents.market_intelligence import llm_health, spend_tracker

    async def _no_side_effect(*_a, **_k):
        return None
    spend_tracker.log_anthropic_call_safe = _no_side_effect
    llm_health.maybe_alert_credit_exhausted = _no_side_effect

    client = jnt._get_client()
    raw_of: ContextVar[list] = ContextVar("raw_of")   # one list per call: runs of a case overlap

    async def _create(**kw):
        resp = await client.messages.create(**kw)
        raw_of.get().append({"stop_reason": resp.stop_reason,
                    "tool_input": [b.input for b in resp.content if getattr(b, "type", None) == "tool_use"]})
        return resp

    async def _one(c: dict) -> tuple["dict | None", list]:
        raw: list = []
        raw_of.set(raw)
        return await jnt.extract_named_themes(c["ticker"], date.fromisoformat(c["date"]), c["rationale"]), raw
    jnt._client = type("C", (), {"messages": type("M", (), {"create": staticmethod(_create)})()})()

    totals = {"wrongly_dropped": 0, "not_listed": 0, "wrongly_kept": 0}
    by_file = {name: dict(totals) for name in CASE_FILES}
    unlabelled: list[str] = []
    expected_kept = expected_rejected = debatable_kept = debatable = failed = tok_in = tok_out = 0
    with path.open("a", encoding="utf-8") as fh:
        for c in cases:
            marks = []
            for n, (out, raw) in enumerate(await asyncio.gather(*(_one(c) for _ in range(runs_of(c)))), 1):
                scored = score(c, out) if out is not None else None
                fh.write(json.dumps({"case_id": c["case_id"], "file": c["file"], "run": n, "raw": raw,
                                     "result": out, "score": scored}, default=str) + "\n")
                fh.flush()
                if out is None:
                    failed += 1
                    marks.append(f"run {n}: FAILED")
                    continue
                tok_in += out["input_tokens"]
                tok_out += out["output_tokens"]
                if c["kind"] == "debatable":
                    debatable += len(c["expect_rejected"])
                    debatable_kept += len(scored["wrongly_kept"])
                else:
                    expected_kept += len(c["expect_kept"])
                    expected_rejected += len(c["expect_rejected"])
                    for k in totals:
                        totals[k] += len(scored[k])
                        by_file[c["file"]][k] += len(scored[k])
                labels = c["expect_kept"] + c["expect_rejected"]
                unlabelled += [f"{c['case_id']} run {n}: {g['name']} — {g['evidence'][:200]}"
                               for g in out["groups"] if not any(_hits(p, [g]) for p in labels)]
                bad = {k: v for k, v in scored.items() if v}
                marks.append(f"run {n}: {'ok' if not bad else bad} kept={[g['name'] for g in out['groups']]} "
                             f"rejected={[g['name'] for g in out['rejected']]}")
            print(f"{c['case_id']} [{c['kind']}] {c['file']}\n  " + "\n  ".join(marks), flush=True)

    print(f"\nunlabelled kept groups, to read by hand ({len(unlabelled)}):\n  " + "\n  ".join(unlabelled))
    print(f"\nper file: {by_file}")
    price = jnt._cost_usd(jnt.JUDGE_NAMED_THEMES_MODEL, tok_in, tok_out)
    print(f"\nwrongly dropped {totals['wrongly_dropped']} of {expected_kept} expected-kept; "
          f"not listed {totals['not_listed']}; wrongly kept {totals['wrongly_kept']} of "
          f"{expected_rejected} expected-rejected; debatable cases kept {debatable_kept} of {debatable} "
          f"(not in the counts above); failed calls {failed}; ~${price:.4f}; raw: {path}")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print the estimated cost; spend nothing")
    ap.add_argument("--go", action="store_true", help="make the paid calls")
    args = ap.parse_args()
    _load_env()
    cases = load_cases()
    print(estimate(cases))
    print("API key found: " + ("yes" if os.environ.get("ANTHROPIC_API_KEY") else "no"))
    if args.dry_run:
        return 0
    if not args.go:
        print("Refusing to spend: pass --go to make the calls.")
        return 2
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set (env or .env): nothing run.")
        return 1
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return asyncio.run(run(cases, HERE / f"results_{stamp}.jsonl"))


if __name__ == "__main__":
    sys.exit(main())
