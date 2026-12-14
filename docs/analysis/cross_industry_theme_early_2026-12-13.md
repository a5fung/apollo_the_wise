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

# RESULTS — replay 10-15..12-12 (added after the pre-registration commit `c18ec2dd`)

Probe: `scripts/probes/_cross_industry_comover_replay_1213.py` (read-only, $0, no model call; it
imports the live primitives as-is). A first run built the tape basket from R2 names as well and
let carried co-movers exceed the 12 cap — both against the pre-registration; fixed and re-run, and
the 17 admissions did not change. Numbers below are from the corrected run.

## Verdict: NOT A PASS on the pre-registered terms — the live path is not built

| bar | result |
|---|---|
| 1. members by 12-04: a semi, a quantum and a cyber name | **met on the night of 12-03** — 2 members became 12 |
| 2. the cohort survives the promote path | **not met** — the 12-name cohort the rule produces is held by the birth gate as a re-mint of the quantum theme |
| false-positive load sane (≤ 1 wrong in 4, by the stored-story read) | **not met** — 10 of the 14 checkable admissions read wrong |

Both failures are narrower than "the idea does not work"; see the two sections after the table.

## Post-quantum on the night of 12-03

| how admitted | names |
|---|---|
| the lane's own call (alerts) | NET, IONQ |
| R1 — its stored story names Cloudflare, and it moved with them | FTNT, FFIV |
| R2 — traded with the cohort over the sessions BEFORE 12-03 | QBTS 0.66, RGTI 0.64, PANW 0.63, OKTA 0.63, QNT 0.60, ZS 0.59, **LSCC 0.57**, RMBS 0.56 |
| passed R2 but turned away at the 12-member cap | SAIL, NTSK, RBRK, CRWD, RSI |

- The cohort the operator described was reachable the same night: semis (LSCC, RMBS), quantum
  (IONQ, RGTI, QBTS, QNT), cybersecurity (NET, FTNT, FFIV, PANW, ZS, OKTA).
- LSCC's 0.57 uses only sessions before the event, so the 12-03 jump did not produce it.
- **FTNT (two stories)** ends up in both cohorts: the lane put it in the cybersecurity cohort, R1
  adds it to post-quantum because its own story names Cloudflare.

## Failure 1 — the birth gate, and exactly when it holds the cohort

The gate holds a new cohort when a live theme shares at least half of the SMALLER group
(`find_join_target`, run on the 12-03 and 12-04 boards; prod acts on that verdict for a first
crossing).

| cohort tested against the 12-03 board | gate |
|---|---|
| NET, IONQ (what the lane wrote) | held — half inside the 17-name cybersecurity theme |
| + FTNT | held — 2 of 3 inside cybersecurity |
| + FFIV (the R1-only cohort) | held — exactly half inside cybersecurity |
| + LSCC (5 names) | **born** |
| + RGTI (6 names) | **born** |
| + QBTS (7 names, three quantum names) | held — 3 of the quantum theme's 5 |
| 9 names: the 6 above plus RMBS, PANW, ZS | **born** |
| the 12 names the rule produces (four quantum names) | held — 4 of the quantum theme's 5 (0.80) |

- So the gate does not hold every cross-industry cohort. It holds one that is **cyber-heavy and
  small** (half its names inside the cybersecurity theme) or that carries **three or more of the
  five quantum names** — the quantum theme is small, so three names is already more than half of it.
- The rule fills the cohort by correlation, and the quantum names correlate best, so it pulled
  four of them and tripped the second condition. A balanced cohort of 5, 6 or 9 names is born.
- The quantum theme was **Fading** on 12-03. A Fading theme still blocks a birth; only a Retired
  one does not.
- Prod evidence the gate acts on this lane: "AI-era cybersecurity demand surge" has had 4–7
  members since 11-19 and zero rows on the live board; its ledger row reads `join` → Network
  Security. (The acting mode is inferred from that row; it was not read from prod.)

## Failure 2 — the false-positive read, and what it does and does not say

