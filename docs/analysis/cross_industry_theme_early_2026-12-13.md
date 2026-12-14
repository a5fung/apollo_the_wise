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
