"""Deterministic population + inputs.sql builder for the option-(a) grader replay. $0, offline.

Reads ../a_shadow.out (823 graded gappers), ../cl_clusters.tsv (event tagging) and applies the
verify.md corrections. Writes population.tsv and inputs.sql next to this file. Re-running gives
byte-identical files (fixed seed, sorted keys).

    python3 scripts/probes/_mktnews_1203/replay/build_population.py
"""
import csv
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
SEED = 1203

# verify.md correction 2 — not event rows after the spot-check.
VERIFY_EXCLUDED = {("2026-10-05", "RXO"), ("2026-10-01", "INFY"), ("2026-11-09", "TTD"),
                   ("2026-11-23", "TSM"), ("2026-12-03", "QNT")}
# verify.md caveat — price rebounds inside the event population (E06, E07, E11, S12).
COMMODITY_REBOUND_EVENTS = {"E06", "E07", "E11", "S12"}
# verify.md correction 3 — a named policy event, but an all-stock merger target tracking MRVL.
EVENT_MERGER_TARGET = {("2026-11-23", "LITE")}
# 12-03: no event in their text (an_report §2 table + the two keyword lifts named under it).
SILENT_1203 = ["NTSK", "SAIL", "OKTA", "QLYS", "QBTS", "RMBS", "RSI"]
# Targets of a signed all-stock / stock-heavy merger (graded on merit under rule 3) + the acquirer
# on the LITE deal. Hand-picked from the stored rationale; all are in a_shadow.out.
STOCK_MERGER_ROWS = [("2026-11-11", "LITE"), ("2026-10-05", "AFYA"), ("2026-11-27", "AFYA"),
                     ("2026-10-26", "RRC"), ("2026-11-23", "EROK"), ("2026-10-27", "MFIC")]
STOCK_MERGER_EXT = [("2026-11-06", "MRVL"), ("2026-11-11", "MRVL")]
EVENT_GROUP = {"policy/regulatory": "event_policy", "macro": "event_macro",
               "tech/industry announcement": "event_tech",
               "peer earnings sympathy": "event_peer", "commodity": "event_commodity_other"}
# sizes: (core, extended) — core is the ~600-call run, core+extended the ~1,200-call run
N_MNA = (4, 12)
N_SECTOR = (12, 30)
N_ROUTINE = (6, 36)
N_STRONG = (8, 20)


