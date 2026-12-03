# THE ROUTER — for any topic, this says which ONE file owns it

**Start here. Always.** Operator, 2026-08-29: *"We need a SoT, and prevent things diverting from
it or it getting out of date or things fragmented. We built SoT for that purpose, but for
whatever reason, it didn't work, we need to stop this goose chase all the time."*

## Why the old arrangement did not work

It was never wrong — it was never finished. Measured 2026-08-29:

- **An index existed for SETUPS only** (`docs/setups/README.md`). Architecture, methodology,
  decisions, process and the principles had no index at all.
- **99 files use the word "SSoT"**, including analysis documents that declare themselves one. So
  "SSoT" was a word any file could claim, not a structure.
- **The SSoT files did not carry their own findings.** `magna53_ep.md` links 22 analyses and
  works; `exit_discipline.md` links 2 of 6, `htf.md` 1 of 3, `flag_continuation.md` and
  `undercut_rally.md` link none. **The discipline held exactly where attention was, and nowhere
  else — because nothing checked it.**

**So the three failures are: no router, no ownership, no enforcement.** This file is the router.
`tests/test_ssot_router_complete.py` is the enforcement. Ownership is the table below.

## The rules

1. **This file holds NO content — only pointers.** It cannot go stale about a topic because it
   says nothing about any topic. That is the point.
2. **Exactly one file owns a topic.** If two files describe the same thing, one is the owner and
   the other must say so and point here.
3. **The owner carries its own findings.** Every analysis or design document about a topic must
   be referenced from that topic's owner, saying what it ESTABLISHED — not what it was about. An
   orphaned finding is a finding that gets re-derived.
4. **A new SSoT must be registered here in the same commit that creates it.**

⚖ **THE LINE sits above every file listed here.** Nothing in any SSoT authorizes a change to
strategy, entry/exit discipline, sizing, targets, safeguards or live trade state.

---

## Work, process and rules

| topic | owner |
|---|---|
| **All planned work** — every task, ETA, status | **`PLAN.md`** (repo root) |
| Always-loaded operating rules | `CLAUDE.md` |
| **The EP profitability goal + THE PRINCIPLES (P1–P15)** | **`docs/roadmap/ep_profitability_program.md`** |
| How a setup change may be made | `docs/setups/CHANGE_PROCESS.md` |
| **How analysis is done here** | **`docs/methodology/analysis_standard.md`** |
| **The preamble every analysis card gets verbatim** | **`docs/methodology/ANALYSIS_CARD_PREAMBLE.md`** |
| **Backtest data: what can be wrong, the STEP 0 data gate, how a backtest is run** | **`docs/methodology/backtest_data_standard.md`** (checks: `scripts/backtest_data_audit/README.md`) |
| Evidence-gated review triggers | `data_gated_reviews.yaml` |
| Compressed history | `CHANGELOG.md` |
| Cross-machine bootstrap | `docs/HANDOFF.md` |
| Architectural decisions (the *why*, when it outlives the code) | `docs/decisions/NNNN-*.md` |

## Trading setups

Index: `docs/setups/README.md` (phase + last-changed per setup). Each file below owns its
setup's criteria, change log and findings.