17 admissions, on 2 of the 14 narrative nights (11-06 and 12-03); the other 12 admitted nothing.

| night | narrative | name | arm | read against its own stored story |
|---|---|---|---|---|
| 11-06 | Semiconductor equipment relief rebound | KLAC | R1 | RIGHT — "part of a broad semiconductor-equipment rebound, alongside ASML and Lam Research" |
| 12-03 | Post-quantum | FTNT, FFIV | R1 | RIGHT — post-quantum warning |
| 12-03 | Post-quantum | RGTI | R2 | RIGHT — post-quantum push |
| 12-03 | Post-quantum | QBTS, QNT | R2 | WRONG by the rule — each has its own company news |
| 12-03 | Post-quantum | OKTA, RMBS | R2 | WRONG by the rule — earnings rebound; an analyst target |
| 12-03 | Post-quantum | PANW, ZS, LSCC | R2 | UNVERIFIABLE — no stored story |
| 12-03 | AI-era cybersecurity | CRWD, FFIV | R1 | WRONG — their story is the post-quantum warning, not Palo Alto's results |
| 12-03 | AI-era cybersecurity | OKTA, SAIL, QLYS, RMBS | R2 | WRONG by the rule — own earnings / analyst targets |

- Checkable: 14. RIGHT 4, WRONG 10. Unverifiable: 3. By the pre-stated read the load is not sane.
- **The read is strict, and it is the read that failed, not obviously the tape.** It marks QNT
  wrong — a name the operator himself gave — because QNT's stored story is its own research
  milestone; it cannot check LSCC at all.
- **Post-hoc cross-check by industry (not pre-registered, labelled as such).** On the event
  night, against post-quantum, the tape passed 13 names: 12 are cybersecurity, quantum or
  semiconductor names and 1 is not (RSI, a betting company). It failed 7: QLYS and six unrelated
  names (TAC, BIIB, SAIC, FIVE, SGHC, CNM). Against the cybersecurity cohort the same night it
  passed OKTA, SAIL, QLYS, RMBS and failed every quantum name.
- **The next-night re-run is loose.** With the event day inside the window it also passed BIIB
  and TAC against post-quantum, and BIIB, SAIC, RSI and TAC against the cybersecurity cohort (none
  admitted — the cohorts were full). One large day dominates a 34-session window, the limit stated
  before the run; prod's 60 sessions would dilute it, by an amount not measured here.
- The AI data-centre cohort passed 17–18 of about 20 names (all turned away, the cohort is at the
  cap). They were not hand-read — several are miners and power names that may well belong — so
  this is not counted either way.
- No cohort other than post-quantum crossed the 3-member floor. Two existing cohorts were widened:
  AI-era cybersecurity 6 → 12 and semiconductor equipment 3 → 4.
- Alerts whose judge payload would change: 0 **by design** (the lane's `tickers` are never
  written); the replay did not measure it.

## What the replay could not test

- R2 could only be judged from 12-01 (the extract starts 10-15 and the test needs 30 sessions), so
  everything said about the tape rests on **3 nights**.
- No second under-3-member cross-industry cohort exists in the window. **Post-quantum is one case.**
- The name-continuity step that runs before the gate (`_canonicalize_theme_names`, exact
  ticker-set match) was not replayed; it renames, it does not hold.
- The limits stated before the run all applied (500-character stories, no SPY series, 41 sessions,
  close-to-close moves).

## What the case shows, in order of weight

1. **The names were findable the same night with primitives the engine already has.** The lane
   simply never looks past the alerts.
2. **Names a trade filter rejects are never researched.** LSCC, PANW, ZS and ARQQ had no stored
   story on 12-03 (8 of the 25 pool names), so only the tape could reach them.
3. **Name-matching finds 2 of the 4 non-alerted movers whose stored story IS the post-quantum
   warning** (FTNT, FFIV; it misses CRWD and RGTI because their text names the event, not a
   member company). Matching a story needs the model; token overlap was already tested and
   rejected (`docs/architecture/theme_engine.md`, 2026-09-08).
