# Spotting a nascent cross-industry narrative theme early — post-quantum security, Dec 2026

> **A finding, never an owner.** The theme engine's owner is `docs/architecture/theme_engine.md`.

## His goal (operator, 2026-12-13, `docs/methodology/operator_shared_notes.md`)

"post-quantum is exactly the nascent emerging subtle theme I want apollo to spot early, by nature
they are not obvious with many RS stocks in the list or from single industry, same type of
companies. In this case there are Semis (like LSCC), quantum (like QNT), cybersecurity (like NTSK),
etc. These are subtle strength being built around a subtle theme. over the past week, it has become
more obvious."

## What happened (prod, read-only, 2026-12-13)

- 12-03: the NSA post-quantum advisory. About 19 related names gapped together premarket. Only
  NET, IONQ and FTNT became EP alerts; the rest were filtered for **trade-entry** reasons (gap
  floor at decision time, 60-day cooldown, extension, the $5 floor).
- The narrative lane (`narrative_cogap`) reads **alerts only**. It named "Post-quantum cryptography
  migration push" with NET + IONQ — two members, under the 3-member promote floor — and put FTNT
  in the PANW-results cybersecurity cohort.
- Nothing re-sighted it afterwards.

---

# PRE-REGISTRATION — written BEFORE the replay

Committed on its own, before any replay code exists. The commit sha is recorded in the RESULTS
section below, which is added in a later commit.

## What I had already looked at when I wrote this (disclosure)

- **12-03 was inspected in detail** (scan log, the stored story text, the shadow candidates, the
  live board). I already know that on 12-03 the stored text of FTNT and FFIV names Cloudflare, that
  LSCC / ZS / PANW / ARQQ have **no stored story** for 12-03 (a trade filter rejected them before
  the story was fetched), and that the board's 17-name cybersecurity theme holds NET, FTNT, CRWD
  and PANW.
- **Not known when this was written:** what the tape arm (R2) says about any name, including LSCC
  and RGTI; what any arm does on the other 13 narrative nights (only their pool sizes and the
  lane's own row names were seen).
- So 12-03 is the fitted case. **The other narrative nights are the real test**, and a single case
  is a single case.

## The rule

A deterministic, zero-model step added AFTER the narrative lane's own grouping call. The lane's
call, its prompt and its alert-only population are unchanged. Every threshold is borrowed from a
constant that already exists; none is new.

**Pool for night D** — a ticker qualifies when all hold:
1. it has a scan-log row on D with a recorded gap ≥ `ep_detector.MIN_GAP_PCT` (9.0) at any tick;
2. it has an RS score row on D (the scored universe — so nothing below the $5 floor; the EP and
   scoring universe is not changed);
3. it is not already a member of the narrative being extended (an alert that the lane placed in a
   DIFFERENT narrative, or left unplaced, is in the pool — that is how a two-story name like FTNT
   is handled: it may sit in both).

**For each narrative N the lane's own call births or joins on D** (anchors = N's members that
alerted on D):

- **R1 — named in the story (same night).** Admit a pool ticker when BOTH families agree
  (`coverage_probe._families_agree`, the existing bar):
  - P1 names — `theme_axis_shadow.compute_name_attribution` as-is: the ticker's company name is
    in the evidence text of at least one anchor, OR at least one anchor's company name is in the
    ticker's own stored story for D;
  - P3 tape — `theme_axis_shadow.compute_co_movement` as-is: its market-adjusted move on D
    co-moves with the anchors' median move.
- **R2 — trades with the cohort (the re-sighting arm).** When N's members plus its R1 names form
  a basket of ≥ `BELONGING_MIN_BASKET_MEMBERS` (3) with usable history, admit a remaining D-pool
  ticker whose market-adjusted correlation with that basket is ≥ `ASSIGN_COMOVE_BAR` (0.35), the
  operator-signed 2026-09-13 membership test, same guards (≥30 overlapping sessions, sessions
  strictly before the run date). Evaluated on night D and re-evaluated each later night while N's
  row is inside the promote window (`_PROMOTE_WINDOW_DAYS`, 3 calendar days), always against
  **day D's pool** — so day D's own closes enter the test on D+1.
- **Cap.** Members stay ≤ `LANE2_REGISTRY_MAX_MEMBERS` (12). Alert-derived members are never
  evicted by a co-mover; co-movers fill the remaining room, R1 first, then R2 by correlation.
- **No keep-alive.** R2 never writes a new dated row, so the lane's frozen bound ("a narrative
  cannot be kept alive without fresh same-day evidence") is untouched.

