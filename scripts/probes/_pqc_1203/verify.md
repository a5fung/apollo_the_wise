# Verify: syn_report.md (PQC miss), 2026-12-03

**Verdict: REVISE.** The core story holds (LAES was visible on our dashboard from the 11-27 close and the theme engine cannot see it), every number in the §3 table re-derives exactly, but one cause is understated in a way that changes a proposal, and the "themes carry no money" premise behind §6 is false for this change.

Method: re-pulled the 18 daily copies of `~/portfolio-app2/apollo_rs_leaders_snapshot.json` from git (10 distinct as_of dates 11-18..12-02, plus 11-13..11-17), re-read the screenshots, re-read every cited code/SSoT line. No code, config or prod touched.

## Corrections (must change in the report)

| # | Report says | Evidence | Correction |
|---|---|---|---|
| 1 | Theme engine reads "the scored list (price over $5)"; `rs_engine.py:54` | Discovery pool is `get_rs_leaders(today_str, limit=ASSIGN_POOL_CEILING)` at `theme_engine.py:10861`, no price override; `db.py:9339-9343` default `min_price=10.0`, `min_adv=10_000_000` (dollar volume) | Two floors stack: $5 to be scored (`rs_engine.py:54`, applied `:311-312`), then **$10 to be read by discovery** (`db.py:9342`). Also explains part of the late quantum theme: INFQ ($6-9), QBTS ($9.38), RGTI (<$10 until 12-02 at $10.36) were below the discovery read floor regardless of RS. |
| 2 | Proposal 3: lowering the $5 floor gives LAES a score, which "seeds on 12-01/12-02" | Same `db.py:9342` $10 floor | Lowering the $5 floor alone would still never put LAES ($1.37-$3.01) in the discovery pool. Proposal 3 needs the read floor too, or it does nothing for this case. Strengthens the "not worth doing now" call. |
| 3 | §6 / brief: "themes carry no money" | `ep_detector.py:4166-4171` loads `get_active_themes` for the R4 +10 EP bonus; `:4185-4195` builds theme-belonging co-movement baskets from active themes | Theme membership is read by EP scoring (the live entry path). Proposal 1 adds themes and members, which changes baskets and the +10 bonus for other, tradeable names. State it as a fact for the operator; do not pre-decide whether it is THE LINE. |
| 4 | §1 table: taxonomy "Two fixed levels", PQC "a standing 12-stock basket", marked "Read from his screenshots"; prose: "he does not discover themes. The baskets already exist" | Screenshots show two tabs and member counts only; nothing shows the baskets pre-existed or are fixed | Mark "fixed" / "standing" / "baskets already exist" as INFERENCE. Also unsourced: that PQC sits under Cybersecurity (his post implies it; no screenshot shows the parent). |
| 5 | §1: ranked by return "over a short window" | Sub-theme view: SPX diamond at about +6% on the Y (list) axis; Themes view lists Cybersecurity at +9.5% | Window is not labelled. SPX near +6% suggests weeks, not days (inference). Say "window not shown". |
| 6 | §3 "Generic measure": unthemed share went 24/50 (11-18) to 40/50 (12-02) | Full series 11-13..12-02: 37, 34, 33, 24, 26, 21, 25, 23, 31, 30, 37, 39, 40. Over-$5 only: 28, 28, 27, 21, 22, 16, 18, 18, 23, 19, 23, 24, 24 | 11-18 is a local low; 11-13 was already 37/50. The rise is almost all under-$5 names; over-$5 unthemed is flat to down vs 11-13. Present as a noisy 21-40 range, not a trend a fix should move. |
| 7 | Birth gate cited `theme_birth_gate.py:55,108` | Overlap constant `BIRTH_GATE_JOIN_OVERLAP = 0.5` is at `:112`; refinement carve-out `:118` / `:190`; `:55` is docstring | Fix the line refs. Substance holds: a cohort mostly inside the cyber theme is either joined or routed to the split path, which is off; not born. |

## Timing (keep, but anchor it)
- Post (read from `post.png`): "The big news emerged today" + "pictures show the outlook from 3 days ago, before the news". News date is 12-02 per `his_findings.md` sources, so 3 days before is about Sat 11-29, whose latest close is **11-27** (LAES #32, +22%, $1.37), not 11-30 (#2). Lead the counterfactual with 11-27; 11-30 only if the post is dated 12-03.

## Confirmed (no change)
- Universe cause for LAES is proven at file:line, not inferred: closes $1.37-$3.01 in all snapshots vs `MIN_PRICE = 5.0` (`rs_engine.py:54`), skip at `:311-312`. Type and ticker-length filters are not the cause (LAES passes CS/ADRC in the export; 4 chars).
- "$10M-a-day claim compared two measures": correct. `rs_engine.py:317` uses current close x median SHARE volume; the export's $6.1M is median DOLLAR volume. Unproven either way, and moot given the price floor.
- ARQQ, BTQ, WKEY, QNC: in no top-50 on any of 13 snapshot dates; cause unverified. Report says so.
- Every §3 cell: LAES #32/#2/#3/#1, ASPI #20/#4/#21/#3, QNT #34/#27/#32/#12, XNDU #40 then #23, INFQ #13, QBTS #24, RGTI #31, OPTX #9; LAES 1-month #24 on 12-01. Exact.
- ASPI sector = Basic Materials; QNT dollar volume $106M on 12-02; 16 of 50 under $5 on 12-02; 148 distinct unthemed names, 43 on 3+ days (11-18..12-02). Exact.
- RGTI 8.0 / QBTS 1.7 long-window score on 12-02 (`b_scores.out`). Discovery score is 0.40x1m + 0.30x3m + 0.30x6m (`rs_engine.py:399`, `:682`), no 1-week term: the "time window" cause holds. Caveat: the dashboard 1-month rank is a loose proxy for that blend.
- Cyber theme score about 78 from 11-27 (77.8-78.4), 16 names, no children. Note `ours_findings.md` mislabels 72.7 as RS on 11-24; it is the score (RS 85.3). Not used by the synthesis.
- ZS/NTSK/TENB weekly leaders 11-23/11-24 (ZS #10/#8, NTSK #17/#14, TENB #34/#35). Exact.
- SSoT line 49 (co-movement test, no price floor stated), line 52 (sub-theme split, toggle off), lines 673-676 (grouping universe $5 / $20M). Exact.
- QNT unthemed while passing price floors: correctly left as "cause not verified" (not in `b_scores.sql` list). Add the $10 read floor (it passes that too) so the remaining suspects are: unscored for short history, or RS below 50 / outside top 40.

## Net effect on the recommendation
- Proposal 1 ranking stands, but its "operator's call" must also name the EP-bonus reader (correction 3).
- Proposal 3 is weaker than stated (correction 2).
- The two free pre-build checks stand; add: is QNT in `mi_stock_scores`, and with what RS.
