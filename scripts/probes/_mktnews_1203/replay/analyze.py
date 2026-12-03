"""$0 reader for the replay output. Never calls a model.

    python3 scripts/probes/_mktnews_1203/replay/analyze.py scripts/probes/_mktnews_1203/replay/out.jsonl

Prints: spend; replayed-V0 vs the stored grades (the fidelity check); how often 3 runs of the same
prompt disagree (the noise floor every V0->V1 change must be read against); V0->V1 by group on the
majority grade; every row whose majority grade moved; every row V1 demoted.
"""
import json
import sys
from collections import Counter, defaultdict

RANK = {"mna": -1, "routine": 0, "strong": 1, "game_changer": 2}


def main(path):
    rows, calls, summary = {}, defaultdict(lambda: defaultdict(list)), None
    spent = failed = 0
    for line in open(path, encoding="utf-8"):
        if not line.startswith("{"):
            continue
        o = json.loads(line)
        if o["type"] == "row":
            rows[o["row_id"]] = o
        elif o["type"] == "call" and o["run"] != 0:
            spent += o["cost_usd"]
            if o["status"] == "ok":
                calls[o["row_id"]][o["variant"]].append(o)
            else:
                failed += 1
        elif o["type"] == "summary":
            summary = o
    n = sum(len(v) for c in calls.values() for v in c.values())
    print(f"calls ok {n}, failed {failed}, spent ${spent:.2f}"
          + (f", abort: {summary['abort']}" if summary and summary.get("abort") else ""))

    def maj(cs):
        # a tie (1-1 after a failed repeat, or 1-1-1) is reported as "tie", never broken by call order
        top = Counter(c["grade"] for c in cs).most_common(2)
        if not top:
            return None
        return "tie" if len(top) > 1 and top[0][1] == top[1][1] else top[0][0]

    def split(cs):
        return len({c["grade"] for c in cs}) > 1

    fid = {"raw": Counter(), "last": Counter()}
    noise = {"V0": Counter(), "V1": Counter()}
    by_group, moved, demoted = defaultdict(Counter), [], []
    for rid, r in sorted(rows.items()):
        v0, v1 = calls[rid]["V0"], calls[rid]["V1"]
        if not v0 or not v1:
            continue
        m0, m1 = maj(v0), maj(v1)
        if r.get("stored_raw_grade"):
            fid["raw"]["same" if r["stored_raw_grade"] == m0 else "differs"] += 1
        fid["last"]["same" if r.get("stored_grade_last") == m0 else "differs"] += 1
        noise["V0"]["split" if split(v0) else "unanimous"] += 1
        noise["V1"]["split" if split(v1) else "unanimous"] += 1
        by_group[r["group"]][f"{m0} -> {m1}"] += 1
        g0 = "/".join(c["grade"] for c in v0)
        g1 = "/".join(c["grade"] for c in v1)
        line = (f"  {r['date']} {r['ticker']:6s} {r['group']:22s} {r['path']:9s} V0 {g0:38s} V1 {g1:38s} "
                f"| {(v1[0]['rationale'] or '')[:150]}")
        if m0 != m1:
            moved.append(line)
        if RANK.get(m1, 0) < RANK.get(m0, 0):
            demoted.append(line)
    print("\nFIDELITY — replayed V0 (majority) vs what the system stored")
    print(f"  vs raw grade (mi_ep_grade_corpus, before any downgrade): {dict(fid['raw'])}")
    print(f"  vs last stored grade (after hedge / scorecard downgrades): {dict(fid['last'])}")
    print(f"\nNOISE — rows whose repeats disagreed: V0 {dict(noise['V0'])}  V1 {dict(noise['V1'])}")
    print("\nV0 -> V1 BY GROUP (majority grade)")
    for g in sorted(by_group):
        print(f"  {g:22s} " + "  ".join(f"{k}: {v}" for k, v in sorted(by_group[g].items())))
    print(f"\nMOVED ({len(moved)})")
    print("\n".join(moved))
    print(f"\nDEMOTED BY V1 ({len(demoted)})")
    print("\n".join(demoted))


if __name__ == "__main__":
    main(sys.argv[1])