| topic | owner |
|---|---|
| MAGNA53 EP — the live setup | `docs/setups/magna53_ep.md` |
| **M&A / buyout filter** — every detector's one deal question (target / buyer / shell / none, signed or not, paid how) + its change log, operator labels and open decisions (#692) | `docs/setups/magna53_ep.md` §"Filters" item 7 + the M&A change-log entries |
| **Delayed-EP re-entry** — incl. the **CONTEXT LEDGER** | `docs/setups/delayed_ep_reentry.md` |
| Exit discipline | `docs/setups/exit_discipline.md` |
| **Exit counterfactuals — the ONE recorder (every exit arm on every MAGNA53 fill) + the ONE read + which reviews it absorbed (#631)** | `docs/setups/exit_discipline.md` §"Exit counterfactuals — ONE recorder, ONE read" |
| 9M EP + Sugar Baby | `docs/setups/ninem.md` |
| HTF — high tight flag | `docs/setups/htf.md` |
| **COT family** — Shapiro's crowded-positioning fades in futures: the COT index (formula, per-market lookbacks), the three setups (news failure, correlation failure, Friday confirmation) with buy / stop / exit, the research results, the weekly 1-minute archive, the LIVE ALERTS (`cot_weekly` / `cot_daily`, tables `mi_cot_*`, no orders) | `docs/setups/cot_family.md` |
| **Consolidation Breakout (#702)** — Qullamaggie's breakout as a SETUP (buys the opening-range high on the breakout day, stops at the low of the day): the definition table with its S/R/B sources, the cells, entries/exits, the forward SHADOW recorder (`mi_consolidation_breakout_*`, job 17:48 ET), the deviation list, the paper-path map | `docs/setups/consolidation_breakout.md` |
| Undercut & rally | `docs/setups/undercut_rally.md` |
| Wick fill (**RETIRED 2026-10-17** — history only; operator: "kill wick fill, remove that setup completely") | `docs/setups/wick_fill.md` |
| Parabolic short — detector + the short-side forward SHADOW (#314: arm / trigger / outcome rows in `mi_parabolic_short_shadow`, inside the 17:15 ET `parabolic_scan` job, read-only borrow check via `execution_client.get_asset`, no orders) | `docs/setups/parabolic_short.md` |
| Convergence | `docs/setups/convergence.md` |
| Continuation flag (RETIRED → folded into HTF) | `docs/setups/flag_continuation.md` |
| Portfolio safeguards | `docs/setups/safeguards.md` |
| Catalyst rubric (LIVE gate) | `docs/setups/catalyst_rubric.md` |
| **Analyst-estimates recorder (#333)** — which sources feed `mi_analyst_estimates` (yfinance primary · Finnhub cross-check · EDGAR anchor; FMP removed 2026-10-16), the annual `0y`/`+1y` leg and its label rule + ≥85% bar (built 2026-10-16), the pace, the run-level yfinance error row, the 60-day gate, and the findings behind it | `docs/setups/catalyst_rubric.md` §"Forward-estimates backbone (#333)" |
| Meta rubric | `docs/setups/meta_rubric.md` |
| Meta rubric — what it is, the REAL dependency graph, the anti-block table (decision record, #504) | `docs/decisions/0035-meta-rubric-architecture.md` |
| Portfolio | `docs/setups/PORTFOLIO.md` |

## Architecture

| topic | owner |
|---|---|
| Entry pipeline (the single funnel) | `docs/architecture/entry_pipeline.md` |
| Theme engine | `docs/architecture/theme_engine.md` |
| Correlation cluster engine (the Lane-1 statistical pre-pass: thresholds, share-class collapse, cash-like floor, what discovery is shown) | `docs/architecture/theme_engine.md` §"Correlation cluster engine" |
| RS pool universe — which names ANY RS board (leaders · velocity · turners · recovery · accelerators · recovery-slope) may show, why the six read one universe, the gate that keeps them there | `docs/architecture/theme_engine.md` §"The six RS pools read ONE universe" |
| Dual-account (paper/live routing · the ladder's demotion page and his Demote / No action press, #312 · research market data: the read-only `POST /data/bars` route + `fetch_bars`) | `docs/architecture/dual_account.md` |
| **Cross-strategy allocator (SHADOW)** — ranks the day's queued EP candidates for the position cap's free slots: when it runs (09:28 ET), which book it counts (pre-entry, live), the audit row, who reads it, the Step B bar (#312) | `docs/architecture/cross_strategy_allocator.md` |
| Trade-state ownership | `docs/architecture/trade-state-ownership.md` |
| **Market breadth snapshot (#719)** — the nightly read-only export behind the dashboard's Market Breadth page: the session / universe rules, new 52-week highs and lows, advances and declines, the Weinstein stage split, the theme tracker's returns (and their survivorship caveat), the JSON contract, the guarded run in `auto_export_snapshots.sh`; **and the LIVE breadth (#723)** — the nightly reference file, the 15-minute intraday job, the live file's contract, the host pusher to the `live-breadth` branch, the stale / failure rules; **and the LIQUIDITY block (#732)** — the optional `liquidity` key's contract, rules as shipped, delivery and fail-safe | `docs/architecture/market_breadth_snapshot.md` |
| **RS Leaders snapshot** — the nightly read-only export behind the dashboard's RS Leaders page: top 50 stocks by 1W / 1M / 3M / 6M return, the $5M liquidity floor, the JSON contract, the guarded run in `auto_export_snapshots.sh` | `docs/architecture/rs_leaders_snapshot.md` |
| **Theme Map snapshot** — the `theme_map` key of the nightly themes export behind the dashboard's Theme Map view: median 1-week / 3-month return per theme and ecosystem, SPY reference, weekly trail | `docs/architecture/theme_map_snapshot.md` |
| **COT snapshot** — the nightly read-only export behind the dashboard's COT page: this week's index per market, 12-week history, last 60 alerts, the JSON contract, the guarded run in `auto_export_snapshots.sh` | `docs/architecture/cot_snapshot.md` |
| Market agent build & ops how-to (run locally · add a tool · add a Telegram command · `execute_task` routing · ticker extraction · env vars · pre-commit hooks · the monthly backward-check sweep: verdict-phrase contract, roster, `/audit <check>`) | `docs/architecture/market_agent_reference.md` |
| Model selection | `docs/model_selection_baseline.md` |

## Testing

| topic | owner |
|---|---|
| Test-suite hygiene — new file vs. extend existing, source pins vs. behavior | `docs/testing/test_discipline.md` |

## Methodology — the operator's own words

| topic | owner |
|---|---|
| **EPs he named himself — THE ground truth list** | **`docs/methodology/operator_labelled_eps.md`** |
| BFLY 06-18 — the EP whose news never reached us | `docs/methodology/ep_reference_bfly_2026-06-18.md` |
| **His Stocks Model Book — transcribed pages** | **`docs/methodology/model_book/`** |
| Notes he has shared directly | `docs/methodology/operator_shared_notes.md` |
| Pivots + per-stock character | `docs/methodology/pivots-and-stock-character.md` |
| The 620 chart | `docs/methodology/620_chart.md` |
| Structure as a supply ladder | `docs/methodology/structure_model.md` |
| How we find EPs | `docs/methodology/how_we_find_eps_2026-08-22.md` |
| Primitives | `docs/methodology/primitives.md` |

## Operations

| topic | owner |
|---|---|
| Disaster recovery | `docs/ops/disaster_recovery.md` |
| Google Drive backup recovery | `docs/ops/gdrive_backup_recovery.md` |

---

## What is NOT an SSoT

`docs/analysis/**` and `docs/design/**` are **findings and proposals — never owners.** A finding
earns its place by being referenced from the topic owner above; on its own it is a dated
snapshot, and several have been retracted. Where an analysis document calls itself an SSoT, the
owner in this router wins.