**Where the co-movers land.** A separate `comover_tickers` list on N's row. The judge's
`active_narratives` feed, the lane's own roster and the seeded assignment pool keep reading
`tickers` only — byte-identical, so **the number of alerts whose judge payload changes is zero by
construction** (the replay asserts it). Only the promote path and the operator surfaces read
`tickers ∪ comover_tickers`. The 3-member promote floor, the allowlist and the birth gate are not
changed.

## The bar (stated before running)

**PASS** needs all of:
1. on night 12-03 or 12-04 the post-quantum narrative holds ≥ 3 members including at least one
   semiconductor name (LSCC or similar), one quantum name and one cybersecurity name;
2. that cohort **survives the promote path as prod runs it**: the birth gate's verdict against the
   point-in-time board is not `join` (prod acts on `join`; the "AI-era cybersecurity demand surge"
   cohort was held that way), so it would be written to the live board.

Anything less is **not a PASS**, and the live path is not built.

**False-positive read (all other narrative nights in 10-15..12-12).** Every admission is listed
and hand-read against its own stored story for the night:
- RIGHT — the stored story gives the narrative's driver;
- WRONG — the stored story gives a different, company-specific cause;
- UNVERIFIABLE — no stored story.
The load is **sane** when WRONG admissions are at most 1 in 4 of the verifiable ones, and no cohort
that the lane left under 3 members crosses the promote floor on WRONG admissions alone.

## What the replay cannot see (stated before running)

- The lane's model call is **not re-run** (no API key in this environment). The replay extends the
  narrative rows prod actually wrote each night — which is exactly the input the added step would
  have had.
- Stored story text in the extract is cut to 500 characters; prod holds up to ~10k. P1 in the
  replay is therefore a **lower bound** on what prod would name.
- The extract has no SPY series: the market leg is the equal-weight mean return of the scored
  universe. It has 41 sessions, not 60: R2 is run on what exists (it needs ≥ 30), so one large day
  weighs more than it would in prod.
- Company names come from a present-day lookup, not prod's cached names.
- One case. A PASS here would still be a single-case fix and is labelled so.

---

# RESULTS — replay 10-15..12-12 (added after the pre-registration commit `3a6274bd`)

Probe: `scripts/probes/_cross_industry_comover_replay_1213.py` (read-only, $0, no model call; it
imports the live primitives as-is). One run, output captured once.

## Verdict: NOT A PASS — the live path is not built

| bar | result |
|---|---|
| 1. members by 12-04: a semi, a quantum and a cyber name | **met on the night of 12-03** — 2 members became 12 |
| 2. the cohort survives the promote path | **not met** — the birth gate reads it as a re-mint of the Fading quantum theme and holds it |
| false-positive load sane (≤ 1 wrong in 4) | **not met** — 10 of the 14 checkable admissions were wrong by the pre-stated read |

## Post-quantum on the night of 12-03

| how admitted | names |
|---|---|
| the lane's own call (alerts) | NET, IONQ |
| R1 — its stored story names Cloudflare, and it moved with them | FTNT, FFIV |
| R2 — traded with the cohort over the sessions BEFORE 12-03 | QBTS 0.66, RGTI 0.64, PANW 0.63, OKTA 0.63, QNT 0.60, ZS 0.59, **LSCC 0.57**, RMBS 0.56 |
| passed R2 but turned away at the 12-member cap | SAIL, NTSK, RBRK, CRWD, RSI |

- So the cohort the operator described was reachable the same night: semis (LSCC, RMBS), quantum
  (IONQ, RGTI, QBTS, QNT), cybersecurity (NET, FTNT, FFIV, PANW, ZS, OKTA).
- LSCC's 0.57 uses only sessions before the event, so it is not produced by the 12-03 jump.
- **FTNT (two stories)** ends up in both cohorts: the lane put it in the cybersecurity cohort, R1
  adds it to post-quantum because its own story names Cloudflare.

## Why it still would not have reached the board

The birth gate measures overlap against the SMALLER of the two groups. The live quantum theme has
5 names; the 12-name cohort holds 4 of them.

| live theme (12-03) | shared names | overlap as the gate measures it | share of the cohort |
|---|---|---|---|
| Quantum Computing Hardware Pure-Plays (Fading, 5 names) | IONQ, QBTS, QNT, RGTI | **0.80 → held as a re-mint** | 0.33 |
| Network Security & Zero-Trust Edge (17 names) | FTNT, NET, OKTA, PANW, ZS | 0.42 | 0.42 |

- The same holds for smaller versions: NET + IONQ + FTNT alone is 2 of 3 inside the cybersecurity
  theme (0.67); NET + IONQ + FTNT + FFIV is exactly 0.50. Any post-quantum cohort built from names
  that already sit in their industry themes is held.
- Prod evidence that the gate acts this way on this lane: "AI-era cybersecurity demand surge" has
  had 4–7 members since 11-19 and has zero rows on the live board; its ledger row reads `join` →
  Network Security.