4. **Which names fill the cohort decides whether the birth gate lets it through.** Filling by
   correlation produced the one mix the gate holds.

## Next best rule (not built — it must be pre-registered and tested on a NEW case)

- R1 as tested, plus the tape on the event night only (sessions before the event; no next-night
  re-run), judged against his read of the theme rather than against each name's own story.
- A fill order that is not "highest correlation first" — for example keeping the industries in
  balance — so the cohort is not dominated by the one group that trades most alike.
- Optionally a SECOND, separate model call that reads the non-alerted movers' stored stories
  against tonight's narratives; it needs an API key to replay (14 narrative nights).
- 12-03 cannot be the test for any of these: it has been seen.

## Operator decisions this surfaced

1. **Birth gate and a small live theme.** A new cohort carrying 3 of the quantum theme's 5 names
   is folded into it, whatever else the cohort holds (the 12-name post-quantum cohort: 4 quantum
   names, 8 others). Measured as a share of the COHORT the same overlap is 0.33. Whether a
   cross-industry cohort should be judged that way is his call; "AI-era cybersecurity" (11 of 13
   inside Network Security) is held under either measure.
2. **A Fading theme blocking a birth.** The quantum theme was Fading when it would have absorbed
   the cohort. His call.
3. **Research the names a trade filter rejects** (cooldown / extension), for themes only. On
   12-03 that is 8 names, one story fetch each.
4. **The $5 floor** keeps LAES, BTQ and WKEY out of scoring entirely. Not touched here.

---

# SECOND REPLAY — after his rulings (2026-12-13), same pre-registered bar

**What changed before this run**
- His "no": a Fading theme folds a new cohort only when it holds half of the NEW cohort
  (shipped, `theme_birth_gate.find_join_target`).
- A theme-only story fetch for gappers the trade filters reject (shipped,
  `theme_story_fetch.py`).
- The tape arm (R2) is dropped; membership is story-backed R1 only.

Run: the same probe with `r1` (read-only, $0).

## Verdict: FAILS the same bar — the membership change is not shipped

| bar | result |
|---|---|
| a semi + a quantum + a cyber name by 12-04 | **not met** — NET, IONQ, FTNT, FFIV; no semiconductor name |
| survives the promote path | **not met** — held as a join to the live cybersecurity theme (2 of 4 = 0.50; that theme is Nascent, so the rule is unchanged) |
| false-positive load (≤ 1 wrong in 4) | **not met** — 5 admissions, 2 wrong (CRWD and FFIV filed under the neighbouring cybersecurity cohort) |

- Cohorts born besides post-quantum: **0**. Two existing cohorts widened: AI-era cybersecurity
  6 → 8 (still held, as today), semiconductor equipment 3 → 4 (KLAC, right).
- **The replay cannot contain the fetched stories.** LSCC, PANW, ZS and ARQQ have no story for
  12-03 and one cannot be fetched as of that date. So this run tests R1 on the stories that
  already existed — which is the first replay's R1 — and says nothing about R1 with the new
  stories. That is untested, not disproven.
- **The gate ruling on its own works**: the first replay's 12-name cohort is no longer a join
  (quantum is Fading and holds 0.33 of the cohort; cybersecurity 0.42). That cohort needed the
  tape arm, which is dropped.

## What is left open

- **The bar now turns on one name's story.** On the 12-03 board NET + IONQ + FTNT + FFIV + LSCC is
  not a join and would be born. LSCC enters only if its fetched story names Cloudflare or IonQ
  (or theirs names Lattice) — unknown.
- Add PANW and ZS to that set and it is held again: 4 of 7 inside the live cybersecurity theme
  (0.57).

- A small cyber-heavy cohort (the lane's NET + IONQ, or the 4 R1 names) is still held by the LIVE
  cybersecurity theme. His ruling covers Fading targets only.
- R1 needs a member company named in the story. Two of the four movers whose story IS the
  post-quantum warning name no member (CRWD, RGTI).
- Test R1 again on the next cross-industry night, once `mi_theme_story_fetch` holds real stories
  for the rejected names.