def main():
    raw = (SRC / "a_shadow.out").read_text().split("\n", 1)[1]          # drop psql's "SET" line
    shadow = [r for r in csv.DictReader(raw.splitlines(), delimiter="|") if r.get("ticker")]
    by_key = {(r["scan_date"], r["ticker"]): r for r in shadow}
    assert len(by_key) == 823, len(by_key)

    clusters = list(csv.DictReader((SRC / "cl_clusters.tsv").open(), delimiter="|"))
    ev = {}                                   # (date, ticker) -> first cluster row (WDC 11-23 is in two)
    sources = []
    for c in clusters:
        k = (c["date"], c["ticker"])
        if c["role"] == "source":
            sources.append(k)
            continue
        ev.setdefault(k, c)
    assert len(ev) == 59, len(ev)             # an_report's 59
    event_rows = {k: c for k, c in ev.items() if k not in VERIFY_EXCLUDED}
    assert len(event_rows) == 54, len(event_rows)   # verify.md's 54

    pop = []                                  # (group, tier, date, ticker, event_id, note)
    taken = set()

    def add(group, tier, key, event_id="", note=""):
        assert key in by_key, f"{key} not in a_shadow.out"
        assert key not in taken, f"{key} twice"
        taken.add(key)
        pop.append((group, tier, key[0], key[1], event_id, note))

    for k in sorted(event_rows):
        c = event_rows[k]
        if k in EVENT_MERGER_TARGET:
            g = "event_merger_target"
        elif c["event_id"] in COMMODITY_REBOUND_EVENTS:
            g = "commodity_rebound"
        else:
            g = EVENT_GROUP[c["event_type"]]
        add(g, "core", k, c["event_id"], f"stored grader={c['grader']}")
    assert sum(1 for p in pop if p[0] == "commodity_rebound") == 10
    for k in sorted(VERIFY_EXCLUDED):
        add("verify_excluded", "core", k, ev[k]["event_id"], "verify.md: not an event row")
    for t in SILENT_1203:
        add("silent_1203", "core", ("2026-12-03", t), "", "12-03 gapper, event not in its text")
    for k in sources:
        add("strong_gc", "core", k, "", "event SOURCE (own earnings)")
    for k in STOCK_MERGER_ROWS:
        add("merger_target", "core", k, "", "signed stock merger target")
    for k in STOCK_MERGER_EXT:
        add("merger_target", "ext", k, "", "acquirer on the LITE deal")

    rng = random.Random(SEED)
    usable = [r for r in shadow if (r["scan_date"], r["ticker"]) not in taken
              and (r["scan_date"], r["ticker"]) not in ev and r["news"] and r["why"]]
    usable.sort(key=lambda r: (r["scan_date"], r["ticker"]))

    def sample(group, rows, sizes, note):
        rows = list(rows)
        rng.shuffle(rows)
        n_core, n_ext = sizes
        for i, r in enumerate(rows[: n_core + n_ext]):
            add(group, "core" if i < n_core else "ext", (r["scan_date"], r["ticker"]), "", note)

    sample("merger_target", [r for r in usable if r["live_quality_last"] == "mna"], N_MNA,
           "graded mna (price fixed by a deal)")
    sector = [r for r in usable if r["live_quality_last"] == "routine"
              and r["demotion_marker"] == "t"]   # the live rule-4 vocabulary detector, on the full text
    sample("sector_momentum", sector, N_SECTOR, "routine, rationale carries the rule-4 sector/sympathy/no-event wording")
    sector_keys = {(r["scan_date"], r["ticker"]) for r in sector}
    sample("routine_other", [r for r in usable if r["live_quality_last"] == "routine"
                             and (r["scan_date"], r["ticker"]) not in sector_keys
                             and (r["scan_date"], r["ticker"]) not in taken], N_ROUTINE,
           "routine, seeded sample")
    sample("strong_gc", [r for r in usable if r["live_quality_last"] in ("strong", "game_changer")
                         and (r["scan_date"], r["ticker"]) not in taken], N_STRONG,
           "stored grade strong / game_changer, seeded sample")

    order = {"core": 0, "ext": 1}
    pop.sort(key=lambda p: (order[p[1]], p[2], p[3]))
    lines = ["row_id\tgroup\ttier\tscan_date\tticker\tevent_id\tstored_grade\tstored_acting\tnote"]
    values = []
    for i, (g, tier, d, t, eid, note) in enumerate(pop, 1):
        s = by_key[(d, t)]
        lines.append(f"{i}\t{g}\t{tier}\t{d}\t{t}\t{eid}\t{s['live_quality_last']}\t"
                     f"{s['shadow_tier_last']}\t{note}")
        values.append(f"({i},'{g}','{tier}',DATE '{d}','{t}','{eid}')")
    (HERE / "population.tsv").write_text("\n".join(lines) + "\n")

    sql = f"""SET default_transaction_read_only = on;
-- Inputs for the option-(a) grader replay. GENERATED by build_population.py — do not hand-edit.
-- One JSON object per population row ({len(pop)} rows; a row missing from the table still comes
-- back, with found=false). Run with psql -q -X -A -t so stdout is JSON lines only.
WITH pop(row_id, grp, tier, scan_date, ticker, event_id) AS (VALUES
{chr(10).join('  ' + v + (',' if i < len(values) - 1 else '') for i, v in enumerate(values))}
)
SELECT row_to_json(t) FROM (
  SELECT p.row_id, p.grp, p.tier, p.scan_date::text AS scan_date, p.ticker, p.event_id,
         (s.ticker IS NOT NULL) AS found,
         to_char(s.first_seen_et AT TIME ZONE 'America/New_York', 'YYYY-MM-DD"T"HH24:MI:SS') AS first_seen_ny,
         s.live_quality_first, s.live_quality_last, s.shadow_tier_last, s.rule_last, s.live_side,
         s.regrade_count, s.grounded_len, length(s.grounded_head) AS grounded_head_len,
         s.grounded_head, s.news_summary, s.claude_analysis,
         s.gap_pct_last, s.sector, s.sector_n, s.board_n, s.sector_confirm,
         s.expct_sched, s.expct_combined, s.live_ep_score, s.ep_score_scale, s.live_tier,
         s.deal_role, s.deal_status, s.deal_consideration, s.deal_counterparty,
         g.raw_grade AS corpus_raw_grade,
         to_char(g.captured_at AT TIME ZONE 'America/New_York', 'YYYY-MM-DD"T"HH24:MI:SS') AS corpus_captured_ny,
         g.sec_title AS corpus_sec_title,
         -- the headline branch's inputs, only for a row graded with NO grounded corpus
         CASE WHEN s.grounded_head IS NULL THEN g.fmp_json END AS fmp_json,
         CASE WHEN s.grounded_head IS NULL THEN g.perplexity_text END AS perplexity_text,
         COALESCE(g.company_name, o.company_name) AS company_name_stored,
         o.sector AS override_sector, left(o.description, 500) AS override_description
  FROM pop p
  LEFT JOIN mi_catalyst_tier_shadow s ON s.scan_date = p.scan_date AND s.ticker = p.ticker
  LEFT JOIN mi_ep_grade_corpus g ON g.alert_date = p.scan_date AND g.ticker = p.ticker
  LEFT JOIN mi_ticker_overrides o ON o.ticker = p.ticker
  ORDER BY p.row_id
) t;
"""
    (HERE / "inputs.sql").write_text(sql)

    from collections import Counter
    c = Counter((p[0], p[1]) for p in pop)
    print(f"{len(pop)} rows: core {sum(1 for p in pop if p[1] == 'core')}, "
          f"ext {sum(1 for p in pop if p[1] == 'ext')}")
    for g in sorted({p[0] for p in pop}):
        print(f"  {g:22s} core {c[(g, 'core')]:3d}  ext {c[(g, 'ext')]:3d}")
    print(f"  candidates: sector_momentum {len(sector)}")


if __name__ == "__main__":
    main()