- **This is the wall for a cross-industry theme, and it is not the member floor.** By definition
  its names already live in single-industry themes.

## False positives — every admission in the window

17 admissions, on 2 of the 14 narrative nights (11-06 and 12-03); the other 12 admitted nothing.

| night | narrative | name | arm | read against its own stored story |
|---|---|---|---|---|
| 11-06 | Semiconductor equipment relief rebound | KLAC | R1 | RIGHT — "part of a broad semiconductor-equipment rebound, alongside ASML and Lam Research" |
| 12-03 | Post-quantum | FTNT, FFIV | R1 | RIGHT — post-quantum warning |
| 12-03 | Post-quantum | RGTI | R2 | RIGHT — post-quantum push |
| 12-03 | Post-quantum | QBTS, QNT | R2 | WRONG by the rule — each has its own company news (he names QNT as a member, so the read is strict) |
| 12-03 | Post-quantum | OKTA, RMBS | R2 | WRONG — earnings rebound; an analyst target |
| 12-03 | Post-quantum | PANW, ZS, LSCC | R2 | UNVERIFIABLE — no stored story |
| 12-03 | AI-era cybersecurity | CRWD, FFIV | R1 | WRONG — their story is the post-quantum warning, not Palo Alto's results |
| 12-03 | AI-era cybersecurity | OKTA, SAIL, QLYS, RMBS | R2 | WRONG — own earnings / analyst targets |

- Checkable: 14. RIGHT 4, WRONG 10. Unverifiable: 3.
- **R1 (named in the story) is narrow but mostly right**: 5 admissions, 3 right; the 2 wrong ones
  are the same day's rally filed under the neighbouring cohort.
- **R2 (the tape) does not discriminate among one day's gappers.** Of the names it could judge it
  passed 13 of 20 for post-quantum, and 17–18 of about 20 for the AI data-centre cohort (all turned away
  only because that cohort is already at the 12 cap). Re-run the next night, with the event day
  inside the window, it also passed BIIB, SAIC, RSI and TAC — a lupus drug, a government
  contractor, a betting company. Most stocks that gap 9% on a risk-on day trade with a high-beta
  technology basket.
- No cohort crossed the 3-member floor other than post-quantum.
- Alerts whose judge payload would change: 0 (the lane's `tickers` are never written).

## What the replay could not test

- R2 could only be judged from 12-01 (the extract starts 10-15 and the test needs 30 sessions), so
  its false-positive read rests on **3 nights**.
- No second under-3-member cross-industry cohort exists in the window. **Post-quantum is one case.**
- The limits stated before the run all applied (500-character stories, no SPY series, 41 sessions,
  close-to-close moves).

## What the case shows, in order of weight

1. **The birth gate holds cross-industry cohorts as re-mints.** Even a complete cohort is held.
2. **Names a trade filter rejects are never researched.** LSCC, PANW, ZS and ARQQ had no stored
   story on 12-03 (8 of the 25 pool names), so nothing in the system could tie them to the story.
3. **Name-matching finds 2 of the 4 non-alerted movers whose stored story IS the post-quantum
   warning** (FTNT, FFIV; it misses CRWD and RGTI because their text names the event, not a
   member company). Matching a story needs the model; token overlap was already tested and rejected
   (`docs/architecture/theme_engine.md`, 2026-09-08).
4. **The tape is useful only as a second check**, never as the admission test for a day's gappers.

## Next best rule (not built — needs his rulings and one paid replay)

- Give the narrative lane a SECOND model call, separate from the existing one: tonight's
  narratives plus the same-day movers that did not alert, each with its stored story; the model
  returns only movers that share a narrative's story. The tape (R2, sessions before the event
  only) is then a confirming check for names with no story, not the test.
- Land the result in `comover_tickers` exactly as designed above (the judge's feed untouched).
- It can only be proven with the model: 14 narrative nights, one small call each.

## Operator decisions this surfaced

1. **Birth gate, cross-industry cohorts.** Today a narrative cohort is held when a live theme
   holds half of the smaller group. Measured against the COHORT instead, post-quantum reads 0.33
   (quantum) and 0.42 (cybersecurity) and is born on the night of 12-03 with 12 names; "AI-era
   cybersecurity" (11 of 13 inside Network Security) is still held. A birth-gate change — his call.
2. **A Fading theme as the thing a new cohort is folded into.** The quantum theme was Fading when
   it absorbed the post-quantum cohort. His call whether a Fading theme should block a birth.
3. **Research the names a trade filter rejects** (cooldown / extension), for themes only. On 12-03
   that is 8 names; it costs one story fetch each.
4. **The $5 floor** keeps LAES, BTQ and WKEY out of scoring entirely. Not touched here.
