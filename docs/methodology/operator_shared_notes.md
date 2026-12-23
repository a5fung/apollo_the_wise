# Operator-shared methodology notes (verbatim capture log)

> 📜 **THE PRINCIPLES (P1-P10) + THE GOAL live in `docs/roadmap/ep_profitability_program.md` § THE PRINCIPLES.** Read them before any analysis, card or proposal here — they are the operator's own rules, in precedence order, and they govern this document. Cite by name (P1, P2…). ⚖ THE LINE sits above all of them.


**Why this file exists:** tweets / screenshots / notes the operator shares in chat live only in
conversation context, which gets compacted — and image content is LOST in summarization. They were
not being captured, so critical methodology shared "yesterday" became unrecoverable (operator
called this out 2026-06-16). **RULE (memory `feedback_capture_operator_shared_notes`): the moment
the operator shares a tweet / image / note with methodology, transcribe it VERBATIM here in the same
turn**, with date + source + how it maps to the build. Append-only; newest at top. This is the
durable home that survives context compaction — grep here before asking the operator to re-explain.

---

## 2026-08-07 — the 620-CHART (Gil Morales / theowltrader.com), operator-shared: article + 2 screenshots

**Full spec captured separately at `docs/methodology/620_chart.md`** — it ran long enough (source
article, both worked examples, the process-ordering constraint, and a computed TEAM example) to
warrant its own file. This entry is the index pointer so the append-only log stays the single place
to grep.

⚠ **CAPTURE FAILURE THAT PROMPTED IT:** the operator had shared this "a while back" and asked
2026-08-07 whether we still had a record. **We did not** — nothing in memory, nothing in the repo.
It was shared in a session whose context is gone and was never transcribed here, which is exactly
what this file exists to prevent. The governing memory `feedback_capture_operator_shared_notes`
was ALSO missing from the memory directory; written on 2026-08-07.

**The essentials** (detail in the dedicated file):
- 5-min candles · 6-EMA + 20-EMA · MACD on the same 6/20 periods · eSignal `(6,20,C,9)`, where the
  trailing digit is an auto-fill the author does not tune.
- **MACD cross is the SIGNAL; the 6-over-20 EMA cross is CONFIRMATION and lags ~1 hour** — by then
  price is "well up and away from the original entry".
- MACD **stretch** (fast pulling from slow) marks extension; its flattening is his take-profit.
- The 20-EMA is the intraday guide rail.
- The author calls it **"a tool, NOT a trading system"**, twice, and subordinates it to price (his
  NVDA short came from the $400 Century Mark alone, MACD only confirming).

⚖ **THE CONSTRAINT THAT GOVERNS ANY EVAL** (operator, verbatim): *"it's critical to note that 620
is used to fine-tune entry, not stock selection or only entry tool. In TEAM's case, it's already an
EP, it already has the fundamentals, the software theme and daily chart etc. I used 620 to pick
entry after all this already lined up."* → the 620 is the LAST step; testing it standalone across
all names measures something he never does.

**Worked example, computed from real bars — TEAM 2026-08-07** (he entered $144.39 on the same stock
Apollo was stopped out of at $143.21 that morning): MACD stretched to −1.86 at 11:10 ET, turned up
11:15, bullish cross 11:40, his entry ~12:05, 6/20 EMA cross 12:25. He entered ~25 min AFTER the
MACD signal and ~20 min BEFORE the EMA confirmation. His stated rule — *"I waited for the 6 period
stretched and turning while price chart also forming bottom"* — is three computable conditions.

**Maps to the build:** PLAN #545 (entry/exit tactics program) — the one specifiable piece of the
"other technicals" behind his delayed entries. Population for any sweep = the Day-1 stop-out set
(names already qualified), NOT all names.

---

## 2026-06-27 — ANTICIPATION coil POSITIVE EXAMPLES + the detector's structure gap (operator-shared, charts) — grounds setup #354

Operator reviewed the anticipation labeling worksheet (258 post-RMV-fix candidates) and flagged it's
STILL wrong, both directions. Verbatim:
- The shown candidates are **"average setup at best, most of them don't look tight at all or there's no
  basing at all."** Many are **"a dip then rise, then continue to rise and that is counted as tightness,
  there's no coiling in the structure itself, the range is wide and loose."**
- Real coils are **MISSING** (false negatives): **"GH... clear run up and a clear flat basing structure,
  and the past few days broke out from it"** does not appear. **"HNGE is another one that looks great on
  the chart, clear run up, clear tight basing, clear break out."**

**HNGE (Hinge Health, 1D) — 2 charts shared (wide + zoom), the canonical positive structure:**
- Prior runup (steep advance into the area).
- A **FLAT, SIDEWAYS base**: price oscillates inside a **tight HORIZONTAL band** (operator drew the flat
  resistance line across the top). Small, range-bound candles, **NOT trending**; sits ON the rising MAs and
  **HOLDS the level** (no breakdown) ~12–15 days.
- **Breakout** up through the flat top on a big expansion candle.

**GH — operator-described (not charted): clear runup → clear flat basing → broke out the past few days.**

**The positive-class structural features the detector MUST encode (what the operator's eye uses, that RMV
alone does NOT):**
1. **FLATNESS** — the base oscillates around a LEVEL (near-zero slope), not climbing. (The admitted garbage
   was DIRECTIONAL: dip→rise→rise.)
2. **ABSOLUTE tightness** — a genuinely NARROW band, not just contracting-relative-to-the-runup (Gemini's
   "6% is still a chainsaw" point, 2026-06-27 RMV review).
3. **HOLDS + a clean flat RESISTANCE line** — the flat top that becomes the breakout pivot.

**Implication:** RMV (relative volatility contraction) **cannot carry coil-detection alone** — it must be
PAIRED with STRUCTURAL gates (flatness/sideways + absolute narrow range + flat-top pivot). The worksheet's
candidate-SELECTION is the problem, not just the RMV thresholds. CALIBRATE from the operator's known-good
coils (GH, HNGE, + more) as the POSITIVE class — reverse-engineer the shared structure — NOT from the
detector's flawed candidate set (same data-grounded move as the 6/15 Pradeep cohort). Open diagnostic: are
GH/HNGE missing because of (A) structure-detection (gates reject flat bases / rank grinds higher) or (B) the
worksheet is a STALE 6/22 snapshot (their bases may have formed AFTER 6/22)? → the GH/HNGE bar-pull
diagnoses it. (RMV recalibration that preceded this: commit 20c9c06; #387 = the M&A/buyout false-positive.)

**RMV-creator reference chart (DOCU, 1D, from the video) — operator-shared 2026-06-27:** the creator
annotates **"Tight Areas/Ranges"** (low-RMV, the coiled spring) → then BOTH **"Expansion Up"** AND
**"Expansion Down."** KEY: **RMV is DIRECTION-AGNOSTIC** — a tight area precedes an expansion EITHER way
(the creator labels up- and down-expansions off the same tight zones). RMV finds the SPRING, not the
DIRECTION. This is exactly why ranking on RMV alone over-admits — it flags every tight zone, including
ones that resolve DOWN or are mid-trend pauses. The bullish anticipation setup = RMV (the spring) **+**
the bullish STRUCTURE/CONTEXT (post-runup + a flat, holding base → biases the break UP). The creator's
own rule (video summary): RMV is highest-probability **"up the right-hand side of a BASE"** or **"first
pullbacks to key MAs in an uptrend"** — i.e. RMV INSIDE a structure, never RMV alone. → The fix shape:
the STRUCTURE (post-runup + flat/holding base) is the GATE; RMV is the TIMING within it — not RMV ranking
the whole universe.

**Gemini diagnosis of the worksheet garbage (operator-shared 2026-06-27, builds on the above):** the bulk
of the false positives are **3–4 day post-runup PAUSES, not bases.** Mechanism: the 15-bar RMV baseline
straddles the vertical runup leg; when the base is only 3–4 days old, the tiny recent 3-bar numerator vs
the runup-inflated 15-bar denominator → rmv≈0 on a stock that "just stopped hyperventilating 72 hours ago"
— a structural pause, not a base. (PAYO baseD 4/rmv 0; NUVL baseD 6/rmv 0; PTGX baseD 4/rmv 22.) Bonde/Qulla
require a STABLE anchor — 3–4 days is a micro-swing, not a daily-chart base. FIXES (pre-RMV gates): **(1)
baseD floor ≥ 6–7** (current gate 3–20; forces a recognizable horizontal pivot + a loose-hands shakeout).
**(2) absolute NTR_3d cap < ~3–4%** (beta-adjusted) — relative contraction paired with an absolute ceiling,
reject high-beta chainsaws regardless of the relative rmv. Keep the shadow gate at 30 to finish the batch.
**CAVEATS (mine, NOT Gemini's, surfaced to the operator):** (a) Gemini INFERRED the labels (assumed
ROKU/ZVRA=G) — it does not have them; operator said ALL shown are poor, so "the G's passed" is unvalidated.
(b) baseD+NTR fix the false POSITIVES but NOT the false NEGATIVES (GH/HNGE missing) — separate diagnostic.
(c) baseD+NTR give duration+tightness but NOT FLATNESS — a 6-day low-NTR GRIND still climbs; the operator's
flat-sideways check (HNGE) is the piece Gemini omits. The 15-bar baseline spanning the runup is INTENDED
(not the bug); the bug is the baseD floor admitting 3-day pauses where the baseline is ~all runup.

---

## 2026-06-22 — HTF (High Tight Flag) blueprint (operator-shared, Gemini research) — grounds setup #356

Operator shared this to GROUND the HTF setup (the former flag → its OWN setup, #356) so we can
quick-start even if not shipping today. Canonical HTF spec + primary sources. Verbatim:

**FLAGPOLE (surge):** price surges **90–100%+ in 4–8 weeks**. O'Neil's original = **100–120% in 4–8
weeks** (modern scanners relax to 90% to catch near-doubles). Scanner signature: **C ≥ 1.9 × C₄₀**
(close ≥90% above the close 40 trading days ago) OR **High₄₀ ≥ 1.9 × Low₄₀**. Lookback 40 days (~8
wks); tighten to 20 for faster 4-wk flagpoles. *Shows undeniable institutional demand / extreme momentum.*

**FLAG (consolidation):** a SHALLOW pullback of **≤10–25% from the high**, lasting **3–5 weeks**
(sometimes 5–10 days). Scanner: **Close ≥ 0.75 × High₄₀** (within 25% of the 40-day high). Plus volume
DRIES UP + daily ranges CONTRACT tightly on the right side of the flag (the coiled spring). *Rejects
pump-and-dumps: if it doubles then gives back >25%, the trend is broken.*

**TREND:** price above the 10/20/50-day MAs; a Stage-2 uptrend (Minervini) before the flag forms.

**LIQUIDITY / VOL:** ADV > 500,000 shares; ADR > 4%.

**CATALYST:** the flagpole is backed by a massive fundamental catalyst — revolutionary product / a
"monster" earnings surprise (O'Neil) / an Episodic Pivot (earnings gap, FDA, defense contract — Qulla).

**ENTRY:** WAIT for the breakout above the flag's downtrend line / the absolute high of the flag, on a
MASSIVE volume surge (project ≥150% of ADV in the first 30–60 min). Pivot = the high of the TIGHTEST
daily candle on the right side of the flag. Order = **Buy Stop Limit 5–10¢ above the pivot** (only buys
on the break; protects vs slippage on a wild gap). DO NOT buy early in anticipation.

**STOP:** just below the low of the flag's tightest consolidation day, OR below the 10/20-day EMA.
Pivot-low = 1–2% below the tightest multi-day contraction. Hard max-loss cap **5–8%** from entry.

**SIZING:** risk **0.5–1%** of equity. `Shares = Equity × Risk% / (Entry − Stop)`.

**MANAGEMENT:** (1) scale out **33–50% into strength 3–5 days** after the breakout; (2) move the
remainder's stop to **breakeven**; (3) trail the runner on the **10/20-day EMA** — sell the rest ONLY
on a daily close below it. **TARGET:** measure the flagpole height ($) + add to the breakout point
("stocks that double tend to double again").

**SOURCES:** **O'Neil** (*How to Make Money in Stocks* — the ORIGINATOR: 100–120%/4–8wk flagpole,
≤10–25%/3–5wk pullback, fundamental catalyst; the rarest/most powerful pattern). **Minervini** (*Trade
Like a Stock Market Wizard* — HTF under the VCP umbrella: progressive tightening 20%→10%→4% + extreme
volume dry-up; Stage-2 prerequisite; buys the pivot on high volume). **Qullamaggie** (open-sourced —
EP-ignited flagpoles, shorter 5–10 day flags, scale at 3–5 days + trail the 10/20-EMA; cites O'Neil).
MarketSmith (O'Neil's team) HTF webinar. **ThinkScript/TC2000 scanner provided** (the two signatures:
the 90%+ 40-day surge + the ≤25% pullback near the 40-day high).

**HOW THIS MAPS TO OUR BUILD (#356):** the live `flag_detector` uses an UNSOURCED **50%/60d** runup;
HTF's sourced spec is **90%/40d surge + ≤25% pullback near the 40d high** (tighter/stronger than the
current 50%/60d). The HTF rebuild reconciles `flag_detector` to THIS spec (90%/40d, ≤25% pullback,
breakout entry on volume, the EMA-trail management). Load-bearing `/flags` → CHANGE_PROCESS + N≥10
backtest + sign-off.

---

## 2026-06-22 — Gemini cross-reference: full Pradeep Bonde Anticipation blueprint (operator-shared)

Operator shared this as a precise cross-reference for the #270 consolidation-play DEFINITION (after
the consolidation detector was found firing on declines/uptrends — it never enforced a real
consolidation). This is the canonical spec we BUILD TO. Verbatim:

**1. THE VELOCITY LEG (run-up).** Two universes:
- **Universe A (established trend):** Baseline Trend Intensity `C / C_65 > 1.05` (today's close ≥5%
  above the close 65 days ago — grinding up, filters chop/downtrends) AND Velocity `15%+ thrust over
  the last 10 days`.
- **Universe B (Episodic Pivot):** 10-day gap scan for `L > H_1 AND V > V_1` (today's low strictly
  above yesterday's high + volume surge).

**2. THE CONSOLIDATION PHASE ("coiled spring")** — a valid consolidation is defined by FOUR
dimensions; violate ANY one → the setup is VOIDED:

- **DEPTH (price retracement) — "holds the gains":**
  - **Upper Third Rule:** consolidate NEAR THE ABSOLUTE HIGH of the thrust; should NOT retrace more
    than **20–30% of the preceding move**.
  - **One-Strike Breakdown Rule:** during the consolidation, a **MAXIMUM of ONE** daily breakdown of
    **≥4%**. Two days of 4%+ drops → accumulation structure is broken → DISCARD.
  - **MA support:** price pauses long enough for the 10 EMA / 20 SMA to catch up (dynamic support).
- **DURATION (time):** **3 to 20 trading days** sideways. Sweet spot **4–10 days** (short = more
  explosive secondary burst; months-long = no urgency).
- **RANGE (volatility contraction):** intraday swings must SHRINK left→right; daily ranges (H−L)
  progressively tighten, closes tightly clustered. INVALID = "drunken man walk" (wild intraday swings,
  long wicks, gap-up-close-low then gap-down-close-high — chaotic, untradable). VALID = "linear and
  orderly." Ripe when it culminates in a **Narrow Range (NR) day**:
  - **3-bar total range ≤ 1.5%**
  - **Final daily range ≤ 0.3%**
  - Daily contraction scan: today's close within a **1% band** of yesterday's close.
- **VOLUME (the footprint):** volume dries up SYMMETRICALLY with the range. Absolute contraction:
  tightest-day volume is **well below the 50-day average** AND a fraction of the velocity-leg volume.
  Red-day volume during the pause < up-day volume during the velocity leg (institutions NOT dumping).
  The "dead" day: the narrowest-range day just before the breakout has the LOWEST volume of the whole
  3–20 day sequence (absolute equilibrium).
- **FLOAT:** < 25M shares (ideal < 10M) — low supply + catalyst = the friction for a rapid burst.

**3. TRIGGER:** Buy Stop just above the high of the narrow-range day (or OPG to execute at the opening
print on a slight gap out of the tight range).

**4. RISK / EXECUTION:**
- **Stop:** hard stop just below the low of the narrow-range day or the bottom of the 3-day tight
  block. Risk typically **2–4%**.
- **Exit:** target a Momentum Burst of **8–20% in 3–5 days**. Sell **30–50%** into the initial thrust
  (often within 1–2 days). Move the remainder's stop to **breakeven** immediately; trail the rest;
  cut it if the burst fades.

**HOW THIS MAPS TO OUR BUGS (the divergences to fix, not a new definition):**
- DEPTH is the missing "holds near the high" gate — Upper-Third (≤20–30% retrace) + One-Strike (≤1
  daily 4% breakdown). This is what cleanly rejects BTU/UFO/DRUG (multi-day 4%+ declines) that the
  code lets in.
- RANGE must be VOLATILITY-RELATIVE + a progressive contraction culminating in an NR day — NOT the
  absolute `≤7%` range `is_entry_tight` uses (which admits quiet declines + drops high-ATR leaders).
  Reconciles with the operator's own 6/16 note ("absolute range fails; ATR-normalized is the shape").
- A rising name (PTGX) is still in the velocity leg, not consolidating → no NR day → no trigger.
- The runup anchor must be the velocity-leg peak with the consolidation strictly AFTER it (the STM
  anchor bug). The velocity definition (`C/C_65>1.05` + 15%/10d) is the run-up gate.

Source (operator-shared, Gemini synthesis of Bonde's published materials): Stockbee.biz, "Low Range
Bar Breakout Strategies" bootcamp (the 1% contraction + TTT params), "Stocks in Play: A Trading Guide"
(EPs + OPG), LuxAlgo Stockbee screener ports (TI65 `C/C_65>1.05`).

---

## 2026-06-19 — Operator label + Gemini EP analysis on BFLY 6/18 (the #344 catalyst-correctness case)

**Operator correction of Apollo's `routine` grade reasoning ("no named customer or partner; no
contract value"):** *"this is technically incorrect because the partner/customer is mid journey and
the contract value is $74M previously disclosed in 8k filing."*

**Operator label (HARD gate):** BFLY 6/18 **IS** an Episodic Pivot — `routine` is the WRONG grade.
Maps to #344 → the "should grade higher" branch: re-point the 6/22 gate at catalyst-CORRECTNESS, not
the cache fix.

Gemini's EP analysis the operator shared, verbatim:

> You are completely right—good catch. Q1 earnings were actually reported back on April 30th.
> Yesterday's gap up was driven entirely by an unexpected commercial partnership, not an earnings report.
>
> **The Actual Catalyst: Midjourney Medical**
> Midjourney announced the launch of a new division, Midjourney Medical, alongside a prototype
> full-body tomographic ultrasound scanner. The critical detail for Butterfly Network is that the
> current scanner prototype incorporates **40 Butterfly Ultrasound-on-Chip modules per system** under
> a co-development agreement. A previously filed agreement also disclosed up to **$74 million** in
> expected payments to Butterfly over a five-year term.
>
> **Does this qualify as an Episodic Pivot (EP)? Yes.** While earnings are the most common driver, an
> EP requires a fundamental, unexpected news event that permanently alters a stock's valuation
> trajectory and triggers massive institutional accumulation. A high-profile, hardware-scaling
> partnership hits that requirement perfectly.
>
> | EP Criteria | $BFLY Data (June 18, 2026) | Verdict |
> | :--- | :--- | :--- |
> | **Surprise Catalyst** | High-visibility AI hardware integration (40 chips/scanner) out of nowhere. | ✅ Pass |
> | **Volume Surge** | Traded ~60.4 million shares, completely dwarfing its average daily volume. | ✅ Pass |
> | **Price Action (The Close)** | Opened at $7.21, closed at $8.90 (+55.9%), just pennies off the High of Day ($8.94) — sustained buying, not a "gap and crap" exhaustion. | ✅ Pass |
> | **Thematic Resonance** | Directly attaches a MedTech hardware supplier to the massive AI infrastructure theme. | ✅ Pass |
>
> **Tactical View:** Textbook Episodic Pivot. Massive volume + strong close near highs confirm
> institutional demand absorbing overhead supply. The stock has effectively reset its base. Focus
> shifts to post-EP risk management — watching for a tight consolidation flag holding the upper half
> of the momentum candle without heavy distribution volume.

**The fix this scopes (to verify):** the catalyst was a MATERIAL escalation of an EXISTING partnership
(Midjourney named in the 6/18 PR; the $74M / 5-yr terms in a PRIOR 8-K that the grounded corpus did
NOT carry — replay found SEC=0 in-window, the deal 8-K is ~Nov-2025). So the grade was made without
the prior material-agreement context → likely a CORPUS-COMPLETENESS gap (surface prior agreement terms
when a PR updates an existing partnership) and/or a named-partner / materiality recognition gap — NOT a
cache-timing problem. CHANGE_PROCESS + N≥10 cohort + sign-off before any load-bearing grade change.

---

## 2026-06-16 — Pradeep Bonde (@PradeepBonde / stockbee), full ANTICIPATION thread (posted 2026-06-15)

The complete playbook for the anticipation setup = our #270. Verbatim, in chronological order (each
is Pradeep's post/reply in a Q&A thread; the quoted question is in parentheses where shown):

1. **3:58 PM** — "See my short list for today. Do you see what I look for in anticipation? **Multiple
   tight days.**" Short list: **$COO, $HYLN, $ALHC, $APPS, $NTAP.** (reply Mat: "$NOK $RXT would be
   tight day anticipatory entry today?")
2. **4:48 PM** — "**3 to 5 day hold if they break else close.**"
3. **5:07 PM** — "**All of my selections have recent catalyst and have a first leg of 15% plus in 10
   days or less and are up or down tiny amount today. Have series of tight days.** Does your
   selection meets that criteria?" (reply WatchlistGuy: "After a strong acceleration, I like to see
   the price moving in a tight range for days. Hyln is doing exactly that.")
4. **5:08 PM** — "Today in anticipation" (reply NavsariGuju: "Did you buy any of these today or on
   the break tomorrow?")
5. **5:21 PM** — "**Unless they have catalyst which my analysis shows has long term potential no.
   Exit by end of third 4th or 5 the day or 20% whichever is earlier**" (reply chris: "Do you hold
   anything after 3-5 days or exit fully? And how do you choose the # of days?")
6. **5:42 PM** — "**I use time stop. If the stock does not move, I close.**" (reply ursachi: "How do
   you manage names that hold near day-one highs for the next 3+ days? No movement whatsoever but
   staying close to entry and increasing gap risk day over day")
7. **5:59 PM** — "**I just move my stops aggressively to protect profit if it gaps or breakouts in
   first few minutes so it starts fading you out with profit. Genuine breakouts don't fade so you
   hold for 3 to 5 days.**" (reply EternalCipher: "how are you deciding which one to do a morning
   sell and which ones to hold for 3-5 days?")
8. **7:04 PM** — "**Price percent change today between -.4 and .4. That is the qualifying criteria.
   After that, I look for a series of tight days in the previous two bars. Plus some additional
   criteria like catalyst, and what is the buzz about the stock amongst the popular traders on
   Twitter.**" (reply Poor Pay Rich: "closing prices +/- .4% or actual candle of day within .4%
   range?" → it's the **close-to-close % change**, not the intrabar range.)
9. **7:25 PM** — "**2 quarters in a row of 39% plus sales growth and also projected growth for next
   4 quarters are 39% plus**" (reply Steadfast, re catalysts with long-term potential).

### The setup, decomposed (the canonical #270 spec — from the source)

**SELECTION / readiness (a name qualifies when ALL hold):**
- **Recent catalyst** (ideally long-term — see catalyst quality below).
- **A first leg of +15% or more in ≤10 days** (the prior acceleration/thrust). ⚠ NOTE: BROADER than
  our current WATCHED gate (+40% gap). Pradeep's thrust is a *15%/10d leg*, not a one-day +40% gap →
  our universe is likely too narrow (ties to the generalization + task #15).
- **Up or down only a TINY amount today**: |close % change today| ≤ 0.4% (the qualifying tight bar).
- **A SERIES of tight days** (multiple tight days; "price moving in a tight range for days" after the
  acceleration). Tightness is a RUN, not one day.
- **Buzz among popular traders on Twitter** (social/theme axis).

**CATALYST QUALITY (the long-term-potential bar):** 2 quarters in a row of **39%+ sales growth** AND
projected **39%+ for the next 4 quarters** — strong, sustained, accelerating REVENUE/SALES growth
(reinforces [[user_pradeep_revenue_over_eps]]: revenue is the signal).

**ENTRY:** anticipate — buy on the tight day (the day before), or on the break the next day.

**EXIT / management (derisk fast; catalyst-conditional leash):**
- **3–5 day hold IF it breaks; else close** (no break → close).
- **Time stop:** if the stock does not move, close it (don't let a dead name sit and accumulate gap
  risk day over day).
- **Aggressive stop-trail on a fast move:** if it gaps / breaks out in the first few minutes, move
  stops aggressively to protect profit so it "fades you out WITH profit." Genuine breakouts don't
  fade → you hold those 3–5 days. (This IS the day-0 giveback-trail / two-phase exit we backtested.)
- **Hard cap:** exit by end of day 3 / 4 / 5 OR +20%, whichever is earlier — **UNLESS** it has a
  catalyst with long-term potential, then hold longer. ⚠ This **CONFIRMS the catalyst-conditional
  leash is real Pradeep methodology** — our SSoT had it as "inconclusive / confounded by unsourced
  catalysts." It's not inconclusive in principle; it was just untestable on the backfill cohort.

### ARCHITECTURE — "CONSOLIDATION PLAYS POST A RUNUP" (the family; operator 2026-06-16)
**Umbrella name (operator): "consolidation plays post a runup."** anticipation, flags/continuation, and
U&R-on-the-consolidation are the SAME family (FAMILY A): a runup → a consolidation (tight base/coil) →
entry. Share ONE universe + ONE coil detection (undercut allowed). Differ on ONE axis — **ENTRY MODE
(when you enter):** Anticipate (in the coil, before the break) · Confirm/flag (on the confirmed break) ·
U&R (on undercut of the base/consolidation low → reclaim; tightest stop). EP NOT required for Family A
("anticipation can be from an EP but not necessary").

**U&R is a GENERIC MECHANIC, not a family member** (operator nuance 6/16): "price falls below SOME
reference point → reclaims it." Reference = a consolidation/base low (Family A), an EP low, an MA,
congestion, etc. Reusable across families (`fishhook_detector` + `anticipation.detect_gdl_reclaim` were
reclaim-mechanic implementations — `fishhook_detector` retired 2026-07-21, operator call; the mechanic
survives in `anticipation.detect_gdl_reclaim`). Do NOT treat U&R as owned by one family.

**Fishhook / delayed-EP are FAMILY B (the EP family), NOT Family A** (operator correction 6/16): a
delayed-EP REQUIRES an EP first (fishhook's gap-up IS the EP), then re-enters — often via a U&R on the
EP low. The EP is not an "optional gate on consolidation"; delayed-EP is its own EP-family play. **FAMILY
B = the EP family (MAGNA53 / 9M / delayed-EP / fishhook) = the NEXT rework, SEPARATE** from the current
Family-A build. ⇒ current scope tightens to Family A only; fishhook stays put. (2026-07-21 update:
fishhook_v3 was retired outright — operator call, discretionary re-entry doesn't belong in the automated
core — rather than staying put for the Family-B rework; the delayed-EP concept survives in #297/#314 for
a possible future non-fishhook approach.)

Anticipation is NOT a from-scratch detector — it's a sibling in FAMILY A sharing the substrate. Three
unification decisions:
1. **One shared, well-tuned UNIVERSE for ALL tactics** — a post-runup tightening universe (loose runup
   + liquidity), tuned ONCE, feeding flags + anticipation + others. NOT per-tactic universes.
   "We want a good universe for all tactics." (Folds in #15 + reconciles the flag universe.)
2. **Undercut is OK for BOTH** — the flag detector's "INVALIDATE on undercut" is wrong for flags too,
   not just anticipation. An undercut (U&R) is a valid shape for both. → fix in `flag_detector`
   (detection-criterion change → CHANGE_PROCESS + sign-off).
3. **The difference = ENTRY TIMING on the same coiled candidate — THREE modes** (operator added U&R):
   - **Anticipate** — enter BEFORE the move, in the tightness. Stop = tight-range low. (anticipation entry)
   - **Confirm / flag** — WAIT for the confirmed breakout (base_high + vol). Stop = base/breakout low. (#94)
   - **U&R (undercut & rally)** — undercut the low → RECLAIM it. Stop = the undercut/washout low (TIGHTEST,
     biggest cushion — the U&R paradox). Mechanic EXISTS: `anticipation.detect_gdl_reclaim` (a gap-up
     undercut & reclaim state machine also existed as `fishhook_detector`, retired 2026-07-21). REUSE the
     surviving implementation — but on the shared post-runup TIGHT universe (higher conviction), not a
     broad gap-up/low-R harvester universe.
⇒ Build = ONE shared universe → ONE coil detection (undercut allowed) → THREE entry modes. All three
mechanics existed (anticipation / flag-break / fishhook-reclaim) — the unification was pointing them
at the shared coiled universe. Formalize as an ADR (reshapes flags + anticipation). RESOLVED 2026-07-21:
fishhook-the-broad-harvester did NOT get folded into U&R — operator retired it outright (discretionary
delayed-EP re-entry doesn't belong in the automated core); #297/#314 track a possible future non-fishhook
delayed-EP approach.

### LAYERING — anticipation (a TACTIC) ≠ Stocks in Play (operator 2026-06-16, recurring correction)
**Anticipation is ONE tactic** (runup → tight spot → entry); it produces a ranked candidate feed.
**Stocks in Play is the CONSOLIDATED list across ALL tactics** — anticipation + MAGNA53 EP + 9M-derived
+ flag + … merged (ADR-0004 `mi_stocks_in_play`). The anticipation shortlist is ONE INPUT that feeds
SiP, not SiP itself. Do not call a single tactic's output "Stocks in Play." (I've conflated these
multiple times — stop.)

### VERIFICATION RESULTS — 6 known-good names, as-of 2026-06-15 (read-only probe, 6/16)
Validation set: COO/HYLN/ALHC/APPS/NTAP (Pradeep 6/15) + MNTS. Measured, no thresholds applied.
- **+15% in ≤10d leg: holds 6/6** (COO 15% exactly · NTAP 52 · ALHC 55 · APPS 130 · HYLN 159 · MNTS 265).
  The sourced universe gate WORKS.
- **Universe sources (as-of-6/15, date-filtered — not "ever"):** flag_candidates has all 6 but only as
  **WATCH (APPS/HYLN/MNTS/NTAP) / unqualified (COO/ALHC)** — its TIGHTENING/COILED classification fired
  for NONE. 9M alerts = **2/6** (APPS 6/9, MNTS 6/11). EP alerts = **0/6** in window. multiple-9M cohort
  = **0/6**. ⇒ **9M/multiple-9M are TOO SPARSE to be the universe** (refuted). The flag WATCH list is the
  closest existing post-runup radar (all 6), but its tightening gate MISSES genuinely-tight names.
- **Tightness must be VOLATILITY-RELATIVE (stock character), not absolute:** COO/ALHC/NTAP tight by
  RMV+range (rmv5 0-19, range 2-4%). HYLN/MNTS are "tight" only RELATIVE to their own 159%/265% legs
  (range 12%/28% absolute). Absolute range fails; the ≤0.4% close-streak is far too strict (all 0-1);
  RMV closer but imperfect (HYLN rmv5=37, MNTS=33). ⇒ confirms COMBINE + normalize to the stock's own
  ATR/character ([[user_pivot_generalization]]). The ATR-normalized fresh_tightening primitive is the
  right shape.
- **Catalyst:** EP data covers the EP-subset only (APPS/NTAP/MNTS) — one input, not universal.
- **DIRECTION the data supports:** anticipation = the post-runup WATCH universe (flag radar; NOT 9M) →
  rank by OUR volatility-relative tightness (RMV + ATR-relative range; recalibrate the close-streak) +
  catalyst → top-N. Verify next; nothing gated yet.

### Design inputs to VERIFY — NOT facts (operator 2026-06-16)
The operator's framing: these connect anticipation to what we already have, but they are **ideas to
verify against data, not criteria to hardcode** (the whole phantom-criterion lesson). Reuse + measure:
- **Catalyst** can share from our **EP/MAGNA53 detector** as a possible input (reuse its catalyst data).
- **Tightness** can include **RMV** — and **compare or COMBINE** it with the tight-close series / range
  (don't pick one blindly; measure which separates the real picks).
- **Universe** can include **9M / multiple-9M cohort** (sugar-baby list) as the initial list to monitor,
  or to AUGMENT the +15%/≤10d leg universe.
VERIFY each against the known-good set (Pradeep 6/15: COO/HYLN/ALHC/APPS/NTAP + MNTS) before any gate:
does 9M/multi-9M capture them? does +15%/≤10d? do RMV/tight-close agree on which are "tight"? do they
have EP catalyst? Report what the data says; gate only on what holds. No invented thresholds.

### Build implications (FLAGGED — detection changes need sign-off + CHANGE_PROCESS, not auto-applied)
- **Thrust gate too narrow:** +40% one-day gap vs Pradeep's "first leg +15% in ≤10 days." Broadening
  the WATCHED universe to the 15%/10d leg is the biggest delta (and is essentially task #15's loose
  universe). Evidence + sign-off gated.
- **tight_close_streak** (shipped 6/16) = his "series of tight days." ✓ on the right track.
- **Catalyst-conditional exit leash** = CONFIRMED real; revisit the W3 exit work + reopen the leash
  test once #210/#211 source catalysts properly (the SSoT already filed this; now it has the source).
- **Catalyst-quality bar** (2× 39%+ sales growth + 39%+ projected) = a concrete materiality input for
  #189 / the rubric.

## RMV developer's settings (RMVP - Relative Measured Volatility Pivots) - shared by operator 2026-06-30

Reference for our own RMV indicator (#54 / reference_rmv_tightness_metric memory - our RMV = `flag_detector._compute_rmv`, rmv_5d/15d). The developer's TradingView suite (prefix "DV"): "DV - Relative Measured Volatility (RMV)" (the 0-100 oscillator, reading **57.64** on CRWD = mid-range, not extreme-tight) + "DV - Relative Measured Volatility Pivots (RMVP)" (the pivots overlay) + "DV - Base Pivots" + "DV - Key Moving Averages".

**RMVP settings (VERBATIM from the screenshot):**
- Max Pivots: **2**
- Breakout Threshold: **ADR**
- Merge Within %: **0.3**
- Breakout %: **2**
- ADR Lookback: **20**
- ADR Multiplier: **1.5**
- Style: Line Color blue - Line Width 3 - Line Style Solid

**Key takeaway for building our RMV:** the developer's logic is **ADR-based** (Average Daily Range over a 20-day lookback x a 1.5 multiplier as the volatility/breakout yardstick; pivots merge within 0.3%, breakout at 2%, max 2 pivots). At #54 eval: compare our rmv_5d/15d COMPUTATION BASIS against this ADR(20)x1.5 approach - if ours diverges, this is the canonical reference to reconcile against (established-setup -> use the primary definition, per feedback_established_setup_use_primary_definition). Chart context: CRWD daily, RMV 57.64, "$785.66 - 20 days - 21%" pivot annotation, Avg $ Vol 2.53B.

**Image saved:** `docs/methodology/rmv_developer_settings_2026-06-30.jpg` (the original screenshot - the RMVP settings panel + the CRWD chart context, preserved in-repo since the operator's Screenshots folder is transient).

---

## 2026-08-11 — SE as a DELAYED-EP candidate: the operator's own read, verbatim

Captured live during the session, minutes after SE was skipped at the open
(`setup:gap_below_floor: rt 9.2% < 10% floor`; it reclaimed to +10.5% by 09:35).

> "regardless, SE is one i'm looking for a possible delayed EP, it gapped through while above
> all Moving averages, with a decent looking base, looks may be moving to a stage 2 uptrend
> after bottoming and basing for a while; also, retail group is strong where this belongs"

**Why this is worth preserving rather than leaving in chat:** #562 asks *what IS our
delayed-entry trigger today* — and the honest answer is that our machine trigger fires roughly
once per hundred watched names. This is the HUMAN version of that trigger, stated on a live
name, by the person whose judgement the machine is meant to approximate. It is the closest
thing we have to a labelled positive example.

**The four conditions he named, decomposed — each is separately checkable, and NONE of them is
in the current TRIGGERED logic:**

1. **Gapped through while above ALL moving averages.** Not "gapped" alone — the gap happened
   from a position of existing strength, not off a bottom. We store `sma_10/20/40/50` in
   `mi_stock_scores`; whether price sat above all of them at the gap is computable today.
2. **A decent-looking base.** The prior consolidation. This is the closest to something we
   already measure (`rmv_5d`/`rmv_15d`, the consolidation-family tightness work) — but "decent
   looking" is a shape judgement we have never pinned to a number.
3. **Possibly moving to a Stage 2 uptrend after bottoming and basing for a while.** Stage
   analysis — a REGIME statement about the name, not about the day. We have no stage
   classifier. This is the biggest gap of the four.
4. **The GROUP is strong, and this name belongs to it.** Theme/group strength as a
   precondition for the individual entry — the north star chain
   (`theme-north-star-early-rs-before-mainstream`) pointed at a single trade.

⚠ **CONDITION 4 FAILED ON OUR SIDE, MEASURED THE SAME MINUTE: `SE` is in NO live theme at all**
(zero `mi_themes` rows in the last 10 days contain it). He can see the retail group is strong
and that SE belongs to it; the system cannot. This is the same shape as the 2026-08-07 software
cohort (#471) — the strength is real, the membership is missing — and it is a live worked
example for **#563** (are we under-using EP gaps to find themes early).

⚠ **SETUP vs FAMILY discipline (CLAUDE.md):** "delayed EP" as described here is NOT yet a setup.
It has no stated buy point and no stated stop. Conditions 1-4 describe a CONTEXT that would make
a name eligible; the entry and the stop still have to be named before anything is tradeable.
That naming is exactly what **#562** owes.

▶ Feeds: **#562** (delayed-entry trigger — use this as the worked positive example),
**#563** (theme coverage of EP gap names), **#559** (the gap-floor block that kept us out of SE
in the first place).

▶ **2026-08-15 — SPECIFIED:** the four conditions are now the delayed-entry family's eligibility
gate E1–E4 (each encoded, Stage-2 build spec included), and the same-day re-look is setup **DE-1**
— `docs/roadmap/ep_profitability_program.md` §4a.

---

## 2026-08-12 — "What is a REAL EP" — the operator reframes the ranking question

Said at the start of the day the ranking readout was due, and it **supersedes the framing of that
work**. Verbatim:

> "On the EP ranking, what i believe now and want to iterate on is that it's not so much just
> ranking itself, but more what is a real EP. I believe we're too lose right now, just any
> sufficient gap up is a EP which makes us overtrade, gaps are the signal that EP might be there,
> but we need to do more to filter for real EPs, that's where the rest of our criteria comes in.
> I also think we haven't fully implemented the spirit of 'neglected stock gapping through key
> levels' that quallamaggie looks at, some of the trades we make it just gaps into congestion,
> resistance areas and had no strength to break through it, this is where chart structure is
> important."

**Analysis, the three claims separated, the 08-11 evidence, and how this reframes #533: merged into
`docs/roadmap/ep_profitability_program.md` §2 (Selection/Ranking) and the GOAL section — not
duplicated here. That doc is the single place this question's current answer lives.**

---

## 2026-08-12 (later) — operator pushes back on the structure null, and he is right

I reported "structure does not separate" off 244 settled alerts. His response, verbatim:

> "i don't neccessary agree here. First, our sample size is small, and EPs are rare, so I don't
> claim that structure will reveal itself in a few trades. Also, chart structure is part science
> part art, how you determine if it's gapping up above certain levels depends on what the chart
> looks like, sometimes you go further back because we see multiple tests of certain levels that
> failed previously, sometimes you don't need to if you don't see such test; sometimes you want it
> to gap up above key moving averages, sometimes not because it's too far away and not realistic,
> etc. etc. We can't make conclusions other than the fact that structure does matter for EPs. The
> better way to see this is probably to have a few winners to compare it with. THe whole premise
> here is to be more selective. And this is only one criteria, my whole point is that we need to
> leverage all factors, some we may not know about now, to help us filter down the universe to
> what we think are potential real EPs, and even then the win rate make by only 20% or so. What my
> fear is that our winrate is 10% of lower now because we are not selective enough. Then there's
> also alternate delay entries."

**Analysis (what I got wrong, his contextual definition of structure, the design correction, his
win-rate numbers): merged into `docs/roadmap/ep_profitability_program.md` §2 (Selection/Ranking)
and the GOAL section — not duplicated here.**

---

## 2026-08-12 — NBIS: the clearest structure example yet, AND a grading complaint

Operator, live, verbatim:

> "quick note on today's EP, i see NBIS is moderate due to marginal revenue beat on expectation,
> but it was >400% reveune growth. Also, it's a good stock to review what i see in structure, it
> gapped up through the 50d which is a resistance, pulled back and held up in the early morning,
> also it gapped up through previous highs which as been a resistant in the past few rallies
> around $227 price point, now it's trending up through the day (so far). If it were to gap up but
> drop and held below those points or even gap and not breach those points, it would have been a
> poor structure."

### (1) THE GRADING COMPLAINT — beat-vs-expectation is not growth

NBIS graded **moderate**, reasoned as a *marginal revenue beat on expectation* — while revenue grew
**>400% year over year**. The rubric is scoring the SURPRISE (actual vs analyst estimate) and is
blind to the MAGNITUDE of the underlying growth. Those are different facts and a 400% grower that
merely meets a high bar is not the same event as a flat company beating by a cent.

⚠ Unverified against the rubric code as of writing — **check what NBIS actually scored on and
which component drove "moderate" before concluding the rubric is at fault**; the grade may have
come from elsewhere. Feeds the SELECTION surface of The Real EP Plan.

### (2) THE STRUCTURE EXAMPLE — and it is the first one that is FALSIFIABLE

This is the most operationalisable statement of "gapping through key levels" he has given, because
he stated the NEGATIVE case as well as the positive:

**GOOD (what NBIS did):**
1. Gapped **through the 50-day**, which was acting as resistance.
2. **Pulled back and HELD** in the early morning — it did not fall back through.
3. Gapped **through prior highs around $227**, a level that had rejected price on the past few
   rallies.
4. Trending up through the day.

**POOR (his stated counter-case — this is what makes it measurable):**
- gapped up, then **dropped and held BELOW** those levels; or
- gapped and **never breached** them at all.

### Why this is better than the proxy I tested and failed with

My 08-12 readout tested "close above all three SMAs" as a stand-in for structure and got a null.
This is a different and better question in three ways:
- **It is about a LEVEL THAT PREVIOUSLY REJECTED PRICE**, not about a moving average per se. The
  50-day counts here *because* it was resistance; the $227 high counts because it had failed
  "the past few rallies". A generic above-the-SMA test cannot see that.
- **It has an INTRADAY HOLD TEST.** Clearing a level at the open and holding it after a pullback
  is a different event from gapping over it and fading. We have minute bars; this is measurable.
- **It has an explicit failure mode**, so it can be scored on both sides rather than only counting
  the wins.

▶ This is the candidate feature the structure work should test next — NOT "above all three SMAs".
Three checks: was there a level that had previously rejected price; did the gap CLEAR it; did price
HOLD above it after the first pullback.

▶ **2026-08-15 — ENCODED:** the three checks + the congestion metric are specified in
`docs/roadmap/ep_profitability_program.md` §2 (THE NBIS ENCODING); this section's positive and
failure labels are its validation fixtures, and the grading complaint above is scoring proposal
S-4 there.

⚠ Standing rule applies: NBIS is ONE name and illustrates the definition; it does not establish
that the feature works. That needs the distribution, with N and distinct sessions.

---

📚 **Consolidated into the structure SSoT: `docs/methodology/structure_model.md`** — read that
first; the sections below are the dated verbatim captures it draws on.

## 2026-08-16 — WHY THE TAIL, AND THE RS TRAJECTORY SHAPE (his reading of the tail result)

On being shown that RS improvement predicts the TAIL (+50%/+100% excursion) while leaving the
median flat:

> "this makes sense to me, the tail is where i'd expect neglect to form and the middle has already
> risen at some point and for whatever reason didn't continue to the top (yet). One more nuance to
> consider, i'd expect RS to drop then stabilize and stay at certain level before the rise, or maybe
> this is moot because the tail can't go lower?"

### Claim 1 — WHY low RS is the fertile ground, and the middle is not

**The bottom is where NEGLECT forms. The middle is the STALLED cohort** — names that already rose
at some point and, for whatever reason, did not continue. That is a mechanism, not a correlation,
and it explains the result rather than merely restating it: a mid-RS name has already spent part of
its move, so there is less left; a bottom-RS name has spent nothing.

▶ It also explains why RS LEVEL failed as a grade input while RS IMPROVEMENT worked in the tail —
his two labelled good EPs, PLTR (rank 2230/2415) and EROC (2373/2415), both sat in the bottom
decile.

### Claim 2 — the TRAJECTORY SHAPE: drop → stabilise → hold → rise

He expects a **three-phase** signature, not a two-point slope: RS falls, then **stabilises and sits
at a level for a while**, and only then rises. That is the base-building shape stated in RS terms,
and it is richer than the `rs_1m − rs_6m` sign we tested (a 2-point difference cannot tell
*still-falling* from *flat*).

📌 **PLTR's own trace fits it** — rank 2225 → 2129 → 2195 → 2121 → 2230 across the week into the
gap: FLAT, not still-falling. (`plan §2026-08-15 RS IMPROVEMENT` section.)

### Claim 2b — the SECOND DERIVATIVE, his own cleaner encoding of claim 2

> "or another way to think about it is the 2nd derivative, RS deceleration/acceleration down or up,
> I'd expect deceleration associated with neglect and acceleration associated with attention in
> either direction"

**The three-phase shape IS a curvature statement**, and this says it in one number instead of a
hand-drawn classification. It also carries a semantic mapping we did not have before:

- **DECELERATION ↔ NEGLECT** — the selling is exhausting; nobody is trading it any more.
- **ACCELERATION ↔ ATTENTION, in EITHER direction** — someone is acting on it, up or down.

**The two derivatives together give four regimes**, and his hypothesis names which one is the EP
precursor:

| 1st deriv | 2nd deriv | Regime | His reading |
|---|---|---|---|
| falling | accelerating down | still being actively sold | attention, negative |
| falling | **decelerating** | 🎯 **neglect settling in, sellers exhausting** | **the EP precursor** |
| rising | accelerating | attention, positive | likely his *"middle that already rose"* |
| rising | decelerating | fading | — |

⚠ **It does NOT dissolve his floor objection** (claim 3 below) — curvature compresses near the
bottom just as slope does, so the within-RS-band test governs this encoding too. And **duration in
the bottom decile stays the feature least affected by the floor.**

⚠ Three encodings of one idea — the `rs_1m − rs_6m` sign, slope+dispersion, and curvature — are
**related tests, not three independent findings.** The multiplicity accounting must treat them as
such, or the same effect gets counted three times.

### Claim 3 — his own methodological objection, and it is the right one to raise

> *"or maybe this is moot because the tail can't go lower?"*

**Partly, and it must be tested rather than assumed.** RS percentile is bounded at 0, so variance
compresses near the floor and "stabilisation" could be mechanically guaranteed for anything already
at rank ~2300 of 2415 — in which case the flat trace carries no information.

**But level is not the only observable, and two things stay measurable at the floor:**
- **DURATION** — a name that fell to the bottom decile last week is not the same as one that has sat
  there for three months. Time-in-the-bottom is the "basing" length in RS terms.
- **SHAPE** — still-falling vs flat is distinguishable even inside the bottom decile, via the slope
  over the prior 20/60 sessions and the dispersion of RS around its own recent level.

▶ **The test that settles the moot-ness question directly: condition on RS LEVEL.** Compare
trajectory shapes **within narrow RS bands**, so "cannot go lower" is held constant across the
comparison. If shape still separates the tail inside a band, it is not a floor artifact.

▶ Feeds: the RS-inflection candidate (plan §2026-08-16 tail re-read, fork S-3), and the "decent
looking base" condition from his SE list — this is the same idea measured in RS space rather than
price space.

---

## 2026-08-16 — THE SUPPLY-LADDER MODEL: why structure works, in his words

Said after seeing the encoder pass his eight labelled reads. This is the MECHANISM behind the
definition he gave on NBIS — capture it verbatim, because it changes what we should be measuring.

> "At the end of the day, structure shows historical prices, and congestion of prices is where
> potential supply is (in theory, that's where lots of buy/sell happened, and where ppl may be
> holding stock at that price and maybe will be willing to sell it there to breakeven or whatever
> reason), and each supply point / pivot it passes, the stock has chance to move to the next supply
> zone until it's all clear and where the stock has blue sky potential. Of course, there's lots of
> nuance, like how far back to look etc. and this is where concepts like basing, etc. comes in.
> Anyways, I believe price/chart structure is key ingredient to EP."

### What is NEW here, versus the definition we already encoded

The NBIS definition told us how to judge ONE level: did the gap clear it, did it hold. **This tells
us what the levels ARE and why passing them matters** — and it implies a different measurement:

1. **Congestion = potential supply, and the reason is holders.** Volume traded at a price means
   people own stock there; many will sell at breakeven. That is why a level rejects price, and it
   is a supply argument, not a chart-pattern argument.
2. 🔴 **It is a LADDER, not a single gate.** Each pivot cleared buys the stock a run **to the next
   supply zone**. So the quantity that predicts how far a move can go is **how much supply remains
   overhead and how far away the next zone sits** — not a binary good/poor verdict.
3. **Blue sky is the limiting case** — the ladder is empty, nothing overhead, and the stock is
   free to run. Our encoder already has this as its own class (ETON 08-14).
4. **"How far back to look" is the acknowledged nuance** — and the encoder already answers it the
   way he does: each level reaches back exactly as far as its own failed tests, no fixed window.
5. **Basing belongs to this model** — a base IS a congestion zone the stock has already absorbed;
   it is why "a decent looking base" was one of his four SE conditions.

### 2026-08-16 (same session, his refinement) — COUNT the zones cleared; raw gap % has no reference

> "an added point, EPs that clear congestion zones the more it clears the stronger all else equal.
> If the gap up just meets the first congestion or fails even to go above it is iffy, the same
> concept of moving averages, it's just any proxy or gauge to see how strong the gap up is aside
> from raw % which has no reference. Gapping up above key levels, holding, even pulling back to not
> failing is sign of strength."

🔴 **This is the sharpest statement anyone has made about the gap problem.** A gap percentage is a
number with **no reference frame** — 20% means nothing on its own. *How much overhead structure the
gap consumed* is the gauge that does have one. It explains the plan's own contradiction directly:
BW gapped **34.9%** into the bottom of the RS field and died inside 60 seconds, while PLTR and EROC
both gapped ~**16%** and are his two labelled good EPs. Same signal, opposite meaning — because
percent was never the measurement.

Four things it specifies, each measurable:

1. **`zones_cleared` — a COUNT, and more is stronger** (all else equal). Not a binary cleared/not.
2. **The IFFY case, named by him:** the gap lands at, or fails to get above, the FIRST congestion.
   That is its own bucket, not a low value on a continuous scale.
3. **Moving averages are the same concept** — his words: "just another proxy or gauge". So an
   MAs-cleared count is a legitimate cheap parallel gauge, and we already store sma_10/20/40/50.
4. **HELD, not touched** — "gapping above key levels, holding, even pulling back to not failing is
   sign of strength." The strength measure is zones cleared AND still held after the first pullback.

▶ **The decisive test this sets up:** run `zones_cleared` head-to-head against RAW GAP % on the same
cohort, at comparable gap size. His hypothesis is that percent is close to noise and
structure-consumed carries the information. If that holds, it is the replacement for gap in the
selection surface — and gap's dominance of the grade (§the grade mechanism read) is not just
over-weighted but **measured in the wrong unit**.

### ▶ What it changes in the measurement — this is actionable, not philosophy

**We tested the wrong dependent variable.** The 08-15 sweep asked whether a GOOD/POOR verdict
predicts forward RETURN, and got a null on an all-losing cohort. His model says the structure
signal is about **how far a move can travel before it meets sellers** — so the right test is
**room-to-next-supply vs the SIZE of the excursion** (max favourable move), which is measurable
even in names that ended up losers.

That matters for the GOAL arithmetic directly: we need average winners above 4R, and "how much
clear air is above the entry" is a structural prior on how big a winner can get. It is the first
feature we have that speaks to the W term rather than to the p term.

▶ Feeds: the structure encoder (`_533_nbis_structure_encoder.py` already computes remaining
overhead — SE's January $129 shelf at 0.28 ADR, exactly where it stalled), plan §2 fork S-3, and
the winner reference set (§1b step 5).

---

## 2026-08-14 PRE-OPEN — a LABELLED PREDICTION on three live alerts (HTFL, ETON, VERA)

⚠ **Recorded BEFORE the open, before any outcome is known.** That is what makes it evidence rather
than hindsight — the plan's standing rule is that a case may illustrate, but a call stated in
advance and then scored is a genuine test of the structure thesis.

Operator, verbatim:

> "quick note on today's EPs so far, Apollo fired 3 HTFL, ETON, VERA, market's not opened yet so i
> don't know how they'll trade when open, however, just by quickly eyeballing the charts I see HTFL
> and ETON clearing above key levels, both are actually moving near or above ATH; while VERA looks
> rather poor, just chopping back above where it was a few days ago but still deep in it's
> downtrend. THings can change and turn out anyway, but my cursory look says VERA is the weakest
> one and one that I won't be trading if I decide."

### His call, decomposed

| Name | His read | The structural fact he used |
|---|---|---|
| **HTFL** | strong | clearing above key levels; near or above all-time high |
| **ETON** | strong | clearing above key levels; near or above all-time high |
| **VERA** | **weakest — would not trade** | chopping back above where it sat a few days ago, still deep in a downtrend |

### Why this matters to The Real EP Plan

- It is the **same structure criterion as NBIS** (2026-08-12): does the gap CLEAR a level that
  previously mattered, or does it land inside prior chop. Here he adds the **at/near all-time-high**
  case — the cleanest version of "nothing overhead", i.e. no supply to fight.
- **VERA is the negative case stated in advance**: price back above a few days' chop but still
  inside a downtrend = no level cleared, plenty overhead.
- ⚠ He hedged it himself — *"things can change and turn out anyway"* — and the standing rule says
  one session cannot conclude. **Three names is an illustration; the value is that the label was
  fixed before the outcome.**

### ▶ SCORE THIS — do not let it evaporate

Record what each of the three actually did (forward return / MFE / MAE at 1, 3, 5, 10 days from the
alert) and whether our system traded, skipped, or graded them differently from his read. **Add the
result to §0a of The Real EP Plan when it settles.** If his call separates and our score does not,
that is a direct measurement of the gap this whole plan exists to close.

---

## 2026-08-19 — MRNA: THE TEXTBOOK EP, transcribed from his two shared charts + two tweets

**Captured the same turn he shared them** — images do not survive compaction and the 620 chart was
lost exactly this way ([[capture-operator-shared-notes]]). Everything below is READ OFF THE CHARTS,
not inferred.

> *"$MRNA MEMORIZE these daily, weekly and 5 min charts FOR EPs. THIS IS PERFECT *SO FAR*..."*
> *"For anyone wondering, $MRNA is an absolutely perfect and textbook EP. To not be confused with a PEG"*

His own framing the same morning: *"MRNA is a textbook EP (i also see other traders mention it as such
today), the news is truly gamechanging, the move, etc. is textbook."*

### 🔑 THE STRUCTURAL POINT: three timeframes, and the base is MEASURED, not eyeballed

The author's instruction is to memorise **daily, weekly AND 5-minute** together. The bases are
annotated as **duration × depth** on both higher timeframes — this is exactly the tightness/structure
axis our encoder is supposed to capture, expressed as a pair of numbers:

| timeframe | annotated bases |
|---|---|
| **Daily** | **74 days · 27%** · **101 days · 34%** |
| **Weekly** | **17 weeks · 27%** · **23 weeks · 34%** · **26 weeks · 37%** |

Read: a long, SHALLOW consolidation. Roughly a quarter to a third of depth over 3–6 months. The
weekly and daily agree because they are the same base at two resolutions.

### THE GAP DAY, by the numbers (both charts)

| metric | value |
|---|---|
| open / high / low / close | 116.02–116.25 · 140.00–142.04 · 114.46 · 139.44–142.04 |
| change | **+79.08, +125.61%** (chart 2) · +76.48, +121.48% (chart 1, earlier snapshot) |
| volume | **41.4M vs 8.0M average — +5,595%**, RVOL **42.03×**, projected 226M |
| dollar volume | $6.6B day-1 · avg $V 1.137B |
| **ADR%** | **6.92%** (ATR% 6.36%) |
| **ATR multiple from MA** | **18.93 → 19.59** |
| **% gain from MA** | **120.60% → 124.53%** |
| Off 52-week high | **0.0% — it is AT its 52-week high** |
| U/D volume ratio | 2.03–2.1 (daily), 3.0 (weekly) |
| prior day close / high | PDC 62.97 · PDH 64.37 → the gap roughly DOUBLED the stock |

### 🔴 WHAT THIS SAYS ABOUT OUR OWN FILTERS — two direct collisions worth carrying

1. **EXTENSION: this name is ~19× ATR from its moving average and 124% above it, and he calls it
   PERFECT.** Our extension filter skips when the prior close sits ≥50% above the 5-day low
   (`ep_detector.MAX_EXTENSION_PCT`). MRNA passes only because the extension is created BY the gap —
   the *prior* close was consolidating. **The lesson is that post-gap extension is not a defect in an
   EP, it is the event.** Any extension rule must be measured on the PRE-gap state, never the gap day.
2. **THE BASE IS THE QUALIFIER, AND WE DO NOT MEASURE IT THIS WAY.** He is reading duration × depth
   (74d·27%, 26w·37%). Our structure work counts congestion zones cleared; his annotation is the
   containing base's *tightness over time*. **These are complementary, not the same number** — file
   against #569 (the structure-encoder split).

### THE 5-MINUTE CHART — the intraday half, and it is the 620 shape

The 5-min panel shows the gap open, a brief first-bar range, then a **staircase riding a rising
short moving average** with the pullbacks holding it. That is the same intraday structure as the
620 chart he shared on 08-07 (5-min, 6/20 EMA + MACD) — the trigger we have costed but never tested
(#562, the 574-ticker-day minute pull). **CDO marked at 116.25** (the day's open) acts as the
reference line; price never revisits it.

### ⚠ THE DISTINCTION HE DREW AND I CANNOT RESOLVE FROM THE IMAGES

*"To not be confused with a **PEG**."* He is separating EP from something abbreviated PEG. Our SSoT
does not define PEG anywhere. **ASK HIM** — this is a definitional line (SETUP vs FAMILY discipline,
CLAUDE.md) and guessing at it is exactly what that rule forbids. Recorded as an open question, not
answered.

### WHAT WE DID ON THE DAY
Scored **115.2 HIGH**, entered 09:31:09 at 120.75, banked the +2R partial the same day (+$17.71),
3 shares held at breakeven. MRVL scored 69.1 the same morning, was also entered, and stopped for
−0.87R — with the book at 5/5, **the ranking decided the outcome.** Full record: `ep_profitability_program.md` §0a.

### 2026-08-19 (same day, his answers to the two questions above)

**1. PEG = POWER EARNINGS GAP — and it is a DIFFERENT, WEAKER thing than an EP.**

> *"PEG is power earnings gap, a gap up after earnings. EPs are more powerful and rare."*

So the trader's *"not to be confused with a PEG"* is a **quality distinction, not a pedantic one**:
a gap after earnings is the common case; an EP is the rare, more powerful case. **The separator is
the CATALYST, not the gap** — an earnings beat is scheduled and expected-in-kind; an EP's catalyst is
something the market had no way to price.
▶ **This is the same axis as the expectedness work (#568)**: `expct_scheduled` marks 2.02/10-Q/10-K
as SCHEDULED, and a PEG is precisely a scheduled-catalyst gap. **The axis we shipped 08-18 is
therefore measuring the EP-vs-PEG line directly** — unscheduled reached ≥8×ADR 11.6% vs 3.8%.
⚠ Do NOT restate this as "EPs exclude earnings gaps" — he did not say that. He said EPs are more
powerful and rarer. Earnings can presumably still produce one; it is the bar that differs.

**2. THE BIG BASE IS A PROXY FOR NEGLECT — that is the mechanism, and I had it wrong.**

> *"i feel the point here is that there's a large base, so stock had time to build price structure
> and have a base to launch from if it so do so. Also, with a large base there's indication of
> neglect (at least there's no major movements up or down) so the news moving it significantly is
> truly unexpected and/or gamechanging."*

I transcribed the base as **tightness** (duration × depth). **He is making a different and better
point, and it has two halves:**

- **(a) A LAUNCHING PLATFORM.** Time spent basing = price structure built = something to launch
  FROM. Mechanical, and it is what the supply-ladder model already describes.
- **(b) 🔑 NEGLECT — and this is the half that matters.** A long base with **no major move in EITHER
  direction** is evidence nobody was paying attention. **So when news moves it hard, the size of the
  reaction proves the news was genuinely unexpected.** The base does not predict the move; it
  CERTIFIES the surprise.

**Why (b) reframes the whole selection surface:** it links three separate findings into one
mechanism we can state plainly.
- The expectedness axis (#568) tries to read surprise from the CATALYST's own text/form.
- **The base reads the SAME surprise from the PRICE — independently, and without needing to parse
  any news.** A neglected stock that suddenly moves 19×ATR is, by construction, reacting to
  something unpriced.
- His 08-16 RS-trajectory comment — *"the tail is where i'd expect neglect to form"* — is this same
  idea one level up, and the weekend read that winners were *quieter and less extended* is its
  measurable shadow.

▶ **WHAT TO MEASURE, and it is not what I first wrote:** not just duration × depth, but
**duration × QUIETNESS** — how long, and how little the stock moved in EITHER direction, before the
event. Absence of large up moves matters as much as absence of large down moves. **A tight base and
a neglected base are not the same object**, and the neglect reading is the one that carries a causal
story about why the reaction was large.
⚠ Still one case. MRNA is a reference example, not evidence — the test is whether a
duration×quietness term separates winners on the corpus.

---

## 2026-09-03 — HOOD: the catalyst we recorded was the smaller half of the story (operator-shared)

**Why this is here:** he shared an end-of-day summary from someone he follows on Twitter, and his
own read of what actually drove the move. Transcribed the same turn — chat compacts and shared text
is lost otherwise. Filed against **#210 (an accurate read of the news)**.

**His read, in his words:** *"today's EP HOOD we traded, the catalyst was analyst upgrades based on
prediction markets & robinhood chain, i believe the news on robinhood chain is the bigger driver.
Though we traded and marked it as high, and we did catch the chain news, but much of the key details
are missing so perhaps there's a potential gap on news sources, especially from social media, which
is hard to source."*

**What we got right:** we traded it, graded it HIGH, and we DID catch the Robinhood Chain news.
**What we missed: the substance underneath it** — and his hypothesis is that the chain story, not
the analyst upgrade, was the real driver. The upgrade is the *reportable* half; the chain data is
the half that explains the size of the move.

**The shared summary, verbatim** (Twitter, end-of-day stock recap account he follows):

> Robinhood $HOOD had its best day in over a year, rising 15% after a Morgan Stanley upgrade and
> renewed attention around Robinhood Chain. Part of the move may have come after Ansem, one of
> crypto's most influential voices, posted his Robinhood thesis to 1.3M followers, highlighting the
> company's growing onchain opportunity. Since launching July 1, Robinhood Chain has generated
> $34.6B in cumulative DEX volume, 576M transactions, and 12.3M addresses, with daily DEX volume
> recently hitting a record $1.5B and users paying $3.75M in fees on September 1. More than 190
> tokenized stocks are now live, producing over $3B in cumulative DEX volume, while RWA daily volume
> reached a record $390M, including $217M from memecoin/tokenized-stock pairs. Robinhood's onchain
> ecosystem has also grown to more than $750M in TVL while generating billions in perpetual-futures
> volume. The market appears to be waking up to the idea that Robinhood Chain may not be fully
> priced in, with the potential to become a new 9-figure revenue stream — and possibly much larger
> if growth continues.

### What this case is evidence FOR

1. **A named individual's post can be the proximate trigger.** The summary attributes part of the
   move to one crypto figure posting a thesis to 1.3M followers. **No source we currently read would
   ever surface that** — not SEC filings, not Benzinga wires, not the web synthesis. This is the
   gap he is pointing at, and it is a real one.
2. **The wire caught the LABEL, not the SUBSTANCE.** "Morgan Stanley upgrade" is what a wire
   reports. Every number above — cumulative volume, transaction count, addresses, fee revenue, TVL,
   the tokenized-stock count — is the actual argument, and none of it is in an upgrade headline.
   A catalyst read that stops at the label cannot tell a 15% day from a 2% one.
3. **It is a REVENUE-STAGE story told in operating metrics.** *"a new 9-figure revenue stream"* is
   exactly the shape the rubric's revenue axes want, but it arrives as onchain metrics, not as a
   guidance number — so nothing in the current stack can score it.

### The honest counter-position, to be argued rather than assumed

Social media as a catalyst source is **hard to source and easy to be fooled by** — that is his own
phrasing and it is the crux. Influencer posts are unattributed, unversioned, deletable, and
trivially gamed; a system that reads them can be fed. Any build here has to answer **how we know a
post moved a stock rather than followed it**, and the HOOD case cannot answer that on its own: the
Morgan Stanley upgrade is a confound, and the summary itself only says the move *"may have come
after"* the post.

⚠ **One case. HOOD is a reference example, not evidence** — same standing as MRNA above. The test is
whether a social-source leg separates winners across the corpus, not whether it explains this day.

---

## 2026-09-05 — WHAT FUNDAMENTALS ACTUALLY MEASURE, and the non-earnings EP problem

Said after a day of rubric analysis that found the catalyst rubric passes real EPs but cannot
separate them from lookalikes with identical fundamentals. **Two rulings, both durable, both
governing every future review of the catalyst rubric.** Verbatim:

> "I'm mostly aligned that fundamentals are not enough, b in theory is the gap between the
> fundamentals vs the expectation, which is partly expressed in the gap on day one, future price
> rise is the continued closing vs expectation.
>
> bfly is a concern, earnings EP is just one type, we can't penalize non earnings EP with this.
> Mrna is a middle case where there is earnings but the real driver is the vaccine news that day."

### 1. The model: the edge is SURPRISE, not absolute quality

**Fundamentals are only meaningful relative to what was already expected.** The tradeable quantity
is the *gap between fundamentals and expectation*, and:

- **Day one's gap size is a partial expression of that gap** — the market's first repricing of it.
- **Continued price rise is that gap continuing to close**, as expectation catches up to reality.

**This explains the 2026-09-05 null directly, and it is why it is a model rather than a hypothesis.**
We measured absolute revenue growth against forward returns and found nothing usable: 93% growth
(PLTR) worked, 50%+ growth as a band was the *worst* performer (32% still up), and the best band on
median (10-15%) had the fewest big winners. **Under this model that is the expected result** — 93%
growth that was *anticipated* is already in the price, and 12% growth that *nobody expected* re-rates
the stock. An absolute-magnitude axis cannot tell those apart, so it measures the wrong thing.

⚠ **The rubric's axes are all ABSOLUTE-magnitude** (revenue YoY, EPS trajectory, margin trajectory,
milestone) **except axis 4, beat-vs-consensus, which is the only true surprise measure in it.** That
is a testable consequence of his model and it is the shape of the next real question here.

### 2. Earnings is ONE type of EP. Non-earnings EPs must not be penalised for it.

**BFLY 2026-06-18 is the standing counterexample** and he has now called it a concern twice (the
first was the 2026-06-19 HARD label, `operator_labelled_eps.md`). It was downgraded
`strong` → `routine` on `news_corpus_sparse_no_q_rev` — the safety-net gate — because a *partnership*
catalyst has no quarterly revenue line. **We penalised it for missing data it could never have had.**
The same gate stands in front of every FDA decision, M&A event and partnership.

**MRNA is the middle case, and he named it as such:** there WERE earnings, but the real driver was
the vaccine news that day. **So "did this name report earnings" is not even a clean partition** — a
name can have earnings present and irrelevant. Any fix that just branches on "is this an earnings
catalyst" will mis-handle MRNA.

**Consequence for the rubric: the earnings axes may only judge a name whose MOVE is driven by
earnings, and absence of earnings data must never itself be evidence of a weak catalyst.** What
replaces it for a non-earnings EP is an open design question — not a threshold change.

🛑 THE LINE: the safety-net gate and the axis set are DETECTION CRITERIA. These rulings define the
intent; any implementation still needs CHANGE_PROCESS + backtest + his sign-off.

---

## 2026-09-06 — EIGHT CHART RULINGS, verbatim (review sample #1, #594)

I surfaced ten (ticker, date) pairs where our score and the outcome disagreed. He ruled on eight.
**Captured the same turn he wrote them** — [[capture-operator-shared-notes]]. Verbatim:

> 1. nvtx - chart is ok but there's a double top from Oct 2025 that it didn't clear, in fact, that
>    probably played out as resistance and it failed
> 2. nvts - looked good for one day but it failed to make new highs and quickly dropped lower,
>    closed on bottom of range on EP day. It was still ok until 3rd day it opened and dropped all
>    day to close at lows.
> 3. mrln - garbage chart, in downtrend, gapped didn't clear anothing, clear resistance and chop in
>    the area, poor chart
> 4. omer - ok'ish, didn't clear level and still in base but did clear all key moving averages
>    10/20/50 and 200 day. Another good gap up on 8/13 which held
> 5. abvx - absolute garbage
> 6. cgem on 6/8 is garbage, possible EP day is 6/22
> 7. RNG - looks good, stock been in a long base since 2022 and this gap cleared most of it into
>    top of previous range highs over multiple years, closed near high of day and just kept going,
>    moved above all moving averages on gap day, looks great
> 8. Avah - 6/2 day looks like garbage, gap on 8/13 looks excellent, cleared everything and into
>    new highs, sitll holding up

### The criteria he actually applied — read off the eight, not invented

**1. DID THE GAP CLEAR OVERHEAD SUPPLY? This is the first question in six of the eight.**
- NVTX: *"a double top from Oct 2025 that it didn't clear… that probably played out as resistance"*
  — **an eight-month-old level was the binding one.** Our lookback is nowhere near that.
- MRLN: *"gapped didn't clear anothing, clear resistance and chop in the area"*
- RNG: *"cleared most of it into top of previous range highs over multiple years"* → his best chart.
- AVAH 08-13: *"cleared everything and into new highs"* → *"excellent"*.
- OMER: *"didn't clear level and still in base"* — but survives to "ok'ish" on the MA criterion below.
⚠ **"Cleared" is measured against MULTI-YEAR structure — a 2022 base for RNG, an Oct-2025 double
top for NVTX. [[structure-is-a-supply-ladder]]: count the congestion zones a gap CLEARS.**

**2. WHERE DID IT CLOSE ON THE DAY?**
- NVTS: *"closed on bottom of range on EP day"* → the tell, on a day that "looked good".
- RNG: *"closed near high of day and just kept going"*.
**Close-within-day-range is a same-day, computable fact we do not currently score.**

**3. POSITION VS THE MOVING AVERAGES (10/20/50/200).**
- OMER: *"did clear all key moving averages 10/20/50 and 200 day"* — this alone lifts a chart that
  failed criterion 1 from garbage to "ok'ish".
- RNG: *"moved above all moving averages on gap day"*.

**4. THE PRIOR TREND.** MRLN: *"in downtrend"* → garbage before anything else is considered.

**5. WHAT HAPPENED AFTER, as part of the verdict.** NVTS: *"still ok until 3rd day it opened and
dropped all day to close at lows"* — he dates the failure precisely rather than condemning the setup.

### ⚠ TWO DATE CORRECTIONS — the "he judges the DAY" rule, again

- **CGEM: 06-08 is garbage; *"possible EP day is 6/22"*.**
- **AVAH: 06-02 is garbage; *"gap on 8/13 looks excellent"*.**
- **OMER: a second gap on **08-13** which HELD** — the same date as AVAH's good one.
Our system scanned the bad dates in both cases. **Two of eight rulings say we looked on the wrong
day** — the single most repeated finding in this whole programme.

### 2026-09-06 (same session) — "switch to higher time frame for longer term bases"

> "for longer term bases, perhaps switch to higher time frame to see the larger pattern, ie weekly
> or even monthly charts"

**He is right, and it is currently IMPOSSIBLE for a reason that is not the timeframe.**

**`mi_daily_closes` begins 2025-08-04 — THIRTEEN MONTHS of history, 14,721 tickers.** Aggregating
those dailies into weekly or monthly candles yields ~57 weekly or ~13 monthly bars. That is not a
higher timeframe in any useful sense; it is the same 13 months drawn coarser, and it cannot reveal
a pattern that predates the window.

Measured against his own two rulings from the same session:

| his reasoning | earliest bar we hold | can we see it? |
|---|---|---|
| **RNG** — *"a long base since 2022… cleared most of it into top of previous range highs over multiple years"* | 2025-08-04 (275 bars) | ❌ **NO. The entire basis of the only chart he has ever called outright good is outside our data.** |
| **NVTX** — *"a double top from Oct 2025 that it didn't clear"* | 2025-09-09 (250 bars) | ⚠️ barely — Oct-2025 sits ~1 month inside the window, with no prior context to judge it against |

**So the blocker is DATA DEPTH, not chart interval.** Switching to weekly candles over the same 13
months gains nothing; what is missing is years of bars. The fix is a **multi-year daily backfill**
for the names we evaluate (Polygon and Alpaca both serve years of daily history and we already pay
for both), after which weekly/monthly aggregation becomes a real option rather than a relabelling.

⚠ **And this reframes the 2026-08-25 structure-read null.** The supply read measured 0.496 — a coin
flip — against his labels. It was computed on ≤13 months of bars while he is judging multi-year
structure. **A null measured on a window that cannot contain the pattern is not evidence the
pattern is absent.** [[shadow-zero-effect-check-instrumentation]] · [[structure-is-a-supply-ladder]]

### 2026-09-06 (same session) — the idea the backfill unlocks: open-ended chart reading

> "with this data, i think we can expand the review and do more open ended chart vision reading,
> look at what bases look like, what break out looks like, what holds up and how it correlates
> with EPs we find, thats an potential idea"

**Flagged by him as a POTENTIAL idea, not a commitment — recorded as a direction.**

**What changes it from impossible to possible is the 5-year backfill** (approved and run the same
day). Everything below needs multi-year structure and none of it could be asked on 13 months.

**The shift it proposes is from JUDGING to CHARACTERISING.** Review sample #1 asked him a closed
question — is this date good or bad — on ten names we picked. He is describing the opposite: look
at the population and ask what the shapes actually ARE.

Four questions, in his words, and each is a different study:

1. **"what bases look like"** — a taxonomy of the accumulation structures that precede EPs. Length,
   depth, tightness, volume behaviour. Today we have no vocabulary for this beyond `extension_pct`.
2. **"what break out looks like"** — how a real break out of a base differs from a gap that stalls.
   His RNG ruling is the worked example: *"cleared most of it into top of previous range highs over
   multiple years, closed near high of day and just kept going."*
3. **"what holds up"** — the post-gap survival question. AVAH 08-13 *"still holding up"*; NVTS *"was
   still ok until 3rd day"*. **He dates the failure, which means holding-up is measurable per day
   rather than as one outcome.**
4. **"how it correlates with EPs we find"** — the join back to our own alert population. This is the
   one that makes it a system change rather than chart study: if a base shape predicts which of our
   EPs work, it becomes a selection input.

⚠ **THE TRAP THIS MUST AVOID, and it is the lesson of 2026-09-05: with ~30 labelled names and a
free hand over multi-year charts, a favourable pattern is trivially findable and worthless. Any
shape proposed from looking must be declared BEFORE it is measured, and measured on the TAIL, not
the median** (`analysis_standard.md` §THE STATISTIC). [[measure-the-tail-not-the-median]]

⚠ **And it must be checked against `must_not_miss_eps.py` before anything else** — the running list
of real EPs may never shrink. That guard already exists and stays in the loop.

## 2026-09-13 — reflexivity makes "was the theme the driver?" ambiguous for a LEADER

**His words, finishing the 44 themed labels:**

> *"one challenge I faced was that of reflexivity, some of these stocks drives the theme
> because they may be one of the leaders while the theme may drive the group, so it's a bit
> complicated, did what I can"*

**Why it matters: a `n` can mean two different things, and pooling them gives the wrong answer.**

| the `n` means | what it is | what to do about it |
|---|---|---|
| we credited a theme that was not the driver | a **false positive** — the theme axis over-credited | tighten the axis |
| this stock IS the leader; it drove the theme | **reflexivity** — the label is descriptively true, causally backwards | not a filter error; the arrow points the other way |

This is the same constraint already recorded for RS and EP (*a gap manufactures relative
strength*), arriving from the labelling side. **Never quote a themed precision number without
saying which of the two it is measuring.**

### ⚠ The obvious mechanical test FAILS — measured, not assumed

If a leader predated its theme, the theme could not have driven it. So: does the alert land
before the theme's birth? **Zero of 44.** Every alert came after its theme already existed —
median 22 days after. That operationalisation of his point rescues nothing.

The founder split is nearly as weak: tickers that were **founding members** of their theme label
`y` at **52%** (14/27); tickers that **joined later** at **41%** (7/17). An 11-point gap on tiny
n, both near a coin flip.

**So the concern is real but this is not its shape.** The sharper test his words actually imply:
on the alert date, did the theme's OTHER members move too? Group moves together → the theme is
driving. Only this name moves → the name is driving. That is a co-movement question, it is $0
from `mi_daily_closes`, and it is the one that should gate the theme-boost magnitude.

### The number his labels actually produced

**21 yes / 23 no on 44 alerts — 48% — under the CURRENT engine.**

⚠ **Do not pool this with the older 49y/9n (84%).** Those 59 rows are the pre-scrap cohort,
enrolled under an engine state we no longer run — the exact era error that has bitten this repo
before. The honest read of today's engine is 48%, not the 68% a pooled 70/103 would print.

[[check-the-rule-era-before-comparing-to-actual]] · [[themes-not-judged-on-returns-yet]]

## 2026-09-13 — HOOD: a stock can have several drivers and the engine names one

**His words, on why he labelled HOOD `n` despite 19 peers moving with it:**

> *"On Hood, the theme of wealth management is only partially correct, Hood also moves with crypto
> sometimes, and long with the market during high speculative times, so that's why I said no to
> that particular theme"*

**Checked on prod the same turn, and it holds mechanically:**

- **HOOD has only ever belonged to ONE theme** — *Wealth Management & Retail Brokerage Platforms*.
  Never a crypto grouping, never a speculative/high-beta one. The engine has one slot and HOOD
  needs three.
- **Across the whole board, only 37 of 679 tickers (5.4%) sit in more than one theme.** Nothing
  forbids multi-membership; it simply almost never happens. The engine is *de facto*
  one-theme-per-stock.

### This is a FOURTH thing an `n` can mean, and it is structural

| the `n` means | what it is |
|---|---|
| no theme drove it | false positive — tighten the axis |
| the stock drove the theme | reflexivity — the arrow points the other way |
| the theme is real but mis-named / wrong members | naming or membership |
| **the theme is ONE OF SEVERAL drivers and we can only name one** | **structural — the engine cannot express what he knows** |

**The question "was the theme the driver?" presumes a single driver.** For a multi-driver name it
is not answerable as posed, and his `n` is the most accurate answer available to him.

### ⚠ And it breaks the co-movement rule in a specific, fixable way

The co-movement test subtracts **SPY**. His phrase *"long with the market during high speculative
times"* names a factor SPY does not carry: risk appetite. If HOOD and 19 brokerage peers all rose
because speculation rose, the test reads "the group moved together" and credits the theme.

**SPY-adjustment is not enough for high-beta names.** The fix is the null control the theme
programme already specifies: does the theme's group move together **more than a matched set of
similar names that are not in the theme**? Without it, "the group moved" and "everything like this
moved" are indistinguishable — which is the same defect class as an alarm that cannot fail.

Related: the birth gate's own copy of `co_moving` is market-adjusted while the shared helper is
not — a filed doc-vs-code gap that now has a second reason to be closed.

[[his-theme-labels-are-supplementary]] · [[theme-north-star-early-rs-before-mainstream]]

## 2026-09-13 — coverage is NOT the goal; he stated the goal in two parts

> *"hold on, we don't have 100% coverage that is not the goal otherwise every gap will get
> boosted, our goal is to 1) boost the real EPs if there's a real theme attached and 2) the
> reflexive part, source new themes from the gap ups, this case may be an early mover in a theme
> bringing up the whole group for example. So low'ish coverage may not be a bad thing provided we
> catch the real EPs, the exact % i don't know"*

**This kills the framing I had been measuring against.** I reported "289 of 600 strong names have
no theme — 48%" as the problem. It is not a problem statement at all: **at 100% coverage every gap
gets boosted and the boost carries zero information.** Market-wide coverage is the wrong
denominator and a higher number is not automatically better.

### The two goals, and the measurement each one implies

| | goal | the right denominator |
|---|---|---|
| **1** | boost the **real EPs** when a **real theme** is attached | his own labelled real-EP list — did we have the theme on the day? |
| **2** | **source new themes from the gap-ups** — an early mover can be the start of a theme that later lifts the group | of gap-ups with no theme, how many later seeded a real one? |

He explicitly does not know the right coverage %, and it is **an output, not a target**.

### Measured against goal 1 the same turn — and it found something structural

Of his 7 labelled real EPs, **3 had a theme on the day**. But the sharper finding is in the other
column:

```
BFLY 06-18  theme: Physical AI & Robotics            (Fading)
PLTR 08-04  theme: U.S. Gov/Defense Spending Surge   (Nascent)   in_active_theme = FALSE
MRNA 08-19  theme: mRNA Vaccine & Therapeutics       (Nascent)   in_active_theme = FALSE
TEAM 08-07  no theme that day — themed LATER (Software Development & DevOps)
HTFL 08-14  no theme that day — themed LATER (AI-Driven Diagnostics & Imaging)
ABNB 08-07  never in any theme
CHPT 09-03  never in any theme
```

🔴 **`in_active_theme` counts ONLY Accelerating or Mainstream themes** (`ep_detector.py:1568`).
**PLTR and MRNA were both in NASCENT themes we had correctly found — and the boost did not fire.**
Those are two of his strongest labelled EPs (+15.5% and +84.3%).

**The boost excludes exactly the early stage his north star is about.** "Subtle RS → early theme →
buy before it is obvious" — and the bonus only switches on once a theme is already Accelerating or
Mainstream, i.e. once it is no longer early. The engine found the theme; the rubric ignored it.

⚠ The same docstring already records that the bonus is **decorative** at the current threshold: *"0
MODERATE-in-theme alerts would have crossed to HIGH"* over 60 days.

**TEAM and HTFL are goal 2's case:** both got their theme LATER. Their gap is precisely the
"early mover that brings up the group" he described, and nothing routes a gap into theme creation.

[[his-theme-labels-are-supplementary]] · [[theme-north-star-early-rs-before-mainstream]] ·
[[operator-labelled-ep-list]]

---

## 2026-09-17 — HTF labelled example: $MRNA, shared by the operator

**Source:** Leif Soreide (@LeifSoreide) on X, 17 Sep 2026 07:53, 4.9K views. Chart is his, dated
**Wed 16-Sep-2026 10:38 am** — i.e. the setup as it stood BEFORE that day's move.

**🖼 Images stored in-repo** (the uploads directory is session-scoped and does not survive —
this is the failure mode that lost the 620 chart, so the files are committed, not just cited):
- `docs/methodology/images/mrna_2026-09-16_htf_stockcharts_daily.jpg` — his annotated daily:
  the 170.3% pole marker, the 26.2% flag depth marker, the flag rails, and the ATR(14)
  down-trendline.
- `docs/methodology/images/mrna_2026-09-17_htf_soreide_post.png` — the post itself, so his
  wording is preserved as primary source rather than only as my transcription.

> **"$MRNA High Tight Flag.**
> Wanted closer to 5 weeks because the flag was a touch deep (~26%), but that was mostly one stretch
> day (~1% over).
> Yesterday's chart from before today's move. Today it moved from the Breakout Watch spot"

### What his chart actually marks

| | |
|---|---|
| **Pole** | **170.3%**, measured off the ~$63–65 base into the spike high (~$175). The whole move is essentially **ONE GAP DAY around 2026-08-18/19** on ~200M shares |
| **Flag** | **26.2% deep** — high ~$175 down to ~$132 — over roughly **4 weeks** (19 Aug → 16 Sep) |
| **His tolerance** | wanted **~5 weeks**; accepted 4. Called 26% *"a touch deep"* and discounted it because the excess was **one stretch day, ~1% over** his bar |
| **Trigger** | *"Breakout Watch spot"* — the flag's upper rail, ~$150–155 |
| **Quote** | last 145.71 (+1.35%), open 145.32, H 146.75, L 142.67, prev close 143.77, vol 2.03M |
| **Structure** | EMA8 143.40 · EMA21 132.07 · MA50 94.93 · MA200 58.94 — price over a fanned stack |
| **Strength** | SCTR **99.7**; price performance vs $SPX **+187.28%** |
| **Volatility** | **ATR(14) 11.426 and FALLING** — he draws a red down-trendline on the ATR pane. Contraction inside the flag is part of the read, not decoration |
| **Fundamentals** | Mkt cap 57.4B, EPS **−8.01**, no dividend. Last earnings 2026-07-31, next **2026-11-05** — so the flag sits clear of an earnings date |

### 🔑 WHAT OUR OWN BOARD SAID — checked before theorising, and it refutes my first guess

`mi_flag_candidates`, MRNA, every scan day 2026-08-17 → 09-16. **We saw it all 23 days and rejected
it all 23 days.** My first draft of this note guessed the pole WINDOW was the binding constraint.
It is not — the pole passes easily. [[check-what-the-system-already-did]]

| window | our stage | our stated reason |
|---|---|---|
| 08-17 → 08-19 | unqualified | `runup_58%_below_90%` — pre-gap, no pole yet |
| 08-20 → 08-24 | unqualified | `base_age_0/1/2_below_3` — flag too young |
| **08-25 → 09-15** | unqualified | **`flag_low_128.61_below_75%_of_pole_176.66`** — 15 consecutive days, one reason |
| **09-16** | **INVALIDATED** | **`close_145.62_below_sma20_145.67`** |

**🔴 THE BINDING CONSTRAINT IS FLAG DEPTH, AND WE MISS BY ABOUT TWO POINTS.** Our rule wants the
flag low to hold **≥75% of the pole high** — a 25% maximum retracement. MRNA: 128.61 / 176.66 =
**72.8%**, a **27.2%** retracement. **He called it 26.2% and took it anyway**, in his own words
because the breach was *"mostly one stretch day (~1% over)"*. Our gate has no such notion: it reads
the extreme bar and rejects. **The pole was never the problem — `runup_pct` reads 2.4 (240%) against
a 90% floor.**

**🔴 AND THE INVALIDATION FIRED BY FIVE CENTS, THE DAY BEFORE HIS BREAKOUT.** On 09-16 we killed the
setup on `close 145.62 below sma20 145.67`. That is a **$0.05** margin on a $145 stock — 0.03% — and
his tweet the next morning says *"Today it moved from the Breakout Watch spot."* So we did not merely
decline to flag it; we actively retired it one session early, on a rounding error.

### Why this matters to #610 / #592

| example | pole | flag depth | our verdict | what actually blocked it |
|---|---|---|---|---|
| **HNGE** (in `tests/fixtures/htf_labelled.py`) | +103% / 49 sessions | — | miss | pole outside the sourced 4–8 week window |
| **MRNA** (this one) | +240% / ~1 session | 27.2% | miss, then INVALIDATED | **flag-depth floor**, then a 5-cent SMA20 kill |

**Two shared names, two different gates — so there is no single knob, and that is the finding.**
HNGE argues about the pole window; MRNA never reached that argument. Anyone reasoning about the
detector from HNGE alone would tune the wrong thing.

⚠ **Recorded as observations, NOT proposals. Both gates are admission criteria — his sole authority
(THE LINE).** Two mechanical differences are now measured and named, and the ruling is his:
1. **A depth gate has no "one stretch day" allowance.** He discounts a single bar that pokes ~1%
   through; we read the extreme and reject. That is a difference in KIND, not a threshold argument.
2. **An SMA20 invalidation has no margin.** A 0.03% breach retires a setup as surely as a 5% one.

⚠ Neither observation says our numbers are wrong. 75%-of-pole and the SMA20 stop may both be
correctly excluding names that do not pay — that is what #610's both-directions read is for.
[[htf-tweets-are-a-tuning-corpus]] · [[htf-is-detection-not-trading]] · [[rising-volume-is-a-diagnosis-not-a-revert]]

---

## 2026-09-17 — ACVA is a BUYOUT, and the brief called it a theme-engine coverage gap

**Operator, on the evening brief's line `⚓ Unanchored persistent (5-session, RS≥90) — entered: ACVA`
and its footer `theme-engine coverage gap — no theme claimed these names all week`:**

> *"From evening brief, but stock is being bought out."*

He is right, and **our own bars already say so** — no external data needed.

### The two-leg deal signature, in data we already have

| leg | ACVA |
|---|---|
| **1. announcement** | **2026-09-11: +44.2% on 114.9M shares** against a ~3M-share norm (peak RVOL **28.7×**) |
| **2. the pin** | every session since trades in a **0.19–0.48% daily range**, closes 10.41 → 10.48. Daily changes: 0.00%, +0.19%, −0.10%, +0.58% |

A cash deal price. Before 09-11 the stock ranged 4–8% a day; after, it cannot move.

### 🔴 What it did to the RS board

| | |
|---|---|
| 2026-09-10 | rank **1084**, RS 54.2 |
| 2026-09-11 | rank **7**, RS 99.7 |
| through 09-17 | rank 7 → 7 → 10 → **17**, RS still **99.3** |

**One deal gap moved a name from rank 1084 to the RS top-10, and it will hold a top rank for the
months until the deal closes** — because RS is a backward-looking 1M/3M/6M percentile and the
forward path is a flat line. It displaces real leaders for as long as it sits there.

### ⚠ EIGHT names, not one — this is a class

Screening today's RS ≥ 90 population for **4 consecutive sessions under a 1% daily range**, then
requiring the announcement leg as a control (low range ALONE is just a sleepy stock):

| ticker | RS rank | biggest up-day | peak RVOL | avg range since 09-11 |
|---|---|---|---|---|
| ACVA | 17 | +44.2% | 28.7× | 0.35% |
| UTZ | 95 | +88.7% | 31.0× | 0.35% |
| CBZ | 157 | +17.6% | 24.1× | 0.24% |
| ITGR | 160 | +20.2% | 23.4× | 0.21% |
| SAFT | 182 | +41.5% | 13.9× | 0.16% |
| BWMN | 193 | +55.8% | 20.0× | 0.28% |
| ATKR | 200 | +28.2% | 25.7× | 0.28% |
| MKTX | 228 | +29.5% | 18.2× | 0.21% |

**All eight carry both legs.** The discriminator is cheap and needs no new data:
**one >15% day on >10× volume, followed by ≥4 sessions under a 1% range.**

### What is and is not wrong

✅ **The money path is clean** — verified: zero `mi_ep_alerts` rows, zero `mi_live_trades` rows for
ACVA. The EP side never touched it.

### 🛑 CORRECTION, same evening — operator: *"We have m&a validation"*

**He is right and I should have grepped before writing the section above.** I called this an
"unmodelled exception" and presented the range-collapse discriminator as if it were a finding. **Both
already exist in this repo**, and one of them is character-for-character the check I "found":

| existing mechanism | where | what it does | cost |
|---|---|---|---|
| **M&A news classifier** | `parabolic_detector._news_check_for_exclusion` + `_NEWS_CHECK_PROMPT` | asks Perplexity *"has there been a buyout, acquisition, merger…"*, parses `event_type: buyout\|acquisition\|merger\|fda\|lawsuit\|earnings\|other\|none`, and **excludes M&A from alert-worthy stages**. 14-day TTL cache, concurrency capped at 3 | **PAID** (Perplexity per call) |
| **merger-arb pin guard** | `db.get_eod_9m_sugar_babies` | *"intraday range >= 2% of close (**rejects merger-arb pins like DBRG**)"* | **$0**, structural |

**So the accurate statement is not "we have no M&A handling" — it is that we have it TWICE and
NEITHER is wired to the RS leaders board.** `_news_check_for_exclusion` is `_`-private to
`parabolic_detector` with no external caller; the range guard sits inside the **retired 9M** path.
The unanchored/persistent surface references neither. [[check-what-the-system-already-did]]

**That makes the situation better, not worse: the fix is REUSE, not invention**, and the $0 leg is
already proven in-repo with its own named example (DBRG). My eight-name screen is best read as
independent confirmation that the existing 2%-range rule generalises — all eight clear it by a wide
margin, averaging 0.16–0.35% against a 2.0% bar.

### 🔴 What remains genuinely wrong

**The brief's footer asserts a diagnosis the data contradicts.** *"Theme-engine coverage gap — no
theme claimed these names all week"* is false for this class: a company being acquired is
**definitionally un-themeable**. `brief_composer._persistent_unanchored_material`'s docstring states
the premise — *"A name that survives 5 straight sessions with no theme claiming it is a THEME-ENGINE
COVERAGE GAP, not routine churn"* — and that premise is simply not true for deal-pinned names. It
sends me at work that does not exist.

⚠ **The RS contamination is the larger half** and is not confined to the brief: the leaders list
feeds theme discovery and every RS-ranked surface. Eight pinned names sit in the RS ≥ 90 population
right now, one of them at rank 17.

⛔ **Nothing changed.** Which names a surface admits is an admission criterion — his sole authority
(THE LINE). Filing is his call too: the board is at its ceiling, and a carryover is
operator-initiated, never agent-proposed.
[[check-our-code-before-blaming-the-world]] · [[rising-volume-is-a-diagnosis-not-a-revert]]

### Theme impact of excluding deal-pinned names — measured 2026-09-17 on his instruction

**4 of the 8 sit in a live theme; 4 are unanchored** (ACVA, ATKR, BWMN, MKTX).

| theme | stage | members now | pinned | after | effect |
|---|---|---|---|---|---|
| **Management & Business Advisory Consulting Firms** | **Mainstream** | **2** `{HURN, CBZ}` | CBZ | **1** | **theme dissolves** |
| Emerging Medical Device Innovators Breakout | Fading | 3 `{ITGR, ATEC, INSP}` | ITGR | 2 | below the 3-member floor |
| Specialty P&C Insurance Underwriters Rotation Reversal | Nascent | 17 | SAFT | 16 | none |
| Defensive Consumer Staples Rotation | Fading | 17 | UTZ | 16 | none |

### 🔴 A BUYOUT PROMOTED A THEME TO MAINSTREAM — and Mainstream is the stage the EP boost reads

`Management & Business Advisory Consulting Firms` is **two names**, `{HURN, CBZ}`, and CBZ is the
deal. Its `rs_avg` climbed **80.3 → 83.7 → 88.2 → 90.1 → 92.9** across 09-10 → 09-16, and it
**graduated Nascent → Mainstream on 2026-09-15**. That climb is CBZ's +17.6% announcement day on 24×
volume being averaged into a two-name theme.

**`in_active_theme` counts ONLY Accelerating or Mainstream** (`ep_detector.py:1568`) — it is the flag
behind the EP theme boost. So if HURN alerts, it collects a theme boost from a theme that is
Mainstream **because its other member is being acquired.** I said earlier the money path was clean;
that was true directly (no ACVA alert, no trade) and **not true indirectly** — this is the path.

⚠ Also surfaced, not chased: the theme holds **2 members while `_PROMOTE_MIN_MEMBERS = 3`**, so the
floor evidently does not bind after birth. Separate question, recorded not investigated.

**Read on the exclusion: the two theme losses are a FEATURE.** One is a deal artefact that reached
Mainstream on the deal; the other is a 3-name Fading theme. Neither is evidence against excluding —
but both are visible board changes, which is why he asked.

## 2026-09-23 — 13 marked-up TraderLion charts of 2020 leaders, operator-shared (photos)

**Full transcription and synthesis: `docs/methodology/traderlion_2020_leaders_2026-09-23.md`**;
images in `docs/methodology/operator_shared_charts/2026-09-23_traderlion_2020_leaders/`. He shared
them as the marked-up charts he owed, before deciding on the chart-vision spend (#519). CRWD, FVRR,
ETSY, DOCU, PTON, PINS, NIO, SQ, SNAP, RARE, ZM, Z, TSLA — where to buy, add and sell on a leader:
pivot breakouts from proper bases (≥5 weeks flat, ≥7 other), pocket pivots, constructive shakeouts
to the MA each stock respects, sells on closes below that MA, and failure-prone shapes (too fast up
the right side, stage 3, wide and loose). Winners only — they teach the read, not the failure rate.

## 2026-09-23 — 11 leaders through their run AND their top (John Boik, *Monster Stock Lessons*), operator-shared (photos)

**Full transcription and synthesis: `docs/methodology/boik_monster_stock_lessons_2026-09-23.md`**;
images in `docs/methodology/operator_shared_charts/2026-09-23_boik_monster_stock_lessons_2020_2021/`.
His words: *"Here's stocks that went up, topped and subsequently went down"* — the failure examples,
shared right after the TraderLion winners. ZM, PTON, DOCU, PDD, NIO, FSLY, GRWG, ROKU, FVRR, PINS,
DKNG, each 2020 run over 2021 decline. The tops share: price cutting through both the 21- and 50-day
on heavy volume, those averages then acting as resistance, climax runs, volume drying up or flipping,
and chop. FVRR 2020 is the caution: the same heavy-volume break was an add when it reclaimed fast.

## 2026-09-24 — charts support a decision, they never make it (operator note, verbatim)

> *"One note is that, like everything else, charts are not 100%, there's no perfect accuracy or
> predictive value with charts so there's ones that work and ones that don't, we need to account for
> it and can't make definitive statements either way, charts can only help/support"*

- **Applied the same turn to #519's chart read** (`docs/analysis/519_paid_run_scoping_2026-09-24.md`):
  the pass bar went from a filter (one real EP read "bad" = fail) to a LEAN (how much more often it
  reads "bad" on his condemned charts than on the ones that worked). Revised before anything ran.
- **General rule:** a chart read, his or a model's, is a supporting input to a decision. Score it as
  a lean over a population, never as a verdict on one chart; never let it block on its own.

## 2026-09-24 — CDNA high tight flag follow-up (Leif Soreide tweet + MarketSurge chart), operator-shared

- **Images:** `docs/methodology/operator_shared_charts/2026-09-24_htf_cdna_leif_soreide/` (`01_tweet.jpg`, `02_marketsurge_daily.jpg`).
- **Tweet, verbatim (2026-09-24 11:37 AM):** *"$CDNA High Tight Flag. Took a first scale after a few risk multiples. Still long. Name is extended and the greater genomics theme is still hot. This is not the kind of action you typically see when you should be on the sidelines. Leaders that keep paying while the average stock looks soft are exactly the kind of follow-through I want on the board for the next high tight flag masterclass. @RichardMoglen"*
- **Chart marks:** pole 6/22 close 25.05 → 8/3 high 49.76 (+99%, 30 bars); flag 8/3 → 8/17, high 49.76 / low 45.02 (−9.5%, 11 bars); a second shelf topping at 53.67; 9/24 at $62.61, +15.3% on +144% volume, RS 99, "+169% from pivot in 78 days".
- **Role:** a labelled HTF example for the detector (his rule 2026-08-25), the same name he shared on 08-25. Our board's read on every date is in `docs/analysis/htf_surfacing_gap_2026-08-25.md` §CDNA follow-up: TIGHTENING on both flags, never COILED, so neither breakout could trigger. HTF stays behind EP.- **Source weight (operator, same day):** *"This author specializes in htf so these examples are good study."* Leif Soreide (@LeifSoreide) posts are a primary study source for the HTF detector: save each one he shares with its images, record our board's read on the dates, and keep them together as the HTF reference set.

## 2026-09-25 — charts are the basis of his trading: discretionary, imprecise by design, critical (verbatim)

> *"Ok, align with a pause here but not a full stop, we need to figure out how best to incorporate
> charts as that is the basis of my trading, is discretionary and imprecise by design but critical
> nonetheless"*

- Said on the #519 option A result (`docs/analysis/519_option_a_result_2026-09-25.md`): a model's chart
  read leaned the right way but weakly. The paid path is PAUSED, not stopped.
- **Standing frame for any chart work:** the goal is how charts enter the process, not whether a
  machine passes a test. Pairs with his 09-24 note that charts only support a decision.

## 2026-09-24 — MRNA high tight flag (PBA @801010athlete tweet), operator-shared

- **Image:** `docs/methodology/operator_shared_charts/2026-09-24_htf_mrna_pba/01_tweet.jpg`.
- **Tweet, verbatim (2026-09-24 6:50 PM):** *"Who knows what happens but this is a model book looking HTF. $MRNA"*
- **Chart marks:** $194.82, +40.78 (+26.4%) at 4:00 PM ET 09-24; *"+128% from Pivot in 6 weeks"*; base 43.68–59.55; an earlier low 22.28 (Dec 2025); RS 99.
- **Our board:** rejected every day of the flag on depth (flag low 27% under the pole's high; the rule allows 25%) — `docs/analysis/htf_surfacing_gap_2026-08-25.md` §MRNA.

## 2026-09-26 — true EPs we were stopped out of, that kept working (operator, verbatim)

> *"If you recall, we were stopped on team but I traded it myself after and it's still on. Mrna is another
> one still working after we got stopped"*

Our live trades, read from `mi_live_trades` the same day:

| stock | EP date | our entry | what happened to our trade | price 2026-09-25 |
|---|---|---|---|---|
| TEAM | 2026-08-07 | $147.13, stop $143.21 (the opening-range low) | stopped at $143.14 at 09:43 ET, twelve minutes after entry (−$23.94) | $187.74 (+28% from our entry); he re-entered himself and still holds |
| MRNA | 2026-08-19 | $120.75 | partial at $138.46 the same morning, stop to breakeven, trailed out at $145.20 on 09-03 (+$90.79) | $198.88 (+65% from our entry) |

- **Two different failures on true EPs:** TEAM = stopped by opening noise on day one; MRNA = caught, but exited
  early on the trail while the move doubled again.
- **Use:** named cases for the winners study (which EPs are the real ones, and how to trade them) and for
  EP exit discipline (#508). Both are on his labelled real-EP list (`tests/fixtures/must_not_miss_eps.py`).

## 2026-09-27 — delayed-EP entries and stops: pivot proximity, and close-based mental stops (operator, verbatim)

> *"A couple more ideas
> 1. Entries can be proximity to a pivot, on team, I looked at the 620 chart for intraday low entry
> 2. Stops can be varies, what I mean by that is that I sometimes hold mental stops, so if it's 10sma I don't
> immediately sell but sell if it closes below it to avoid intraday churn, but if it slices though strongly then
> I may sell. So there's art in this"*

- **Entry:** near a pivot, timed by the 6/20 MACD (620) chart turning at the intraday low — on TEAM 08-07 he
  entered ~$144.39 around 12:05 ET, two hours after the 09:56 low (`docs/methodology/620_chart.md`). The lane's
  only 620 pattern anchors to the EP-day close alone.
- **Stop:** a mental stop under a level (e.g. the 10-day SMA) judged on the CLOSE, to avoid intraday churn —
  with an intraday exit only when price slices through strongly. "Art" = the judgement of what counts as strong.
- **Filed as H12 and H13** in `docs/analysis/327_hypotheses_2026-09-27.md` (#327); both are $0 replays on the
  277 real EPs. Adopting either in live trading is a stop/entry change — his call, CHANGE_PROCESS.


## 2026-09-28 — OKTA: a 10-day-average touch that recovered (operator, verbatim)

> *"okta stopped today is a example where waiting for close may be better, often i see 10sma touch then recover,
> which is what happened to it today"*

- **What the record shows:** live trade 382 (entered $167.88 on 08-27, high seen $212.50) had its trail stop at
  **$193.25 = the 10-day average** (closes through 09-25 average $193.27). OKTA opened **$192.02** on 09-28, below
  the stop, sold at **$191.50** at 09:30:01 (+$47), low **$190.50**, then **$197.64** by 09:58 ET.
- **Standing evidence:** the 09-06 exit ruling tested close-only trailing on 65 MAGNA53 trades and it lost 5.3R vs
  the intraday trail (`docs/setups/magna53_ep.md`, in-sample, no holdout). His hybrid (close-based unless it slices
  through hard — H13 in `docs/analysis/327_hypotheses_2026-09-27.md`) was never tested on the live exit stack.
- **Any change to the live trail is his call** (THE LINE, CHANGE_PROCESS).

### 2026-09-28 (later) — tests of a pivot are buy points when they hold; how a slice-through looks (operator, verbatim)

> *"we took a pretty poor stop as the stock is up nicely now. THis is something i've observed, stocks may come back to
> test pivot areas, in this case the 10SMA, and often these are buy points if test is successful vs sell points. In
> this case, it did a quick U&R of the 10day, vs slice through. I know this will add a lot more complexity to our system
> if we need to monitor all our stocks vs have stop in place, but i think this will shake us out of big winners
> sometimes which i want to prevent. Also, much of the volatility around these areas often happen in first hour of
> market open. For slice through, what i often see is mutliple intraday bars breaking lower (i.e. red bars) and bars
> that close at lower end of their range."*

- **Undercut & reclaim (U&R) of the line = hold (often a buy point); a slice-through = sell.**
- **Where the noise is:** the first hour after the open.
- **What a slice looks like intraday:** several bars in a row breaking lower (red), each closing in the lower part of its
  own range.
- **His trade-off, stated:** more monitoring complexity than a resting stop, accepted to stop being shaken out of big
  winners. Carried into #685's test design.

## 2026-10-05 — chart rulings, review sample #3 (real EP days only)

Source: his reply on https://claude.ai/artifact/2u1rfqKEagBDtceyT1bKqC (ten point-in-time charts, every date a
real EP day: open >= 9% above the prior close, volume >= 3x its 20-day average). Labels recorded in
`tests/fixtures/must_not_trade_charts.py` session 4. Before it he rejected the first build outright: *"I want
real potential EPs, not garbage to grade"* — three of its dates (CHRN 08-27, AGX 09-03, DG 08-27) were
pre-market spikes that opened only +4-6% and faded.

His words, verbatim, and what each adds to the structure read:
- **AEVA 08-06 — "bad, gapped right into resistance area and failed to take them out".** A big gap (+31.6%,
  6x volume) is not enough: where it opens relative to overhead supply decides it. Opening INTO a resistance
  zone without clearing it is the failure shape (the same supply-ladder idea as `structure_model.md`).
- **MAN 07-16 — "good, cleared a lot of highs are pviot areas to the left".** The mirror of AEVA: the gap
  CLEARS the prior highs / pivot areas on the left side.
- **HPE 06-02 — "ok, it's already quite extended on the run up to the gap with previous gap up as well, this
  is a good candidate for HTF or delayed entry".** Extension before the gap (a prior gap-up and a run) makes
  the day-1 ORB entry worse; he points it at the HTF / delayed-entry families instead of rejecting it.
- **CDNA 07-16 — "good; would've been stopped but good delay entry near EP day low".** A good EP where the
  day-1 entry would have been stopped out, and a DELAYED entry near the EP day's low would have worked — the
  delayed-entry lane's case in his own words (#327).
- **RXT 06-16 — "real date is May 7".** Wrong day; he points at 2026-05-07 (recorded POINTED_AT).
- **RUM 06-04 — "bad, it gapped down not up as well".** ⚠ Our daily bars show the open +13.2% above the
  prior close and the close below it (a gap up that reversed to a red close); his read differs and is
  recorded as he said it.
- BLZE 08-04 good · IBTA 08-04 bad · KRO 08-06 good · HURN 07-29 bad (his reply read "kro - bad"; confirmed: "last one was hurn bad").

## 2026-10-06 — Qullamaggie book interview excerpt: EP, parabolic short, momentum burst (operator-shared reference)

Shared as reference ("just got reference"), 8 page photos of an interview with Kristjan Kullamägi (Qullamaggie).
Paraphrased with short quotes; the photos were not kept. **Reference, not a ruling** — nothing here changes a live
rule until he says so (THE LINE).

**Episodic pivot (his main strategy, learned from Pradeep Bonde / Stockbee):**
- Three ingredients: "a major news item, a big gap up, and a huge increase in volume" — best "especially in a bull
  market environment". Example TEM Jan 2025 (AI healthcare app, ~10× average volume out of the gate, more than doubled).
- Finding them: a daily scan of stocks "up at least 10% on high volume"; 99% are not of interest (no news, or not
  the right type of stock). "I'm not going to buy a utility stock. It needs to be a stock that can make a big move."
  Best sectors: technology, biotech, small caps; sometimes sector-wide (quantum computing, Dec 2024).
- **Best EP is a neglected stock:** sideways for months or years, then ~10× its average daily volume. "You don't
  want a stock that has already been up a lot in a short amount of time." Example PTON Aug 2024 earnings.
- Prefers a breakout from a sideways consolidation, but it is not required.
- **Entry:** if opening volume is large enough, buy a move above the high of the FIRST 5-MINUTE bar; otherwise wait
  and buy above the first 1-HOUR bar. "I always buy into strength." **Stop: the low of the day.**
- Hold for weeks or months. LAES Dec 11 2024: a sector EP he sold the same day on a weak close although it never hit
  his stop; it then ran ~800% in under two weeks — "stick to my rules and not let my mental state influence trade
  execution."
- Themes: several stocks in one sector on the scan; one or two leaders, the rest laggards that traders chase later.

**Parabolic short:**
- Short stocks up very sharply several days in a row (several hundred percent) that start showing weakness —
  typically small-cap pump-and-dumps. Pump tell: up several hundred percent with no filings or news and not part of a
  sector theme. Once a sector is hot, small caps move on any news (vaccines 2020, quantum Dec 2024).
- **A+ setup:** up three or four days in a row, total gain at least 300%. Never short day 1 ("I've seen stocks go
  up 1,000% in one day"), rarely day 2, usually day 3 or 4 — shorting early means several mid-size losses.
- **Trigger:** break of the opening-range low, or, if it keeps rising, a break below a 5-minute candle. **Stop: the
  high of the day** (most of the time). LAES: shorted day 3, stopped out; re-shorted day 5 near $10, covered ~$5.

**Momentum burst (breakout swing, from Bonde):**
- Most of an explosive move is over in three to five days — the holding period.
- A leading stock (top 1-2% by gain over the past 1, 3 and 6 months) in an uptrend that consolidates sideways for
  one to three weeks, preferably on reduced volume; buy the breakout above the opening range or the first 5-, 30- or
  60-minute bar high (longer = worse price, fewer false breakouts); hold three to five days.

**Where this differs from our live MAGNA53 EP today (facts, for his reading — no change proposed):**
- Entry bar: we buy above the first **1-minute** bar's high (09:31–09:44); the book uses the first 5-minute bar, or
  the first 1-hour bar when volume needs confirming.
- Stop: we use entry − 2R (R = entry − ORB low); the book uses the low of the day.
- Stock type: we have no utility / "can't make a big move" exclusion — the 10-06 live entry CEG is a $94.8B utility.
- Neglect: the old score's neglect / prior-momentum terms were deleted 2026-08-22 (they fired on real EPs and junk at
  the same rate); the book names neglect as the best EP trait.
- Parabolic short: our `days_up_streak >= 3` gate matches "day 3 or 4"; see `docs/setups/parabolic_short.md` for the
  gain and trigger rules.

**TEST MAP (his word 2026-10-06: *"No changes but worth comparing and see where we can test and tweak as we refine
our system"*)** — each book rule, where it is measured, and on what. All $0 on stored data; none changes a live rule.

| Book rule | Ours today | Where it gets tested | Data |
|---|---|---|---|
| EP entry above the first 5-min bar (1-hour bar if volume unconfirmed) | first 1-min bar high | #482 bracket lab — its 5-min ORB shadow lane already has 55+ closed trades; add a first-1-hour-bar arm | `mi_orb_shadow_trades`, stored minute bars |
| EP stop at the low of the day | entry − 2R | #482 — a low-of-day stop arm beside its intraday-low / ATR variants, scored in capped dollars too (the 10-06 H10 lesson) | stored minute bars |
| No utilities; only stocks that can make a big move | no sector filter | #686 follow-up, AFTER its frozen 10-17 read (the registration cannot take new features) — sector and size as candidate features on the out-of-sample block | `mi_ep_alerts` + sectors |
| Neglect: sideways for months, then ~10× volume | neglect / prior-momentum terms deleted 08-22 (fired on real EPs and junk alike) | same #686 follow-up — a base-length + EP-day volume-multiple feature, measured on the TAIL, against his labelled EPs | `mi_daily_closes` |
| Parabolic short: day 3-4, ≥ 300% total, short the OR-low break, stop at the high of day | detection only (shadow): streak ≥ 3 + cap-tier prior move; no trigger or stop defined | `docs/setups/parabolic_short.md` — replay the book's A+ definition against our climax rows | `mi_parabolic_candidates` + minute bars |
| Momentum burst: top 1-2% by 1/3/6-month gain, 1-3 week base on lower volume, buy the OR / 5-30-60-min high, hold 3-5 days | flag board (TIGHTENING/COILED) + #397 breakout-entry shadow | #397 — the leading-stock filter and the 3-5 day hold as arms on the breakout shadow | `mi_flag_candidates`, shadow rows |

## 2026-10-07 — PENG, another trader's EP call that he confirmed (operator-shared)

He shared @TedHZhang's post (12:33 PM, 07 Oct 26): *"$PENG is an EP - double beat and raise on earnings. This is
a rare setup that I've only seen once - HVE followed by HVE and higher highs."* — with a daily chart: two
consecutive highest-volume-ever days (16M +381%, then 19M +500% vs ~3M average), the second gapping to a higher
high out of a ~36-day base, RS 94 (1M/3M/6M 98/94/97). His words: *"We caught peng this morning, good to see
confirmation from other traders."* → added to the labelled EP list (`operator_labelled_eps.md`).
- **Setup note to keep:** "HVE followed by HVE and higher highs" — back-to-back highest-volume-ever sessions,
  the second making a higher high — is the trader's name for it; reference only, not a rule.
- **What we did:** HIGH 73.8, catalyst `strong` (the grader saw 'multiple company records' + a raised FY2027
  outlook but not the figures), live #414 — trigger $69.20 (ORB high), filled $72.21, stop $62.20.
- **His follow-up, same day:** *"The other things to note is the horizontal pivot lines that trader drew on the
  chart. You can see a clear pivot there, so this is useful for charting."* What the chart draws (read off the
  image he shared, so approximate prices): a horizontal line at each prior swing HIGH, carried right to today,
  labelled with **days since that high · depth of the pullback from it** —
  - **"36 days · 31%"** at ~$66: the late-August swing high; the base under it fell ~31% (to ~$45) over 36 days.
    The 10-07 EP gapped and held ABOVE this pivot (close $72.78) — the level it cleared.
  - **"63 days · 51%"** at ~$90: the July spike high (that day was itself an EP, marked E); ~51% down to the base
    low over 63 days. Still ~24% overhead — the next supply shelf.
  - Two short minor pivots (~$53.5, ~$57) inside the base, cleared on the way up in late September.
  Why it matters for us: these are the supply-ladder levels of `structure_model.md` drawn explicitly — "which
  pivot did the gap clear, and how far is the next one" — with the base's length and depth attached.

## 2026-10-11 — Pradeep Bonde (stockbee): "Growth stocks EP" — sudden acceleration on a neglected stock (operator-shared reference)

Shared with "we know this already, but here's bonde teaching about neglected stocks in EP concept". Source: @PradeepBonde
post, 2026-10-11 9:16 AM, "Sudden acceleration in revenue, profit, and margins on neglected stock — from my presentation to
members just a few minutes ago." Image kept: `docs/methodology/images/bonde_growth_stocks_ep_neglected_2026-10-11.png`.
**Reference, not a ruling** — nothing here changes a live rule until he says so (THE LINE).

The slide, transcribed ("Growth stocks EP"):
- **growing** — "significantly higher than average stock in mkt", on **profits, margins, sales, roe, roi**.
- In red: **"sudden acceleration in sales or profitability or margins"** — the trigger.
- In red: **"neglected"** — the stock it happens to.

How it maps to what we already run (no change proposed):
- **Acceleration** is already a scored input: the catalyst rubric scores trailing acceleration (revenue YoY + decel/accel);
  the forward/projected leg is #333 (catalyst durability). Our standing read is that the edge is SURPRISE versus
  expectation, not magnitude (memory `ep-edge-is-surprise-not-magnitude`) — the slide's "sudden" is the same idea.
- **Neglected** is NOT a scored axis today, on evidence: the old component (≥30% below the 52-week high) was deleted
  2026-08-22 on his sign-off because it measured BEATEN-DOWN, not quiet; a quiet-base measure calibrated to his MRNA
  annotations scored AUC 0.42 (real EPs had SHORTER quiet bases than their rivals) — `ep_detector.py` ~2094. Qullamaggie's
  version (2026-10-06 entry above: "sideways for months or years, then ~10× volume") is the same thesis. Neglect as
  ATTENTION (thin analyst coverage, low prior volume) rather than price shape is untested here — `analyst_estimates_recorder`
  carries a read-side thin-coverage rule; it is a candidate if he wants it measured.
- **His reply, same day (verbatim):** *"No action yet, on your idea about low analyst coverage I don't think it's good, if
  might just include thin stocks that's are tiny caps. A corollary to that may be the lack of or deceleration of analyst
  upgrades, just a thought."* → Thin COVERAGE is ruled out as the neglect measure (it would mostly select tiny caps).
  His candidate instead: **no analyst upgrades, or a slowing pace of upgrades, before the EP** — neglect as fading
  attention, independent of size. Not scheduled ("no action yet"); if it is ever measured, the natural source is the
  rating-change headlines already flowing through the Benzinga/Alpaca news feed (upgrade / downgrade / initiation counts in
  the weeks before the gap), read against real EPs vs their board rivals, size held equal.

## 2026-10-11 (later) — Pradeep Bonde: "What is neglect..." — five kinds (operator-shared reference)

Shared with "Bonde just shared his definition of neglect". Image kept:
`docs/methodology/images/bonde_what_is_neglect_2026-10-11.jpg`. **Reference, not a ruling** (THE LINE).

Transcribed (his words):
- **Financial neglect:** "A long period of time where stock had no growth. Longer the better. And then it suddenly starts growing."
- **Price neglect:** "A long period of time where stock had no meaningful price rally. Years of neglect better."
- **Volume/liquidity neglect:** "Long period of time where stock had below average daily volume."
- **News/attention neglect:** "no analyst coverage. No major news for months /years."
- **Ownership:** "funds ownership low because no reason to own stocks. Below 20 to 30 funds owning it."
- Chart examples: **GRWG** (2020-08-12 EP; annotated "neglect · not rallying in to earnings · going sideways for few months", "100/123"),
  **PDCO** (2020-12-14 EP; "63c exp 38c" — a beat against expectation), **UPWK** (2020-12-14, cut off in the image).

How each maps to what we have (no change proposed):
- **Financial** — the catalyst rubric scores recent acceleration (revenue YoY + decel/accel); "a LONG flat period before it" is not
  measured. Lives with #333.
- **Price** — note it is "no meaningful RALLY for a long time", which is NOT the same as a tight quiet base (the measure we built and
  that read backwards, AUC 0.42) and NOT "far below the 52-week high" (the component deleted 2026-08-22). A "largest rally in the past
  1–2 years stayed small" measure has never been tested.
- **Volume/liquidity** — not measured as a long-run state (our volume checks are about the gap day and the ADV floor).
- **News/attention** — Bonde names "no analyst coverage". **His 10-11 ruling stands: thin coverage alone mostly selects tiny caps**;
  his own corollary (no / slowing analyst upgrades) is on #333. A size-matched comparison would be the way to test Bonde's version
  without the tiny-cap confound. "No major news for months" is measurable from our stored headline feeds.
- **Ownership** — fund counts (13F) are not in our data.

## 2026-10-15 — MRNA: the post-EP consolidation and his two entries (operator, verbatim)

> *"I just looked at the MRNA chart, aside from EP, it's the perfect post-EP consolidation, pulled back and got really
> tight on 9/15-16 and broke out 9/17. Personally, I'd likely buy early on tight inside day on 9/16 anticipating the
> breakout, and a ORB entry on 9/17 can also work."*

**🖼 Image (committed, not cited):** `docs/methodology/images/mrna_2026-10-15_post_ep_consolidation_daily.png` — his TradingView
daily as of 10-15 (last $239.97, ADR 8.41%): the 08-19 EP gap on ~199M shares, his drawn flag rails from the ~$175 spike
high down to the mid-September tight spot, the 9/17 break and the trend to ~$240.

**Family vs setups (the CLAUDE.md definition):** post-EP consolidation is the FAMILY (Family A, #354). He names TWO setups
inside it, each with its own buy point — they need their own names and must never be pooled:
1. **Anticipation buy on the tight inside day — 9/16.** Buy before the break, in the tightest bar of the base.
2. **ORB breakout entry — 9/17.** Buy the opening-range break on the breakout day.
He gave no stop for either; the stop stays undetermined (see [[entries-and-exits-are-undetermined-for-new-setups]]).

**The bars (`mi_daily_closes`, `scripts/probes/_mrna_1015/q2.*`):**

| day | open | high | low | close | range % of close | note |
|---|---|---|---|---|---|---|
| 09-11 | 137.91 | 149.73 | 135.01 | 143.97 | 10.2 | the wide day whose high caps the base |
| 09-14 | 144.93 | 147.34 | 139.02 | 146.69 | 5.7 | |
| 09-15 | 146.00 | 148.70 | 141.16 | 143.77 | 5.2 | tight |
| **09-16** | 145.26 | 148.93 | 142.30 | 145.62 | **4.6** | **his inside day** — the tightest bar (about half its ADR); low inside 9/15's, high 0.15% over it, so a strict inside-day rule would miss it by 23 cents |
| **09-17** | **152.50** | 161.96 | 149.50 | 158.07 | 7.9 | **his ORB day** — opened above the 9/11 high on 2.2x the prior day's volume |

**WHAT OUR SYSTEM SAID — checked before writing (`scripts/probes/_mrna_1015/q1.*`):**

| day | flag stage board | delayed-entry lane |
|---|---|---|
| 09-10 → 09-15 | unqualified — `flag_low_128.61_below_75%_of_pole_176.66` (the depth gate, recorded 09-17) | no trigger |
| **09-16** (his anticipation day) | **INVALIDATED** — `close_145.62_below_sma20_145.67` (the 5-cent kill, recorded 09-17) | no trigger |
| **09-17** (his ORB day) | unqualified — **`ma_stack_not_stage2_144.5/144.9/96.6`** | no trigger |
| 09-18 | unqualified — `ma_stack_not_stage2_145.0/145.9/98.2` | no trigger |

**🔑 A THIRD gate, not in the 09-17 note:** on the breakout day itself the board read `ma_stack_not_stage2` — the short
averages were still tangled (144.5 vs 144.9) after the pullback, so the stack test failed exactly when the base resolved.
So MRNA was blocked by three different gates on three different days (depth, then a 5-cent SMA20 kill, then the MA-stack
order). The delayed-entry lane never fired at all — 9/17 is ~20 sessions after the EP.

**Pole vs EP — one clarification so the two MRNA notes do not read as two definitions:** the 09-17 note's "pole" (170% in his source's chart, our `runup_pct` 2.4) runs from the ~$52-65 base to the spike HIGH ($176.66); the 08-19 EP note measures the gap day from its ~$120 open. Both share the same pole HIGH, and our depth gate is `flag_low / pole_high` (128.61 / 176.66 = 72.8% vs the 75% bar) — so the depth math does not depend on where the pole starts; only the runup figure does.

**His emphasis, the same day (verbatim):**
> *"i want to emphasize that this is a really good setup per my estimation, also give it was a strong EP, pulled back
> orderly and tightened, lower vol then broke out again"*

**So this is a TOP-RATED labelled example — his own five-part definition of a good post-EP consolidation, each checked
against the bars:**

| his trait | MRNA, from `mi_daily_closes` / his chart |
|---|---|
| 1. a **strong EP** before it | 08-19 gap on ~199M shares (his "textbook EP", 08-19 note) |
| 2. an **orderly pullback** | ~$175 spike high down to ~$128-135 over 08-20 → 09-10, inside his drawn rails — no collapse through the base |
| 3. it **tightened** | daily range fell to 5.2% (09-15) and 4.6% (09-16) of close, about half its ~8% ADR |
| 4. **lower volume** | 8.2M (09-15) and 8.8M (09-16) vs 15.3M on 09-11 and ~199M on the EP day |
| 5. **broke out again** | 09-17 opened $152.50 above the 09-11 high ($149.73) on 19.2M (2.2x the prior day), closed $158.07; ~$240 by 10-15 |

⚠ **Recorded as a labelled example, not a proposal.** All three are detection/admission criteria (THE LINE), and HTF /
consolidation work stays behind EP profitability ([[priority-ep-profitability-before-new-setups]],
[[htf-is-detection-not-trading]]). Use: the #697 corpus (MRNA is `htf` there and, since 2026-10-15, carries the two entry days, the
third gate and his TOP rating — `tests/fixtures/htf_labelled.py`); the anticipation-vs-breakout split is a #354 / Family A question for when that work opens.

## 2026-10-15 — share count vs relative volume on EP gap days (James Muninn, reposted by stockbee), operator-shared "food for thought"

**🖼 Image:** `docs/methodology/operator_shared_charts/2026-10-15_muninn_9m_vs_rvol/01_tweet.png`.

> **Tweet, verbatim (@Muninn, reposted by @PradeepBonde):** *"This screening rule by @PradeepBonde is extraordinary. And for the
> life of me I don't know why it works. But does it even matter? He screens Episodic Pivots (catalyst trade) with a simple 9M+
> shares on gap day. When tested on all qualified gappers since 1992, this filter outperforms the relative volume screen. The names
> which traded 9M+ shares outperform by +0.32 R on avg.. The most surprising finding though is probably that extreme relative
> volume have no reliable edge compared to lower relative volume.."* (quoting Bonde, 19 Nov 2023: *"A new version of EP I trade
> called EP 9 million."*)

**His chart ("Share count vs relative volume — extra R per trade vs the other gaps"; dot = average, line = 95% range), read off the image:**

| comparison | period | average | 95% range | reading |
|---|---|---|---|---|
| 9M+ shares vs under 9M | 1992-2024 | ≈ +0.32R | ≈ +0.08 to +0.57R | clears zero |
| 9M+ shares vs under 9M | 2016-2024 | ≈ +0.32R | ≈ +0.03 to +0.62R | clears zero |
| highest vs lowest relative volume | 1992-2024 | ≈ +0.27R | ≈ -0.42 to +0.97R | no edge |
| highest vs lowest relative volume | 2016-2024 | ≈ -0.15R | ≈ -0.97 to +0.68R | no edge |

**How it touches our system (stated, not proposed):**
- **Timing:** "9M+ shares on gap day" is a FULL-DAY count. Our MAGNA53 entry is the 09:31-09:45 opening range, where we have
  pre-market and projected volume, not the day's share count. As a screen it is knowable for a day-2 / delayed entry, not for our ORB.
- **Our admission leans on RELATIVE volume** (pre-market and projected RVOL at scan time). His chart says extreme RVOL carries no
  reliable edge over low RVOL, while an absolute share count does. Consistent with [[ep-edge-is-surprise-not-magnitude]] only in part:
  a share count is a liquidity/participation measure, not a surprise measure.
- **The frozen #686 read (Sat 10-17)** carries 20-day dollar volume and pre-market RVOL but NOT gap-day share count, and its
  registration cannot be edited now. A $0 follow-up AFTER that read: gap-day share count (>= 9M, and as a continuous feature) vs
  RVOL on our scored candidates, tail first ([[measure-the-tail-not-the-median]]) — recorded on #686 beside the book-trait tests.
- Any change to the score or admission is CHANGE_PROCESS and his call (THE LINE).

## 2026-10-17 — Qullamaggie's BREAKOUT setup ("My 3 timeless setups that have made me tens of millions"), operator-shared reference

Source: https://qullamaggie.com/my-3-timeless-setups-that-have-made-me-tens-of-millions/ (fetched 2026-10-17). He asked to TEST a
special case of the consolidation family with these tighter criteria, plus additions of his own: group RS, RS, entry/exit timing,
bull vs bear phase. Quotes are the article's words (via a page summary).

- **Prior move:** *"A big move higher sometime in the past 1-3 months. This move can be anywhere from 30-100%+ and usually lasts
  a few days to a few weeks."*
- **Consolidation:** *"usually 2 weeks to 2 months. During the consolidation the stock price 'surfs' the rising 10- and 20-day
  and sometimes the 50-day moving average"*, with *"higher lows and tightening range."* Shapes: flat channels, symmetrical and
  descending triangles.
- **Which stocks:** *"the 1 or 2% of stocks that are up the most over these 3 timeframes: 1-month, 3-month, 6-month."*
- **Market:** bullish; when it turns bearish, *"fewer or no trades."*
- **Entry:** *"Enter on the opening range highs. The opening range highs can be the highs of the first 1-minute candle, the
  5-minute candle or the 60-minute candle."* Or simply buy as the daily chart starts to break out.
- **Stop:** *"Stop is always lows of the day and stop should not be wider than the ATR or ADR of the stock."*
- **Size:** positions 10-20% of the account; risk 0.25-1% a trade, rarely more than 1%; at most 30% of the account in one stock
  overnight.
- **Exits:** *"sell 1/3 to 1/2 of the position after 3-5 days, and then move the stop to break even."* The rest *"trailed with the
  10- or the 20-day moving average... You wait for the first CLOSE below the 10-day."*
- **What he expects:** *"In a bullish market it is very common to get moves that are 10-20x+ your initial risk if you are good at
  setup selection."*
- **Under our definitions (CLAUDE.md, SETUP vs FAMILY):** this is a SETUP inside the consolidation family. It has a defined buy
  point (the opening-range high on the breakout day) and a defined stop (the low of that day, no wider than one ADR).
- **Market rule, ATTRIBUTED, not in the article (operator-forwarded Gemini review, 2026-10-17):** Gemini review forwarded by the operator 10-17 attributes to Qullamaggie a NASDAQ 10-day > 20-day, both rising, market rule; not in the 10-17 article; source not given.
  A WebFetch of the article on 10-17 found no index moving-average rule; its only market words are the "bullish" / "fewer or no
  trades" lines above. #702 tests it as the primary bull-phase cell, using QQQ as a stand-in for the Composite, and keeps
  "SPY and QQQ above their 50-day" as the alternative cell. It is an addition to his setup, never "as written".

## 2026-10-17 — his note on the breakout ENTRY: a down-sloping trendline, not only the base high (operator, verbatim)

> *"If you actually look at all the traits, the entry he uses, break out base high, depends on how he draws it on the
> chart. A lot of time he draws a flag with a down sloping trend line and a breakout of that trend line. So I don't
> know how that translates to breakout for us, but that may dictate a lower entry than what we call a breakout. And
> with that, success and failure may differ a lot."*

- **Context:** said after the #702 discovery read (2026-10-17), whose breakout levels were all HORIZONTAL (the high of
  the last 5 or 10 sessions, or the whole base's high).
- **What #702 does with it:** adds a fourth breakout level, the down-sloping TRENDLINE across the base's highs. It is
  anchored at the pole top and drawn so that no later high sits above it, using bars up to the watch night only.
  The breakout day buys when price crosses the line's value that day. It is tested beside the horizontal levels,
  never instead of them.
- **Why it can matter:** a descending line sits BELOW the base high, so it triggers earlier and lower, and the
  stop, the R unit and the failure rate can all differ.

## 2026-10-18 — his note: read the CHARACTER of the base first, then draw the line, then set entry and exit (operator, verbatim)

> *"we should test all combinations; This is where it's difficult, when I watch qullamaggies streams the consolidation
> varies, if it's tight and flat then base high makes sense, when it's starts wide and then tightens the flag like makes
> more sense, sometimes not at the base high, etc. it's more art then science"*
>
> *"Yes, we need to look at the character of the base, e.g. if there's a larger upper wick and then settles lower and
> bases, sometimes we ignore part of the wick. This is best judged on a chart and where his streams draws out many of
> these. So maybe the initial step is to determine the character of the consolidation then from that where to draw the
> lines and where to put the setup entry and exit"*

- **What it changes in #702:** the breakout level is no longer one fixed rule (base high OR trendline). The order becomes:
  (1) classify the base's character — tight and flat, wide-then-tightening flag, wick-topped then settling lower, and
  so on; (2) draw the line by that character, e.g. ignore an outlier upper wick and use the settled highs; (3) then
  place the entry and the exit.
- **Where the labels come from:** Qullamaggie's streams, where he draws many of these by hand. Per
  [[charts-support-never-decide]], a chart read leans; it never decides alone.
- **Status:** the one-time 2025–26 read waits until this character → line step is built and frozen.

## 2026-10-18 — two Qullamaggie sources he shared, plus his go-ahead to mine the streams (free steps only)

His words: *"Do the first two for free and hold on 3rd paid."* That means pull and parse the stream transcripts and match
them to our bars. The frame-reading vision step is HELD until he okays its price. He shared two sources:
- **Kyna Kosling, "Qullamaggie Stream Notes"** — https://tradingresourcehub.substack.com/p/qullamaggie-stream-notes
  (his share link: https://share.google/6V10YzfiXjDYdY7Bl).
  - An index of notes from his streams, June 2020 to December 2023, plus interview notes.
  - Each linked post carries charts and position discussion; the index itself is free.
  - Use: a second source of labelled examples (ticker + date + what he said about the base), next to the stream
    transcripts.
- **Deepvue, "Find Stocks Like Qullamaggie"** — https://deepvue.com/screener/qullamaggie-screens/ (his share link:
  https://share.google/yFCEAfWV78OTjashw). Its screens, as the page states them (fetched 10-18):
  - Continuation base: "Stocks up at least 25% in the past month"; "Weekly volume at least 50% lower than the
    previous week"; "Trading within ~2% above or below the 10-day SMA".
  - Episodic pivot: "One-day price move over 7.5%"; "Dollar volume over $100 million".
  - Top monthly gainers: high AS (absolute strength) rating and a strong ADR.
  - Pattern names: high tight flags, continuation patterns (triangles, volatility contractions) and EPs.
  - Use in #702: the volume dry-up week over week and the within-2%-of-SMA10 test are candidate features for the P4b
    base-character step. They are recorded, never gates, until a read supports them.
- **His channel**, https://www.youtube.com/@qullamaggie: 588 videos, about 800 hours; auto-captions are downloadable.

## 2026-10-18 — his rule for where the line goes: the consolidation's CENTER OF MASS; short outliers are ignored (operator, verbatim)

Said while reviewing four of Qullamaggie's own drawn lines from his streams (RIOT 2021-04-13, SPOT 2020-08-17,
NIO 2020-12-24, AMD 2021-12-16), each drawn through a big upper wick:

> *"Yes, not just wick, in these cases he ignore some outlier parts of a daily bar, the way I'll put it is that he finds
> where the center of mass is in the consolidation and ignore the outliers if it's just a short period, meaning a 1-3 bars
> spike then drop back to the basing area. The only thing slightly off is the line for SPOT, his line is slight higher,
> you might've mistaken for another red line which is just a pointer and not a trendline."*

- **What it defines for #702 P4b:** the breakout line sits on the consolidation's center of mass, not on its single
  highest print. A spike of 1–3 bars that pokes out and then drops back into the basing area is an outlier and is
  ignored, whether it is a wick or a whole bar.
- **What it leaves open (the rule step must state it, not assume it):** how "center of mass" is measured on daily bars,
  and what counts as "back to the basing area".
- **Correction recorded:** the SPOT 2020-08-17 line read from the frame sits slightly LOW; his real line is a little
  higher. The reader took a pointer line (from a news note) for the trendline.
- **Status:** an input to the P4b character → line rule (step 6). Per [[charts-support-never-decide]], the labelled stream
  lines test the rule; they do not replace it.

## 2026-10-18 — his caution on market regime: breakouts do worse in bear and choppy markets (operator, verbatim)

> *"that is an important point, breakouts likely wont do as well in bear markets, or choppy markets"*

Said when told the P4b labelled lines are mostly from 2020–21, one bull market.
- **What #702 already carries:** the primary cell C1 buys only when QQQ's 10-day average is above its 20-day and both are
  rising; C3 is the same cell with no market filter, so the pair shows what the filter is worth. Every read reports
  results by year (2022 was a bear market) and by Apollo's daily regime label (Bull / Choppy / Correcting / Crisis),
  which exists only from 2025-03-03 — the holdout's non-Bull groups will be small.
- **Status:** reported beside the verdict, never deciding; any regime gate on paper or live is his call (THE LINE).

## 2026-10-18 — his correction on Qullamaggie's SELL rule: the first third goes at +2R, not after 3–5 days (operator, verbatim)

> *"His sell is to sell 1/3 at 2R then move to break even stop then trail rest at break of 10 or 20d, I recall he
> mentioned 10d for faster stocks and 20d for slower stocks, also depend how far the are from 10/20."*

Asked "aside from stops, what's the profit take and sell criteria", with his note that Qullamaggie stresses tightness
before the breakout (his "A+ setups") — *"higher qualifier there maybe an option"*.
- **What it changes in #702:** the 15 exit arms tested so far sell the first 1/3 (or 1/2) at the CLOSE of day 3 or 5
  (the 10-17 article's "after 3–5 days"). His rule is a PRICE target: sell 1/3 at +2R, then move the stop to breakeven,
  then trail the rest to the first break of the 10-day average (faster stocks) or the 20-day (slower stocks).
- **Open (the build must state how it reads them):** what makes a stock "faster" (e.g. its ADR), and how "how far they are
  from the 10/20" picks the average.
- **Measured the same evening (2022–24, registered trendline level, before this exit exists):** the tightest fifth of
  bases did WORST, not best — by both the range ratio (last 5 days vs the base's first 5) and the last 5 days' range in
  ADR units — and it is not explained by stop size (median stop 0.43–0.52 ADR, same-day stop-outs 35–38% in every fifth).
  So our tightness measures may not be what he means by "tight"; to be re-checked under his exit.
- **His follow-up, same evening (verbatim):** *"The day thing is also correct, it may be a combo and depends"* — the
  after-3–5-days partial is ALSO his rule; the partial may be a combination of the two (+2R or a number of days) and
  depends on the stock. So the tests carry all three: +2R, day 3/5, and whichever comes first.

## 2026-10-18 — his point on stalled breakouts: cut them for TURNOVER, even when they end near breakeven (operator, verbatim)

> *"The timing thing is interesting because a thinking is that if breakouts have no follow through in next few days then
> it may be better to get out as momentum didn't continue regardless if it isn't stopped, may be good to see what happens
> to these stocks that stalled after a breakout"*
>
> *"Cut stallers is important because funds are limited, turnover for swing trades is important, holding breakeven for a
> long time has opportunity cost"*

- **Measured the same evening (2022–24, trendline level, ORH5 entry, the registered exit):** by day 3, 1 in 10 trades
  still open had never reached +1R; they ended near breakeven (−0.10R), and none of the 322 eventual ≥5R winners was among
  them — so cutting them costs no tail. Per trade, R barely moves; the gain he names is CAPITAL-DAYS freed (scored next).
- **What it adds to #702:** a time stop ("no +1R within N days → out") is scored on R per position-day held, not only R per
  trade, and on a limited-slot account, because slots are the constraint.
- **Confirmed 2026-10-19 (his "yes")** to the definition built into the holdout read's primary: a trade that has not
  reached +1R by the close of session 3 after the breakout day (and was not stopped) is sold at that close.

## 2026-10-19 — the breakout article's full text, re-shared by him, and his pointer: "there are additional setups on these stocks" (verbatim)

His words: *"If you look closely, there are additional setups on these stocks."* Then the article's breakout section
(qullamaggie.com, "My 3 timeless setups"), pasted verbatim — the parts not already quoted in the 2026-10-17 entry:
> *"If you study thousands of the biggest winning stocks over the past 100 years they tend to move in stair steps. Meaning
> they will make a 20-50%+ move, pull back and go sideways for a while, then make another move. This is how most leading
> stocks act."*
> *"Identify the setups. You need to have a watchlist ready before the market open. You should also probably have alerts set,
> and know how many shares you want to buy."*
> *"(on the 60-minute timeframe the first candle is always only 30 minutes, 9.30-10 AM). You can use whatever timeframe or a
> combination of them. You don't even have to use any intraday chart, just look at the daily chart and enter when the stock
> is starting to break out."*
> *"This method can also be traded by anticipating the breakout but I don't find it as effective and more skill and
> experience is needed."*
> *"The rest of the position should be trailed with the 10- or the 20-day moving average. Depends on how fast the stock is.
> If a beginner stick to the 10-day."*
> *"There are variations of this setup but the premise stays the same. ... this setups also works on the weekly chart and the
> intraday (1- and 5-minute) charts. On the intraday timeframe this setup is called Holy Grail by some on the daily it can be
> called a hight tight flags sometimes. It's pretty much flat channels, symmertrical and descending triangles."*
- **What his pointer adds to #702:** the STAIR STEP — one leading stock gives several breakout setups in a row (move →
  sideways → move). Each step's base is its own C0 base in our runner (a new pole); what the tests never split is the STEP
  NUMBER (first base of a run vs the second or third).

## 2026-10-19 — his point on how Qullamaggie's breakouts make money: a ~25% win rate, outliers and small losses (operator, verbatim)

> "Qullamaggie claims his winrate is around 25%, his strategy depends on outliers and taking small losses"

Said after the 2017–21 read (#702), whose strict group read +0.28R per trade on 180 with one +54R trade carrying it.
**What it means for the tests:** an outlier-driven setup is judged on the outliers it catches and the size of its losses,
not on its win rate or its result without its best trades. A "mean without the top five" bar structurally fails exactly
this profile. On his terms (2017–21, every breakout): losses are small (about −1.0R on average), winners 34% — but winners
average only about +2R and a ≥ 10R trade comes about once per 80 trades, so the outliers do not pay for the losers.
Analysis: `docs/analysis/cb_2017_21_read_prereg_2026-10-19.md` §Addendum (his outlier point).

## 2026-10-19 — his question on the breakout ENTRY: scout it on intraday bars as price moves into the breakout area (operator, verbatim)

> "on breakouts, should we move to intraday bars to scout for an entry once it's moving into breakout area? I know he uses
> hourly bars, but 5min to 1hr intraday can show if the breakout is happening"

Asked after the TSLA 2020 example (our rule bought the 2020-05-18 intraday poke above the May triangle line, closed below,
stopped the same day; his breakout was the 2020-06-01 range expansion). Recorded late (captured 2026-10-19 with the
hourly-close entry test it motivates; #702).

## 2026-10-19 — his rulings on the partial and the stop after it (operator, verbatim)

Asked whether his "sell a third after 3–5 days" applies only when the trade is in profit (TSLA 2020-06-01: our day-3 rule
sold a third BELOW cost on 06-04, moved the stop to cost, and the 06-05 dip took the rest out before the run to $68):

> "Yes, and maybe we need to vary the stop adjustment, can we try adjusting stop so the whole trade is breakeven after
> taking the partial?"

**What it means:** (1) the day-based third is sold only when the trade is in profit; (2) after the partial, the stop goes
where the WHOLE trade nets zero, not to the entry price: with a third sold at price p and two thirds left, stop =
fill − (p − fill) / 2, never below the original stop. A third at +2R puts that stop at fill − 1R — the original stop. His
follow-ups: *"Wait , with 2r profit the original stop will be breakeven for the trade"* and *"This makes more sense given
original stop is where the pattern would fail"* — the stop belongs where the PATTERN fails, not at the entry price. Test:
`docs/analysis/cb_exit_partial_prereg_2026-10-19.md` (#702).

## 2026-10-20 — HTFL named as a high-tight-flag breakout (operator, verbatim)

> "Did we catch htfl htf breakout today?"

HTFL 2026-10-20: +9.0% to $55.59 (high $56.30) on 2.9M shares (~2x), clearing the 10-06 high $54.32 after a ~21-session base
under a ~117% run-up. **Our two readings that night:** the HTF stage board (#697) held HTFL at WATCH (`close_vs_pivot_+6.5%`)
— no TRIGGERED, because the #146 licence needs a TIGHTENING-or-better label in the last 5 days and HTFL's last TIGHTENING was
10-06: the base was reset to INVALIDATED five times in October (10-01, 10-07, 10-08, 10-14, 10-16) by closes just under the
20-day average (by $0.03–$1.34). The consolidation-breakout shadow (#702) caught it: trendline level, ORH5 filled $52.30, stop
$51.00, close $55.59. Recorded as a labelled HTF example for the detector (a tuning datum, not a trade question).

**2026-10-22 correction (the #697 read, `docs/analysis/htf_sma20_kill_htfl_2026-10-22.md`):** three of the five October kills
were shallow (−0.04% to −0.46% under the 20-day average) and two deep (−2.70%, −3.75%). Re-scored with the rule loosened
by 0.5–2%, HTFL's 10-20 breakout STILL reads WATCH: the 5 days before it hold no TIGHTENING label at any tolerance, because
the base stopped reading tight after 10-01. The 20-day rule was not the deciding gate.

## 2026-10-20 — a short-seller's method (book excerpt, a trader interview he shared; NOTES + short quotes, not the full text) — part 1

Shared by the operator to *"glean rules that can help with our short setup"* (complement to the parabolic short, #314 /
`docs/setups/parabolic_short.md`). Interviewee: Russo (small-cap short seller who later traded longs and large caps).

**The rules as he states them (part 1):**
- **Timing a parabolic short:** wait for *"total capitulation — volume and price accelerating to stratospheric levels"*;
  short *"in the rough vicinity of what will be the top and then use risk management"*. He was stopped out the day BEFORE
  the top on MGT (2016) at an acceptable loss and re-shorted the next day — sizing + stops keep you in the game for the
  day that matters.
- **Entry day mechanics (MGT):** on the top day the stock was *"losing momentum"*; it came within 20 cents of his stop,
  then turned down slowly, then faster → he **added** and **moved the stop to the day's high**; when the stock went
  **negative on the day** he shorted more; then it collapsed. Adds and stop-tightening happen together.
- **Selection is the edge** (his partner beat him by avoiding marginal trades).
- **Catalyst first:** find the exact minute the rally began and the news issued then. A short candidate rallies on news
  that *"superficially sounds bullish but, upon closer examination, is insignificant"* (fluff; e.g. "100% revenue
  growth" while still losing the same money). **Avoid** real news: a swing from net losses to profits, genuinely positive
  trial results — *"you don't want to be short, no matter how much the stock is up"*. **No identifiable news = worry,
  don't short** (*"What am I missing?"*).
- **Bearish fundamentals:** low cash / high burn / excessive debt (a raise is likely and dilutive); **hidden share
  overhang** in the capital structure (convertible debt, warrants — e.g. 10M outstanding but 40M convertible); an
  **identifiable seller**: convertible holders at $3 when the stock runs from $2 to $5 on huge volume will convert and
  sell; a known hedge fund behind the deal is itself a bearish confirmation.
- **Frequency / process:** ~2–3 qualifying shorts a week; quality over quantity (the best 1–2 a day); research 7–9 a.m.
  before the open; skip a trade whose research is unfinished.
- **"Broken short" → long:** the news and filings say short but the stock keeps rising: a GRADUAL trend (no capitulation
  phase), price breaks that rebound, a **tight intraday consolidation then a new high of day** (1- and 5-minute bars).
  Heuristic: where would a good mid-tier short seller's stop be? If it is breached (especially after late morning) the
  trapped shorts fuel it — *"Not here; not today"* means it is a long. A stop-out of longs followed by a new high (VRPX
  2021) = *"go-time on the upside"*.
- **Shape:** shorts that work go *"straight up and then straight down"*; consolidations on the way up mark broken shorts.
- **Exits / holding:** longs exit on a trailing stop or when they go parabolic (then often flip short); **shorts last 1–3
  days — longer is a red flag.**
- **Large caps (e.g. TSLA):** no dilution / identifiable seller; wait for an obvious news-triggered parabolic move, then
  judge the news and the technical nature of the rally. (Part 1 ends mid-answer.)

### Parts 2–3 (same excerpt; notes + short quotes)
- **Large caps:** the same parabolic short *"in a more legitimate company"*; no identifiable seller, so it is the news +
  the technical nature of the rally. **Longs mirror the shorts — a capitulation trade** (a month-long rally reversed in two
  days → mean reversion); a true capitulation looks like **gap-down openings on increasingly high volume for several days**
  (April 2025 tariffs: three days). **Capitulation buys are rare; capitulation shorts are common.** If early, the stop
  protects and he tries again.
- **Biggest winners (2021): parabolic meme-stock shorts** (GME twice, AMC, DWAC). GME: long at 120 as a broken short, out
  170; short ~350 and held through his stop to the $500+ overnight high — *"I wouldn't recommend following my actions in
  this trade"* (a broken rule that happened to work).
- **Pyramiding (since 2020):** after the first short, wait for the chart to give a reason to lower the stop; instead of
  cutting risk, ADD so the risk stays the same (~1%); repeat until profits are taken or stopped. *"This pyramiding strategy
  significantly increased the ratio of my average win to my average loss."* Reactive: wait for the signal, move the stop,
  size the add.
- **His two −$50M losses = rule breaks:** (1) shorting SPY with NO parabolic move (*"not a strategy-based trade ... stupid
  trade due to overconfidence"*), held as it ground to new highs; (2) Carvana: shorted *"one stage too early"*, rode it up,
  added, out at breakeven three months later, then **re-entered without the conditions and without a risk budget**, and
  exited after an earnings gap to a year-plus high (*"another broken short"*). Lessons he draws: only the setup; a risk
  budget on every trade; a gap to new highs on real news = out.
- **Risk:** 0.5–2% per trade — 1% typical mid/large cap, up to 2% on an A+ trade in a liquid stock; **size = risk ÷ stop
  distance** (a volatile stock gets a wide stop and a small size). A winner makes roughly 2x the risk on average. Win rate
  71% since 2018, plus a high win/loss ratio from the pyramid — *"I am very selective."*
- **Process:** the edge is high-level concepts that *"rhyme"*; small-cap shorting still works (a mentee trades it). An
  analyst alerts him only to obvious setups; *"reactive rather than predictive"*; the best trades *"fit all the boxes"* and
  look almost too good to be true.

### Part 4 (end of the excerpt)
- Wait for the market's signal; build your own method from other traders' ideas, never a copy (his 2016 "Robo-trader"
  exercise: combine the traits you admire). Trading is probabilities; tail risk is always near (Taleb). **Every blow-up
  started from one small, seemingly meaningless decision that compounded** — be vigilant. Act with intention; don't tie
  identity to the outcome.

### His ruling on it (2026-10-20, verbatim)
> "Yes, but let's do this in weekend. Also, his play is to short small caps, out filters are mainly for EPs, we haven't
> tested small caps for parabolic shorts"

Our parabolic-short floors (close >= $5, $10M dollar volume, cap >= $250M) came from the EP lane; small caps — where his
dilution / identifiable-seller rules live — have never been tested for parabolic shorts. The weekend replay reads both
populations (PLAN #314).
> "This is relevant to the dilution point" · "And it's not recent offering, the whole idea is stealth dilution that is in
> the horizon. Offering is after the fact" · "Eg warrants that the run up will unlock and convert to shares is the exact
> example given"

**The dilution rule, as he reads it:** count the shares that warrants and convertibles turn into once the run-up crosses
their exercise / conversion price (the "hidden" share count not visible in shares outstanding), and the holders who will
sell them — measured point-in-time BEFORE the climax. A completed offering is after the fact and is not the signal.

## 2026-10-21 — his idea: RANK breakouts like EPs and trade only the A+ ones (operator, verbatim)

> "idea, for breakouts we'll also need ranking similar to what we try to do with EPs, but breakouts are going to be more
> common and we need a rating system to select the best ones. I recall the backtest showed 8000+ breakouts (?), that is way
> too many trades even in a 5yr period, let alone 1 or 2 yr. We need to focus on the A+ setups per Qullamaggie, he
> definitely doesn't trade all however many thousands breakouts per year."

Counts behind it (the primary, trendline level): every breakout (C0) ~3,300 a year in 2022–24 (8,989 in 2.75 years, ~63 a
week) and ~2,800 a year in 2017–21 (~53 a week); the strict group (C1) only ~29–37 a year — yet C1 shows no edge and kept
just 10 of the 352 trades on the 39 known 2020–21 multibaggers. So a FILTER has been selecting the wrong things; a RATING
that picks the best few a week from all breakouts is the untested alternative (#705).
> "yes, we should also have some secondary indicators to test, like group themes, etc." (2026-10-21, on the A+ rating)

**Ruled:** #705's round-2 read is ONE A+ rating (the two single-feature reads become its ingredients), plus SECONDARY indicators
tested on top of it — group strength and themes first. Data reach: industry-group strength (`grp_pct`, the group's 3-month
return percentile) exists in every era, so it is testable on 2017–21 and 2022–24; the theme engine's history starts 2026-03-19
(151 nights), so themes can only be read on 2026 breakouts (descriptive) and recorded forward by the shadow.

## 2026-10-22 — his lean on the stair-step number (which base in a run) for the A+ rating (operator, verbatim)

> "I'm not exactly sure, but I feel earlier the breakout the better. Later breakouts, may run out of momentum."

**Used as:** the A+ rating's stair-step ingredient is oriented EARLIER = BETTER (the first / second base of a run ranks above a later
one), registered as his stated lean with his uncertainty disclosed; the reverse orientation is reported beside as a sensitivity row,
never deciding (#705).

## 2026-10-22 — his ruling on base LENGTH in the A+ rating (operator, verbatim)

> "Ok. On line bases, volatility has to be contracting over time, tightening, if base is long but wide and loose, that's not good"

(Replying to: market condition used as a SPLIT of the result, not a scored input — "Ok"; and "a longer base rates higher" —
corrected.) **Used as:** base length is NOT rewarded on its own. What the rating scores is volatility CONTRACTING OVER THE
BASE (tightening over time — e.g. the ATR / daily range falling from the base's early part to its late part); a long base that
stays wide and loose scores badly. Base length alone is reported beside, never deciding (#705).

His follow-ups (verbatim): *"Long bases I meant"* · *"Volatility contraction can be fractal, what I mean is that you can see it
contract over months, weeks, days and or intraday. So a long base will see contract over weeks with highs and lows tightening, then
daily bars also tightening, etc. Not a hard rule but pattern should be visible"* ("Fractal not factual" — his correction).
**Used as:** contraction is read at SEVERAL SCALES and the rating rewards it being visible at more of them — weekly (the weekly
bars' highs and lows converging across the base), daily (the last days' ranges smaller than the base's earlier ones), and the
successive pullbacks inside the base getting shallower; intraday is not available before the fill. A score, never a hard gate.

## 2026-10-22 — his answers on the A+ rating's six mapped choices (operator, verbatim)

> "4. what does it mean not later in the day? Unlike EPs, breakout can happen anytime. Rest is ok"

**Used as:** 1, 2, 3, 5, 6 — yes (pullbacks as the third tightening scale; a missing scale counts as middling; the single
tightness snapshot out of the score; themes recorded forward only; best-of-1/3/6-month strength in the score). 4 — a breakout can
happen at ANY time of day, so the breakout-day range and volume are read over every minute BEFORE the entry fills, whenever it
fills (not just the first five minutes); the volume is compared with how much a normal day has traded by that minute.

## 2026-10-22 — AMRX: three entries EARLIER than our breakout entry (operator, verbatim, with his marked chart)

> "Btw, I got alert on this anticipation entry and looked at the chart, I'd probably enter the breakout a day earlier if trading breakout or even earlier if trading u&r or tight days anticipating breakout. I've marked up the chart myself for your reference."

(Replying to the 10-22 Family A digest: *"Confirm entry fired today (1) — base-high breakout + volume (control arm, SHADOW) · AMRX buy 20.48 · stop 18.79 (-8.3%)"*.)

His follow-up (verbatim): *"I only saw amrx after I got the alert it's a consolidation entry, so one of our system caught it, I just marked up the chart after the fact"*. **So AMRX is a CAUGHT name entered late, not a miss:** the anticipation board found it, and he marked the chart after its alert. The gap is the entry timing (one to two days earlier), not detection of the stock.

**🖼 Image:** `docs/methodology/operator_shared_charts/2026-10-22_amrx_family_a_entries/01_chart_marked.png` — his labels: *"Second inside day, vol contracted"*, *"Reclaim 10/20ma"*, *"Flag breakout day"*, plus a down-sloping line drawn from the 9-21 high.

**His marks on the bars** (from `mi_daily_closes`; volume as a multiple of the prior 20-day average):

| Date | His label | Bar | Note |
|---|---|---|---|
| 10-14 / 10-15 | (the undercut) | lows 18.86 / 18.79 | below the 10-08 low 18.97: the "U" of U&R |
| 10-16, 10-19 | "Second inside day, vol contracted" | 10-16 h 19.39 l 18.94 (inside 10-15), 10-19 h 19.45 l 18.95 | volume 0.70x and 0.69x |
| 10-20 | "Reclaim 10/20ma" | close 19.84 over 10-day 19.53 and 20-day 19.81 | volume 1.82x: the "R" of U&R |
| 10-21 | "Flag breakout day" | open 19.90, close 20.20, through his drawn line | volume 1.56x |
| 10-22 | (our confirm entry) | buy 20.48 (the base high), stop 18.785 (the base low) | volume 1.68x |

**What our system said:**
- The anticipation board (`mi_anticipation_consolidation`, anchor 09-28) held AMRX as `post_runup` and never `coiled`. On the 10-22 evaluation it showed no pullback shape and a tight-close streak of 0. So the in-coil "anticipate" arm never fired, and only the confirm arm fired, on 10-22.
- The consolidation breakout watch (#705's detector, `mi_consolidation_breakout_watch`) never listed AMRX. Its run-up was 16.56 (09-16 low) to 21.175 (09-21 high), +27.9%, under the 30% prior-move minimum (`PRIOR_MOVE_MIN = 0.30`).
- Same stop for comparison only (the stop is his to set; entries-and-exits-are-undetermined): with the 18.785 base-low stop, a buy near 19.45 (above the second inside day, 10-20) risks 3.4%, near 19.90 (10-21) risks 5.6%, and ours at 20.48 risks 8.3%.

**Used as:** a labelled Family A example. It names THREE separate setups, each earlier than our base-high breakout, and each needs its own buy point and stop (SETUP vs FAMILY):
1. tight days (inside days on contracting volume), bought in anticipation;
2. undercut and reclaim (U&R) of the 10/20-day averages;
3. the flag/trendline break, which maps to the existing `pivot_tl` level in `consolidation_breakout.explain_watch`.

The example feeds #705's entry question after the A+ read. It is not a verdict on the stock, and it is not a rule (htf-tweets-are-a-tuning-corpus).

## 2026-10-22 — what A+ means (operator, verbatim, replying to the #705 rating result)

> "A+ setup according to qullamaggie is based on the chart and technicals, tightness, etc."

(Replying to: his seven-ingredient A+ score read CAN'T TELL in 2017–21 and 2022–24 and is not recorded; the plan's rule names RS
leadership alone as the next test.)

**What the data already says about tightness** (read, not new; `docs/analysis/cb_aplus_rating_prereg_2026-10-21.md` RESULT):
- The score was built from his chart words: contraction at weekly, daily and pullback scale, volume dry-up, and upward expansion
  on the breakout day.
- Measured alone, tightness was among the weakest ingredients in both eras: contraction 0.79 / 0.76 big winners (≥ 10R) per
  100 against 1.235 / 0.946 for all breakouts. The 5-day range in ADR alone gave 0.82 / 0.36.
- 10-18: the tightest fifth of bases did WORST.

So either our numbers do not capture the tightness he sees on a chart, or tightness alone does not pick the outliers in this
population.

**Used as:** an open question for him — how to test HIS chart read of A+ (his eye as ground truth) against our measures. It is
not a rule change, and the registered RS-alone read is unaffected unless he says otherwise.

## 2026-10-22 — his labels are Qullamaggie's own (operator, verbatim, on my ask that he grade charts)

> "Didn't we already have all the setups discuss be qullamaggie directly on his streams, why you need me to label charts? The whole point is to quantify his system, what better labels then his own"

**Used as:** the ask for him to grade charts is WITHDRAWN. The ground truth for "what an A+ setup is" is Qullamaggie's own
words on his streams.
- **Already read once** (`docs/analysis/cb_selection_test_prereg_2026-10-19.md` RESULT): the 98 bases he DISCUSSED while they
  were still basing broke out no better than the average base of the same months (+1.01 vs +1.10 ADR over 20 sessions, CAN'T
  TELL).
- **That read's own limit is the next step:** a mention is not a trade. The stricter label is the subset he said he BOUGHT (or
  called his best). The captions carry those words, e.g. FCX 2023-01-26 *"I bought when it broke out of this flag"*. That subset
  is to be extracted from the captions (no outcome read) and tested as its own pre-registered read.

## 2026-10-22 — Qullamaggie grades on stream (operator, verbatim)

> "He often say it's A+ or not, or say it needs a free more days to tighten etc."

**Used as:** the stream captions carry Qullamaggie's own GRADES, not just mentions. That makes them the label set for A+.
- **A first $0 look at the raw caption text** (rolling captions repeat lines about 3×; not yet de-duplicated):
  - "few more days" appears on 580 caption lines and "needs to tighten" / "need to tighten" on 134;
  - "I bought" on 3,398 and "I'm long" on 390;
  - "A plus" / "A+" only on 15, so he rarely says the letter grade aloud in the captions.
- **Next (#705):** extract each graded moment (ticker, talk date, grade: bought / best / not yet — "needs a few more days" or
  "needs to tighten" / passed), outcome-free. Then pre-register two reads before any outcome:
  1. do the bases he bought or called best beat the ones he said were not ready yet, and the average base (selection);
  2. does our tightness measure separate his "not ready yet" bases from his "bought" ones (whether our numbers see the
     tightness he sees; detection, no outcome).

## 2026-10-22 — what a breakout IS (operator, verbatim, on the R decomposition)

> "\"When a big move comes, it starts 5–6 weeks after entry\" this points to wrong entry, the whole point of breakout is that it has broken the consolidation period and enter the expansion phase, if this is happening 5-6 weeks after then the entry is not a breakout by definition"

**⚠ Correction (10-22, mine):** the line he quoted was MY wording, and it was wrong. The 26–28 sessions are when the stock
REACHED a +5 ADR gain, not when its move began. A 5-ADR gain takes weeks to build at any starting point. His conclusion that
our trigger is early was tested on its own and holds (the base high is cleared later on 70–76% of fills), but the 5–6 weeks
is not evidence for it.

**Used as:** a DEFINITION. A breakout = the stock leaves the consolidation and enters the EXPANSION phase.
- A trigger after which the stock behaves like any ordinary stock for weeks, and moves (if at all) 5–6 weeks later, is not a
  breakout. It fired early or on the wrong level.
- So the decomposition's "selection" finding is re-read as an ENTRY-DEFINITION finding: our trigger (the trendline level, ORH5)
  is not catching the moment the base breaks into expansion.
- **Next (#705, measurement only):** does a real breakout — the base high cleared, on an expansion day — follow through more
  than matched ordinary stocks, and sooner? And for our triggers: when did the stock actually clear its base high relative to
  our entry?

## 2026-10-22 — where the edge comes from (operator, verbatim)

> "The edge comes from which breakout to pick (the A+ setups), but also positive risk v reward, taking small losses and making huge returns when right"

**Used as:** the edge has TWO parts, and both must be tested together.
1. **Selection:** the A+ setups.
2. **Asymmetric risk / reward:** small losses, huge returns when right.

**What the data already says about part 2 on our breakouts** (`cb_r_decomposition_2026-10-22.md`):
- The losses ARE small (about −1R each).
- The huge returns never come: a trade lasts a median 1 session (6–9 if the stop does not take it), while a 5-ADR gain takes
  5–6 weeks to build (the time to REACH it, not when it starts).
- Even on the hindsight winners (the 39), the current stop and exit kept 7.7% of the move.

So part 2 fails on HOLDING, not on loss size. Without part 1, holding longer only earns what any stock of that volatility earns
(the matched control). That is why the next read measures both on the same A+ set — his stream grades:
- do they move more than ordinary stocks;
- and what stop / hold keeps the move while the losses stay small (registered before any outcome).

## 2026-10-22 — false breakouts, and the recall check he asked for (operator, verbatim)

> "If the big moves really does come 5-6 weeks later then we just need to figure out how to but the real breakout as the big moves is already measured to be there"
> "False breakout happen, that's why we take tight stop losses"
> "We need to check of the big winners in a period, how many have a measurable breakout and how many do we catch"

**Used as:** a RECALL read, outcome-first, a detection question.
- Take the big winners of a period, then ask: how many began with a measurable breakout (a consolidation, then a break above
  it)? How many did our detector watch and trigger on? And what did our tight stop do to the ones we caught?
- False breakouts are expected; the tight stop is what makes them cheap. The read measures what the same stop does to the real
  ones.
- (The "5–6 weeks" in his first line was my wrong wording — it is the time to REACH a +5 ADR gain, not when the move starts.
  Corrected in the docs.)

## 2026-10-22 — what the comparison must measure (operator, verbatim)

> "What is the comparison measuring? We're not trying to pick winners over a year or two year, we're trying to buy a stock at the precise moment it gives the best risk to reward. We don't care about what the stock does outside this period."

**Used as:** a correction to the yardstick. The breakout-vs-ordinary-stock comparison in the R decomposition and the breakout
read measured the stock's DRIFT over 5–60 sessions (ADR units). That is the wrong question for a timing strategy. The right
measure is risk / reward AT THE ENTRY MOMENT:
- from the exact entry, with the same tight stop, how often and how far the stock gets (+2R / +5R / +10R) BEFORE the stop;
- compared with the same stop geometry placed on non-breakout moments: matched ordinary stocks on the same day, and the same
  stock on other days of its base.

The "no edge" statements so far are about drift only. Whether the breakout moment gives better risk / reward is UNMEASURED. It
is the next read after the big-winner recall.

## 2026-10-22 — getting stopped out is a stop / re-entry / timing problem, not "no edge in breakouts" (operator, verbatim)

> "If the issue is getting stopped out to really it's either a stop placement problem or a reentry problem, or entry timing but not that there's no edge in breakouts which is my point"

**Used as:** a correction of my framing. "No edge in breakouts" overstated what was measured. What IS measured, and what is not:

| Lever | Tested so far | Result |
|---|---|---|
| Stop placement | low-of-day, ½-ADR cap / floor, level − ½ ADR, base low — all capped at 1 ADR (`cb_his_exit_2026-10-18.md`) | all read the same as the day-low stop |
| Stop placement | wider than 1 ADR, or structural (the base low uncapped) | NOT TESTED |
| Re-entry | one / two / every re-break after a stop (`cb_reentry_prereg_2026-10-19.md`) | does not rescue it in 2022–24 (re-entries −0.13R), on OUR trigger |
| Entry timing | hourly-close confirmation (`cb_hourly_entry_prereg_2026-10-19.md`) | FAIL / same as ORH5 |
| Entry timing | the real breakout (base high cleared, expansion day) WITH ITS OWN STOP | NOT TESTED (only as drift) |
| The moment | the stop-relative race vs ordinary stocks with the same stop | NOT TESTED (breakouts alone sit at the coin-flip line) |

**Next (#705):** the untested rows, measured together on the same bases:
- the real-breakout entry with its own stop;
- stops beyond 1 ADR and the structural base-low stop;
- each against the same stop on matched ordinary stocks.

## 2026-10-22 — the trade count itself is a problem (operator, verbatim)

> "That is ridiculous amount, qullamaggie or any human definitely didn't trade that many breakouts, that in itself is an issue, we need to cut out 90% of the trades"

(Replying to: 13,363 breakout trades in 2017–21 (~53 a week), 8,984 in 2022–24 (~63 a week).)

**Used as:** the target population is about a tenth of C0, around 5 a week.
- **Already tried:** the A+ score's top 3 a week (534 / 288 trades — CAN'T TELL) and the strict C1 cell (180 / 79 — CAN'T TELL /
  FAIL).
- **His own breakout definition cuts close to 90% by itself:** the base high cleared on an expansion day (R2 in
  `cb_breakout_definition_2026-10-22.md`) is 1,582 / 927 entries, about 6 a week. It has not yet been tested with its own stop.
  It leads the next read.
- The graded stream picks follow.

## 2026-10-22 — bull / bear split (operator, verbatim)

> "We also split bull bear periods right? Breakouts tend to fail during bear phase, which should mean we either size down or reduce trading, this may affect R for the strategy"

**Measured the same night** (`scripts/probes/_702_race_1022/02_market_phase_split.txt`; C0 trades, the market read at D):
- **No simple market filter separates them consistently.** In 2017–21 the best breakouts came while SPY was BELOW its 200-day:
  +0.50R per trade, 2.1 big winners (≥ 10R) per 100, n = 1,654 — the 2020 rebound. Above it: −0.04R, 1.1 per 100.
- In 2022–24, below the 200-day was a little worse: −0.21R vs −0.15R.
- The QQQ 10-over-20 and QQQ-over-50-day readings split the wrong way or barely.
- So "trade less in a bear phase" would have cut 2020's best trades. Sizing by phase is his call (THE LINE). The phase stays a
  reported split in every read.

## 2026-10-22 — "uptrend / downtrend", not "bull / bear" (operator, verbatim)

> "Better phrasing should be uptrend vs downtrend instead of bull/bear, under 200d but trending up can still be uptrend"

**Used as:**
- The market split is named by TREND DIRECTION, uptrend / downtrend, never bull / bear.
- A market under its 200-day but turning up can be an uptrend.
- **Re-measured by direction** (`scripts/probes/_702_race_1022/03_market_trend_split.txt`): in 2017–21 the trades taken while
  SPY's 50-day average was FALLING did best (+0.57R per trade, 2.5 big winners per 100, n = 2,147) vs −0.08R when it was rising.
  That is the 2020 V-bottom: leaders broke out while the lagging averages still pointed down. In 2022–24 direction made no
  difference (−0.17R both ways).
- So lagging trend readings mislabel a V-bottom, and a trend filter built on them would have cut the best breakouts.

## 2026-10-22 — the recall goal (operator, verbatim)

> "I wouldn't expect to catch 100% , that's not the goal, but the really good setup ones we shouldn't miss or stopped before the run, even if we need to retry"

**Used as:** the goal is NOT full recall. It is that the really good setups are (1) watched, and (2) held when the run comes —
re-entering after a stop if needed.
- A retry rule is judged on the good-setup winners caught and held, AGAINST what the retries cost on the false breakouts.
- The next read measures exactly that: entry at the real breakout, stop variants, and up to two retries. It runs on (a) the
  measurable-breakout doublers and (b) every real breakout, with matched ordinary stocks given the same rules.
- The baseline from the recall check: 28 / 17 in at half-way of 481 / 258. Counting every fill, not just the first, 49 / 20
  were in at half-way — retries already show up.

## 2026-10-22 — trail variants as the stop (operator, verbatim)

> "On trailing the 10/20, we can test a decisive break vs quick reclaim, close below, etc. as stop"

**Used as:** the next EXIT read, after the stop / re-entry read showed the exit keeps a median 5% of the good-setup winners' moves.
It tests trail variants on the 10- and 20-day, each fixed numerically before any outcome:
- (a) the first close below (today's rule);
- (b) a DECISIVE break: a close below by ≥ 0.5 ADR, or two closes in a row below;
- (c) a QUICK RECLAIM forgiven: a close below exits only if no close back above it within 2 sessions;
- (d) an intraday low below, the tighter end.

Beside them, the +2R third sold or not. It runs on the same populations and harness as `cb_entry_stop_retry_2026-10-22.md`:
the good-setup doublers (held / kept), every real breakout vs matched ordinary stocks given the same rules. It is a measurement;
the exit rule is his call.

## 2026-10-22 — attack from both ends (operator, verbatim)

> "We need to attack from both ends, we need to filter to less breakouts, trade reasonable amount and have better way to keep winners without taking major losses"

**Used as:** the breakout work runs as TWO tracks that meet in one registered test.
- **Track A — fewer, better breakouts** (about 5–7 a week, not 55):
  - Qullamaggie's graded stream picks as the labels: what his A+ and "not yet" bases look like;
  - his own definition (the base high cleared on an expansion day, ~6–7 a week);
  - the held RS-leadership read;
  - not missing the good ones: the 50-day and 30%-run-up gates that blocked half the doublers.
- **Track B — keep the winners, keep losses small:**
  - the trail variants (decisive break / quick reclaim / close / intraday);
  - the +2R third or not;
  - the re-entry that holds about 45% of the good doublers to half their move;
  - the day-3 stall cut's interplay with the stop width.
- **Where they meet:** Track A's filter × Track B's exit, pre-registered with its bars and read ONCE on the sealed 2025–26.
- The filter, the exit and anything live are his call (THE LINE).

## 2026-10-23 — a standing data standard for backtests (operator, verbatim)

> "let's look we're still fiding issues, let's take a moment to categorize problems we know or potential ones we don't know and verify the data, and do so for future runs as well. Let's document this, and this should be in our trading brain/doc once we have it, how to best run backtests. Btw, we discussed alpaca's backtest api, any use here?"

**Used as:** a standing standard, not a one-off fix.
- `docs/methodology/backtest_data_standard.md`, plus reusable checks in `scripts/backtest_data_audit/`, being written by the
  2026-10-23 audit workflow. It holds the taxonomy of known and potential data problems and a STEP 0 data gate every registered
  read must pass.
- It moves into the trading knowledge vault (#707) when that exists.
- **Alpaca's backtest skill:** a reproducible-run workflow on the same Alpaca data, with the same blind spots: its universe is
  today's assets and it does not adjust spin-offs. We borrow its data fingerprint, fee schedule and buy-and-hold benchmark; it does
  not fix the data.

## 2026-10-23 evening — after the Track A fit FAIL (#705)

> "We need to continue and figure this out, the truth is qullamaggie used these setups to achieve 10x return in a year, in fact his ~10yr record consist of multiple 100%+ years. This works, we need to figure it out"

> "If we hit 1/66, if those 66 are real, why we miss them is the question"

> "Also, his record is audited, the returns are real, this means we can put the trades back together and achieve the same returns when looking back in those periods, that should be a fact"

Recorded as the standing frame for #705: the setups work (audited record); a backtest that fails to reproduce it is measuring our model of the method, not the method. Next read: replay his own stream-confirmed calls under his own rules (PLAN #705, Sat 10-24).

> "on your point about qullamaggie using 3 setups (breakouts, EP, parabolic shorts), which is true, but each one of the setup is high profitiable for him over multiple years, so the fact is that the setups work (at least in the past), so our backtest should show the same, if not that it's something wrong with our implementation and interpretation, not that it's not profitable given his returns using these setups are a historical audited fact"

Standing rule from this (2026-10-23): for breakouts, EPs and parabolic shorts alike, a backtest that does not reproduce profit over his years is a defect in OUR implementation or interpretation to be found — never a finding that the setup does not work.

> "what he shared is that he has compiled charts of his setups (thousands and thousands) into a database, studied them and gain confidence on his setups. THis is what I'm trying to do with charts, with rules, with backtest, etc. We're trying to recreate his knowledge base as a basis of our trading for apollo"

The north star for #705 / #707 (2026-10-23): rebuild Qullamaggie's own setup database — thousands of charts of each setup, studied until the rules are trusted — as the basis of Apollo's trading. Charts, rules and backtests are three views of that one database.

> "Slight correction, goal is to build trading knowledge brain and successfully trade those setups and strategies profitably. His database is just the starting point, proven to work, we want to rebuild it, extract knowledge, build on top of it, improve it and trade it profitably"

Corrected north star (supersedes the line above): the GOAL is a trading knowledge brain that trades these setups and strategies profitably. Qullamaggie's database is the proven STARTING POINT: rebuild it → extract the knowledge → build on top of it → improve it → trade it profitably.

> "I'm not sure how accurate that is, he buys orb high and states this many times and wrote this in his own webpage" (10-23, on my claim that he buys EPs after the gap day)

Correction recorded: a stream label's date is when he TALKED about a trade, not when he bought it. EPs are bought at the opening-range high on the gap day (his own page and streams); the labels tell us which EPs he took, not when.

> "ok" (2026-10-24, on the four vault forks: own private repo; notes + short quotes for external material; large assets in a local data folder with hashes; setups first) — recorded in `docs/design/trading_knowledge_vault_scope_2026-10-24.md`; the build is #708.

> "Iirc the bottom right of his screen is a stock list of his holding, can you verify?" (2026-10-24)

VERIFIED the same day on stream frames: the bottom-right TC2000 panel is the list "A - Positions" — titled so on 2019-11-12 (APPS frame: YINN, PBR, ENDP, RLGY, BABA, DXCM, TEVA, TDOC, MNK, BLDP, JD, MU, QLED, IPHI, APPS, FCEL, SE; "15 of 17 items") and 2021-04-07 (TDOC frame: AMAT, AAL, LRCX, TSM, SOXL, ALB, JETS, RBLX, TWTR, TQQQ, CLF, FCX, HOFV, NTLA, TIGR, SI; "20 items"); the same "A -" panel on 2020-06-15 (SHOP frame, 19 items, SHOP among them the day he said he bought it) and 2023-01-26 (MDGL frame, 8 items). It holds ETFs as well (TQQQ, SOXL, TNA, JETS, YINN). So every stream frame carries a snapshot of his holdings — the fullest record of his trades the streams hold.

> "The vault is living as in we will continue to build on it, and to it, at lessons, trading results, charts and setups, etc." (2026-10-24)

Standing rule from this: the vault is not a one-time migration. Every new lesson, trading result (each registered read's verdict), chart he shares and setup change goes INTO the vault as it is made — Apollo keeps only the implementation.

> "Either way weneed to reverse engineer his rules" (2026-10-24, on whether to test more stops on his panel trades)

> "we can infer the buy and sell dates based on when the stock appears and when the stock disappears from the list. And once we are able to lock down the date, we can infer the buy point based on the chart pattern, assuming he's using some form of his rules to enter. We're not going to be exact, but we should be in the ballpark based on that." (2026-10-24)

Method from this (#705): his rules are INFERRED FROM HIS TRADES, not tested one by one from his words. The positions list dates each buy (first appearance) and sell (disappearance); on the dated day, the chart pattern places the buy point, assuming some form of his own entry rules. Ballpark accuracy is the bar, not exactness. His words cross-check the inference.

> "let's continue with option 1 tmr" (2026-10-24, on the fork after the reverse-engineering check: option 1 = test his intraday rules from his own words first — the 1-minute / first-30-minute opening-range high to enter, 60-minute lows to stop, the 60-minute chart to exit; option 2 = spend the one sealed 2025-26 test now)

Ruling recorded (#705): the intraday layer is registered and checked BEFORE the sealed 2025-26 test is spent.

> "What seems to be the case is there's no 100% had rule, there's rules and discretion, so best to to categorize them e.g. 20% rule X, 34% rule Y, etc. To see if we get the right coverage when summed together." (2026-10-25, after the intraday check: no single entry, stop or exit rule reproduced his trades)

Method from this (#705): treat his trading as a MIX of rules plus discretion. For each decision (entry, stop, exit), list the candidate rules from his words, tag each trade with the rule that explains it, report each rule's share, and judge the set by its combined coverage — against what the same set of rules covers by chance.

> "1" (2026-10-25, choosing option 1 on the fork: keep the sealed 2025-26 data on hold — the 'RS leadership alone' breakout read, registered 2026-10-22 to run once on 2025-26, stays frozen-draft and leaves #705's done-list; it runs inside the one combined 2025-26 test — vs option 2, run it now and spend the sealed data on one stock-picking question)

Ruling recorded (#705): the sealed 2025-26 data stays unspent until an entry and an exit reproduce him; no single read spends it first.

> "we're not looking for 100% coverage, trading is an art, so some variations that are close to a set of rules applied based on context is what I hope we get out of it, then the challenge is to recreate those rules for apollo" (2026-10-26, after the rule-mix inventory: no rule set beat chance by the bar on stops or exits)

Method from this (#705): the target is not full coverage. It is a small set of rules, each applied in a CONTEXT (e.g. a fast vs a slow stock, how far it is from the 10/20-day, the market's trend, the setup), matched closely rather than exactly ("close to"). The next read asks which context picks which rule, and how much closer to his trades that gets than one rule for all; then those context rules are rebuilt for Apollo.

> "Let's be certain what we're trying to achieve first before running in circles, I see we're doing a ton on work and getting no where, wasting resources. 1. He had outsized returns, fact 2. He shared his list of traded stocks, we have the list 3. He shares his rough rules, we have it 4. We don't see his exact timing of entry and exit; but we can tell approx which day he enter/exit watch stock 5. We can based in the dates infer possible entry/exit, maybe multiple points can match 6. Before writing rules, we can verify #5 is approx correct and can reproduce his returns 7. With all of the above we can categorize into rules without any preconceived notion of what they are, we're not matching anything yet 8. Once we have all the possible rules we can then refine and try to group them and then try to align with our understood rules, we can see what can be matched and what can't be, from then we can infer flexibility of rules or even cases where rules are broken, or portion that follows no rules at all." (2026-10-26, after the context-rules read: four reads since 10-24 had each started from our own rule list)

> "I have nothing but his streams, but he streamed daily for years, it should be sufficient" (2026-10-26, answering what to check step 6 against: his own words on stream — the captions' bought / sold / stopped-out statements with prices — are the reference)

> "The key thing is stop trying to pigeon hole his trades, we're starting without any preconceptions, I want to reverse eng his trades as they are, not as we want them to be and fit into our rules, that reconciliation comes later" (2026-10-26)

Method from this (#705, supersedes the rule-library-first reads): reconstruct his trades AS THEY ARE before any rule exists. Order: (1-4) held — his returns, his list, his words, his approximate buy / sell days; (5) from the days, every plausible entry and exit point per trade, read off the chart with no rule attached (several may match); (6) check those points against what he said on stream (prices, stops, sells) and that they reproduce his returns; (7) only then group the trades by what they actually show, with no preconceived categories; (8) last, reconcile the groups with his stated rules — what matches, what flexes, where rules break, and what follows no rule. Our rule list is used ONLY at step 8.

> "Yes, but from my understanding he doesn't buy premarket" (2026-10-26, saying yes to the free minute pull for #705's as-is step 5 — 1,721 missing stock-days — and to dropping its pre-market / after-hours part)

Reading from this (#705, as-is reconstruction): his buys are placed in the regular session (09:30-16:00). The step-5 reachable ranges already use regular-hours bars only, so they stand; a buy whose bracket opens on a pre-market screenshot is read as bought in the regular session that follows (same day) or in the rest of the prior session (next-session brackets), and the panel's pre-market price on such a frame is a quote of a stock already held, not a fill. The pull fetches regular hours only.

> "Behind deciding, we should sort out which trades we're confident are correct and which we aren't, the we can run next step with these distinctions. My thinking is if we have a decent number of trades we're confident about we should be able to deduce his rough trading rules, as long as we have sufficient sample. The ones we're not confident we can decide what to do, if we include and if so what is effects are, the worse case is we include trades that aren't correct and deduce the wrong rules. Thoughts?" (2026-10-27, after #711's step 6 re-run: the day check at 73% because of the panel's blind spots; then "Go" to the main loop's tiers)

Method from this (#711): before grouping, sort the reconstructed trades by how sure we are they are right, from the SCREEN facts alone and locked before any trade's outcome is read — HIGH (buy and sale each pinned within a session, minute data, seen on 2+ streams, 398), MEDIUM (both ends within 2-5 sessions, 2+ streams, 279), ONE-STREAM (seen once: a quick trade or a misread ticker, 510), LOW (wide / missing / unclear, 401); confirmed-by-his-words is a sub-flag. Step 7 deduces the rough rules on HIGH + MEDIUM, then re-runs adding each other group and measures how much the rules move — the risk he names (wrong trades → wrong rules) becomes a measured sensitivity, and leaving the one-stream trades out is checked for tilting the rules toward winners.

> "B, that was the original ask, no preconceptions, just look at the trades" (2026-10-27, choosing option B on #711's step-7 fork: the registered sorting method read no groups in the 658 confident trades, but on made-up trades shaped like his it also missed groups planted on purpose — A was "accept one style", B "prove a stronger sorting method on made-up trades first, then run it", C "skip grouping")

Method from this (#711, step 7b): the grouping must be able to SEE a style before its "no groups" counts as "one style". So a sorting method is proven first on made-up trade sets shaped like his (same trades count, same measures moving together, the same data gaps) — it must almost never invent groups where none exist and must find a planted group of 30% of trades differing by 1.5 standard deviations on three chart measures at least 80% of the time — and only then runs once on his real trades. If no method passes, the answer is one style, stated with the size of style that would have been invisible. Registration: `docs/analysis/cb_asis_step7b_power_prereg_2026-10-27.md`.

> "i just realized something, the stocks listed in his list can be long or short, we don't know exactly except from inferring based on setup" (2026-10-28, while #711 step 7b's power run was running)

Reading from this (#711): his positions panel shows a position, never its side, so every reconstructed trade is long-or-short unknown. Already a stated limit of steps 5-7 (step 7 §9: "a short is described at its entry and cover like a long"; the holdings replay's caveat (d)) — but it decides the sign of every return and which rules a trade can match. Two sources of side, kept apart: his own words on stream (the priced caption batch alone holds 42 statements labelled short on 25 stocks — "shorted", "covered") as the known side; the setup (e.g. a parabolic run into the entry) as an INFERRED side, labelled as inferred and used only from step 8, where rules enter. The 7b grouping reads no outcome and no side, so it is unaffected; its report shows each group's known-short count beside.

> "I'm going through some of qullamaggie's video, here's one where he goes through ~50 stocks to look for setups, it starts around 44min mark where he starts with scans, then find ~50 stocks, and then go through each one looking for setups, talking about which one is good and why (e.g. surfing a moving avg then breakout, etc.) https://www.youtube.com/watch?v=438_cyYQ888&t=3040s" (2026-10-28)

Source noted (#711, step 8 input): his stream of 2020-08-10 (video 438_cyYQ888; captions already on disk, `apollo_data/cb702/qm_streams/subs/438_cyYQ888.en-orig.vtt`). From 44:31 he runs a six-month gainer scan (ADR >= 6%, dollar volume lowered to $5M, 47 results) and walks them alphabetically, saying for each whether it had a good setup and why — e.g. "makes a big move, goes sideways, surfs the 20 day ... higher lows ... tight range that breaks and a high volume breakout" (a "five and a half star setup on a five star scale"), "first bounce of the 50-day moving average, it undercuts, builds a tight range and then it has a breakout day". A labelled set: each stock his verdict and his reason, in his words.

> "btw, he goes through the charts in that vid and talks about historical setups, over the past 6mth of the stock, not the date of the stream" (2026-10-28, on the 2020-08-10 video)

Reading from this (#711 step 8 input): each label in that review is a HISTORICAL setup instance somewhere in the stock's prior six months (2020-02..2020-08), pointed at on the chart — not a setup as of 2020-08-10. The captions carry his verdict and his reason but not the date; each instance must be dated from the chart (the frame where he points) and confirmed on the daily bars (the breakout day his words describe), before it can serve as a labelled example.

> "aligned, go" (2026-10-28, on #711's step-7 fork after the 7b power run: skip adding the 510 seen-once trades; go to step 8 — read his trades against his stated rules, which name the measures to look at)

Ruling recorded (#711): + ONE-STREAM is not run; step 8 is registered next.

> "also, let's get to some near-term conclusion, some near-term rules that we're confident it to work with and refine over time as we trade, see what works, what doesn't work, gather more external info, charts, etc. breakouts is a common trading setup, there's tons of evidence and examples, let's not boil the ocean here, get a good starting point to iterate and improve instead of trying to get to 100% settled and perfect" (2026-10-28, after #711 step 7b's power run read no style an undirected sort could see)

Direction from this (#711 / the breakout setup): stop chasing a fully settled reconstruction; set a STARTING breakout rule set now — his stated mechanics, Apollo's tested execution, and selection where the evidence actually is — trade it (paper first), and refine it on what the fills and his chart grades show, adding outside material (charts, examples) as it comes. #711 step 8 is paused; the as-is work stays as a refinement source.

> "but let's not completely abandon the data we gathered, the streams, etc. we can revisit and test things out, especially the setups vid i pointed at this morning so don't pivot completely and abandon this" (2026-10-28, right after the near-term-rules note)

Reading from this (#711): the near-term rule set does not replace the stream work, it gives it a job. The streams, his positions panel and the 2020-08-10 setups review stay live as the TEST BED for the starting rules: date the video's graded setups first, then check what the starting rules would have done on each (caught / missed / caught late), and audit the 854 graded stream moments before they are used. Only #711 step 8's broad design is paused.

> "Yes paper. Did you get the rule around pulling back and 'surfing' the key moving averages (10,20, or 50), making higher lows, then breakout on volume. This was repeated many times when he discussed good setups." (2026-10-28, on the starting breakout rules)

Ruling recorded (breakout v1): **paper is a GO** for the starting breakout rule set (THE LINE: his sign-off; live stays his separate call). Rule from this (his words, and Qullamaggie's on the 2020-08-10 review): the base PULLS BACK TO and holds one of the 10-, 20- or 50-day averages ("surfs" it — "first bounce of the 50-day", "surfs the 10-day", an undercut-and-reclaim counts), makes HIGHER LOWS, then BREAKS OUT ON HIGH VOLUME. As checked 2026-10-28: Apollo's recorder had "higher lows", but "surfing" only as "stays above the 20- and 50-day" (no 10-day, no pullback-to-the-average test), and breakout-day volume was recorded but never required — both are added to v1.

> "Size paper similar to EP, grade ok but if I miss a day or two I'll catch-up so can be running list and grade as best effort from me" (2026-10-28, on breakout v1's paper rung)

Rulings recorded (breakout v1 paper): **sizing = the same as EP's** (the 2% account-risk base with EP's regime multiplier and caps; `position_size_multiplier` 1.0). **His grading is a RUNNING LIST, best effort:** a missed day is caught up later, so his grade never blocks a paper entry — every shortlisted candidate that triggers is paper-traded on the mechanical rules, and his grade (A+ / not / not yet graded) is recorded as a label to compare A+ against the rest as fills accrue.

> "touch MAs can be flexible, if it comes within a reasonable range and turns back up it may be ok, discretion of pattern" (2026-10-28, on breakout v1's moving-average rule)

Rule from this (breakout v1): the MA "touch" is a NEAR-MISS band, not a strict touch — the pullback comes WITHIN A REASONABLE RANGE of the 10-, 20- or 50-day and TURNS BACK UP. The band is set from his graded examples (the 2020-08-10 video) as a distance in the stock's own daily range (ADR), not a fixed percent; the final call on a borderline pattern is his grade (discretion), which is why the grade is recorded on every candidate.

> "also key is the surfing part, if you look at the charts he reviews, it's not touch and done, it'll surf for multiple days near the MAs, tighten, then breakout" (2026-10-28, on breakout v1's moving-average rule)

Rule from this (breakout v1): "surfing" is a STRETCH, not an event — for several sessions in a row the stock trades near (within the band of) the 10-, 20- or 50-day, riding it; the range TIGHTENS over that stretch; THEN the breakout (on volume). The number of sessions and the band are set from his graded examples (the 2020-08-10 video), not fixed in advance; one touch followed straight by a breakout does not qualify.

> "Yes" (2026-10-28, confirming breakout v1's three starting values, set from his 24 good setups in the dated 2020-08-10 review)

Ruling recorded (breakout v1, paper): surfing = 5+ sessions in a row with the low within 1.0 ADR of the 10-, 20- or 50-day; tightening = the last 5 sessions' mean range no more than 1.1x the 5 before; breakout-day volume at least 1.2x the 50-day average (replacing the provisional 1.5x, which failed 11 of his 24 good setups). Starting values, refined on paper fills (`scripts/probes/_qm_0810_review/dating_calibration.md`).

> "This scan happens prior to breakout, right? He's looking at the biggest gainers in 1,3,6 month and look for basing and then breakout of those in list. It's not biggest gainers for the day" (2026-10-28) → confirmed: the RS rule is the 1-, 3- and 6-month return ranked across all stocks the night before the breakout (best of the three ≥ 98th percentile), never a one-day gain.

> "Ok" (2026-10-28, approving breakout v1 for the Saturday paper build after the check against his 24 dated good setups: 12 caught with every rule, 14 counting two earlier fires on the same base)

Ruling recorded (breakout v1, paper): the module's base-anchor rule DROPPED (a close above an earlier peak no longer counts as the base broken); the LEVEL = the highest high of the last 5 sessions (the tight range), not the whole base's high; the universe lowered to raw close ≥ $2 and 20-session median dollar volume ≥ $5M; RS = best of the 1-, 3- and 6-month return percentiles ≥ 98, measured the night before; plus the confirmed surf (5+ sessions within 1 ADR of the 10/20/50-day), tightening (≤ 1.1x) and breakout volume (≥ 1.2x the 50-day). About 4 names a night in 2020 (`scripts/probes/_qm_0810_review/v1_check_variant*.txt`).

> "I think this is a bug, cls has always been under 10ma, never above when we entered, and we just set breakeven stop at 272, so this is wrong." (2026-10-28, on the live CLS page "closed below its trailing line ($299.80 < $330.52) — selling at the next open"); then "clear + fix + read"

Ruling recorded (live exits): the 10/20-day trailing line governs only once the trade is ARMED — bought at or above the line it entered under, or the entry day or a held day closed at or above its line; until then the hard stop and the breakeven floor alone. CLS's pending sale was cleared by hand that evening (one row). Apollo `docs/setups/exit_discipline.md` 2026-10-28.

> "ok" (2026-10-29, to the two recommendations put to him for breakout v1's paper build: how breakout volume is judged at an intraday buy, and whether the paper account's position cap is shared)

Rulings recorded (breakout v1, paper): (1) **breakout volume at the buy** — the `orh5` buy happens during the day, before the day's volume is known, so the rule "breakout volume ≥ 1.2× the 50-day" is judged at the moment the buy triggers as the volume SO FAR against the stock's normal volume BY THAT MINUTE (an intraday volume curve measured once from stored minute bars), ≥ 1.2×; (2) **the cap** — breakout v1 shares the paper account's cap of 5 open positions with the small-cap paper lane (no per-strategy cap of its own). Both were the recommendation; the alternatives put to him were EP's linear projection or no check at the buy (1), and its own cap of 5 (2).

## 2026-10-29 — chart review sample 4 ruled (outcome-blind), and ZCSH as the breakout pattern (operator, verbatim)

> "ROIV - not great, under all moving avg and not surfing it, no high lowers, no tightness.
> AKAM - crap, clear downtrend, no higher lowers, weeks below moving avgs,
> ODD - garbage, no pattern at all, chopping around
> GNRC - garbage, no pattern whatsoever, surfing DOWNWARDS
> DFTX - garbage, what am i looking at? THere's nothing here at all, looks like crap
> CCL - garbage garbage garbage, there's no breakout pattern at all
> PHVS - no
> SIG - no"

> "What you shared looks nothing like qullamaggie breakout patterns, clear strong up move, pulls back into around moving averages, make higher lows, tightens then breaks out. None of these look remotely like that, all random stocks with no pattern whatsoever."

> "Look at ZCSH today, big run up, pulls back, pulls into 50d then moves back above all moving avg making higher lows, tighten and trying to breakout today. Completely different then the ones you showed."

Shared with it (2026-10-29): an X post by @FranVezz, *"$ZCSH showing RMV of 0!"* quoting his earlier *"Showing @Deepvue RMV at 2.57 - very coiled."* — a ZCSH (Grayscale Zcash ETF) daily chart on Deepvue: a run from ~$12 in August to ~$44 in late September, a pullback into the 50-day, back above every average with higher lows, the range squeezing to an RMV of 0, sitting under ~$35 on 10-29. Image kept: `docs/methodology/images/zcsh_2026-10-29_rmv_coil_franvezz_post.png`.

Rulings recorded (#594 chart review, sample 4 — the first page shown with NO result, score or group): all eight BAD_CHART, his words per name (`tests/fixtures/must_not_trade_charts.py`, ruling session 2026-10-29). His standard for a good chart, in his words above: a clear strong up move, a pullback to around the moving averages, higher lows, tightening, then the breakout. ZCSH is his positive example of that pattern (a labelled example, not a trade call).

> "yes, single asset makes sense" (2026-10-29, to the recommendation to put single-asset funds such as ZCSH on the breakout list, but not the general ETFs)

Ruling recorded (breakout v1, paper): the universe adds SINGLE-ASSET funds — one underlying (a coin, a metal, a commodity, a currency), like ZCSH — beside common stock and ADRs. Not general ETFs. Applied as stated: the `ETV` security type (92 names on 10-29) also holds leveraged and inverse funds (AGQ, BOIL, KOLD, GLL, UCO, SCO, UGL, ZSL, YCL, YCS, ULE, EUO and the like) and multi-asset baskets (DBC, GSG, USCI, GLTR, GDLC and the like); those are not single-asset and stay out. The build derives the list from the fund names and prints the kept and the excluded for him to check.

> "on sept 8 ODD dropped 5% below all moving avg, below recent lows, it's still higher then a low on Aug 17 but no longer surfing cleaning and became less tight. Even though it gapped up next day but there's no setup on Sept 8" (2026-10-29, after being told ODD 09-09 passes every breakout v1 shape rule and only the top-2% strength rule stops it)

> "For ODD, Oct 9 is a better setup" (2026-10-29)

Rule from this (breakout v1, his reading of the setup day): the night before a breakout the stock must still be IN the pattern — a session that closes below ALL the moving averages and undercuts the recent lows has broken the surf, even when a deeper earlier low (ODD's Aug 17) keeps "higher lows" technically true. Checked on his 12 caught good setups before proposing anything (`scripts/probes/_qm_0810_review/v1_breakdown_gate_check.txt`): a check "close not below all of the 10/20/50-day AND low not below the 10 sessions' lowest low" keeps 12 of 12 and rejects ODD 09-08. His better date, ODD 2026-10-09, is a labelled positive example (`tests/fixtures/must_not_trade_charts.py`, better_date STATED).

> "yes, but we can build now?" (2026-10-29, to adding the breakdown check to breakout v1 — the night before a breakout the stock must not close below all of its 10, 20 and 50-day averages nor make a new 10-session low)

Ruling recorded (breakout v1, paper): the breakdown check is IN v1 — at the watch night D, close not below ALL of the 10/20/50-day and low not below the lowest low of the 10 sessions before; it kept 12 of his 12 caught good setups and rejects ODD 09-08. Built today (his "we can build now?"): the nightly list and the grading first, the buy and the sell next.

> "Ok a" (2026-10-29, choosing what breakout v1's top-2% strength rule ranks against: (a) every security above $2 and $5M a day, ETFs included — the pool of the check that caught 12 of his 24 good setups — or (b) only stocks and single-asset funds, 10 of 24)

Ruling recorded (breakout v1, paper): the strength percentile is ranked against EVERY security above $2 / $5M a day, funds and ETFs included; the type rule (stocks, ADRs, single-asset funds) decides only who can be LISTED.

> "Go with rec" (2026-10-29, to the two breakout v1 PAPER mechanics put to him after the phase-2 build: (1) the stop at the fill, (2) whether a +2R touch counts as the first third sold)

Rulings recorded (breakout v1, paper): (1) **the stop at the fill** — the resting order's stop is set from the last completed minute, so a flush inside the fill minute is missed; one minute after a fill the system reads the TRUE low through the fill minute: if the 1-ADR width rule fails on it, the position is sold at once; otherwise the stop is lowered to that true low (the dollar risk may then sit slightly above what was sized). (2) **the first third at +2R** — follow what ACTUALLY FILLED: a +2R touch whose resting limit did not fill is NOT a third sold (the trail does not start early and the session-3 third still applies); live then departs from the replay on exactly those paths, and the difference is recorded.

> "Friday, and option a" (2026-10-29 late, after tonight's 21:15-22:15 ET window closed before his "Deploy" reached the box: (1) deploy in Friday's 12:00-13:00 ET window rather than an override tonight; (2) the +2R third on breakout v1 PAPER)

Rulings recorded: (1) the GKOS fix (#712) and breakout v1's nightly list deploy in the Friday 2026-10-30 12:00-13:00 ET window (both, then execution), no out-of-window override. (2) **Breakout v1 paper, a +2R touch whose resting limit did not fill:** on session 3, if the close is above the fill, CANCEL the still-resting +2R limit and sell the third at the close (one third, never two); and the stop stays where it was until a third ACTUALLY sells — placing the +2R limit does not by itself move the stop to breakeven.


## 2026-10-31 — rulings on the breakout exit, the post-open EP entry, the float points and neglect (operator, verbatim)

> "Go with rec on both" (2026-10-31, answering a two-row table I sent: (1) #655 — "the pass that files a narrow theme under a broader parent now links 0 of 18 pairs, versus 4 of 54 before its change" | my recommendation "I check the 18 pairs by eye today: a real parent it missed means a fix; if there's none, leave it"; (2) Breakout paper trading — "if the planned day-3 sale of a third fails (rare), the trade ends with no third sold, against your "one third" rule" | my recommendation "Retry the sale at the next day's close")

> "Take all recs" (2026-10-31, answering this table I sent — item | my rec | reason):
> - #715: names that cross 9% only after the open | Adopt "skip if it opened below the line" | It's your own definition (the gap must exist at the open, your REGN point), and the data agrees: it dropped 4 trades, 3 of them losers, and gave up no big winner
> - #715: "buy where it crossed" | Don't adopt | Its two big winners both came before Aug 27; since then it adds losers
> - #714: +5 points for float under 50M | Keep for now | The test can't tell either way; dropping it would have removed VICR, a big winner. Re-read on Nov 21 with stored float data
> - #714: neglect | Stop testing it with price and volume | Four definitions have now shown nothing. The only untried measures need outside data, analyst coverage or news history
> - Breakout: a take-profit order that fills only partly counts as the third sold | Accept | Selling more at the day-3 close would sell more than a third; the rest still sells at the take-profit price or on the trailing stop
> - Breakout: after-hours stop change unproven | Deploy anyway | If Alpaca refuses, the stop simply stays where it was placed, never wider, and the first such fill shows it

> "that doesn't make sense, that means our buy point is below the 10% gap range which then defeats the 10% range" (2026-10-30, on REGN — the catch that opened #715)

Rulings recorded: (1) breakout v1 — a decided session-3 third that did not sell is retried at the next close; a part-filled +2R order counts as the third; the after-hours stop lower ships unproven (SSoT `docs/setups/consolidation_breakout.md`). (2) EP — a real-time flip-up whose 09:30 open is below the gap floor is skipped (#718, built shadow-first per CHANGE_PROCESS; the flip to acting is his). (3) EP score — the float points stay for now (re-read 2026-11-21); neglect is no longer tested with price / volume bars. (4) #655's parent pass is left as it is (79 pairs read by eye, none missed).


## 2026-11-01 — the way to learn breakouts: study thousands of big winners (operator, verbatim)

> "Ok. We can also table looking at the biggest winners over that period, of which how many fit our criteria vs those that don't, and of those that do is there some common features, etc. At the end of the day we're doing what qullamaggie says to do, study 1000s of winners, patterns and internalize what big winners look like." (2026-11-01, after the breakout v1 paper-baseline replay read FAIL and two follow-up tests were proposed — the slot order and a minimum stop)

Recorded: (1) his "Ok" to the two follow-up tests on the frozen 2017-2024 replay (fill the 5 slots by a different order than strongest-first; skip trades whose stop is under 10 cents below the buy), each rule chosen on 2017-21 and judged on 2022-24 only. (2) A NEW study: the biggest winners of 2017-2024 — how many fit breakout v1's criteria and how many do not (and which rule kept each one out), and what the ones that fit have in common. (3) The frame, Qullamaggie's own method: study thousands of winners and their patterns until what a big winner looks like is internalized — the work is learning from winners, not only scoring a rule set.

> "We're not trying to catch everything, there's bound to be other setups and strategies that catches bug winners of a different kind, unless breakouts catches nothing, what we're trying to do is to catch the real big breakouts" (2026-11-01, minutes after the note above)

Recorded: the big-winner study's question is RECALL OF REAL BIG BREAKOUTS, not of every big winner. The population that judges breakout v1 is the big winners whose move BEGAN as a breakout; winners of a different kind (EP gaps, V-bottom recoveries, late bases) belong to other setups and are counted only so the split is visible — a low share for them is not a breakout miss. The exception he names: if breakouts catch nothing, that is itself the finding.

> "Hold on, we can compare these stats with qullamaggie or breakout traders. This setup has low win rate, qullamaggie said 20-30% and I recall him saying profitable with ~25% win rate. This means more big winners, possibly at the expense of small winners, not sure, but that's the template to shoot for" (2026-11-01, on the expectancy table: win rate 33%, average win +1.64R, average loss -1.18R, 4.6% of trades at 3R+)

Recorded: the TEMPLATE for breakout v1 is Qullamaggie's profile, not a higher win rate — a low win rate (he says 20-30%, profitable at ~25%) paid by more and bigger big winners, possibly at the expense of the small winners. The comparison is the benchmark already measured: his own 205 holdings trades replayed (win 37%, median -1.0R, mean +1.06R, 2.9 per 100 at 10R+; `docs/analysis/cb_holdings_replay_prereg_2026-10-24.md`) against v1 (no slot limit, no costs: win 35%, median -1.0R, mean -0.00R, 1.3 per 100 at 10R+). Win rate and losses already match; the gap is the size and frequency of the winners.

> "Ok" then "Aligned" (2026-11-01, to the path-to-template grid and the exit table: A today's pp exit as the baseline; B no partial sale, the 20-day trail with a quick reclaim forgiven; C the speed trail, no partial — 20-day for slower stocks, 10-day for fast; D a third after day 3-5 only in profit, then the 20-day; E no partial, 10-day — my rec "B, C and D alongside A")

Rulings recorded: the grid runs as proposed — one variable at a time on the frozen 2017-2024 replay, each pick made on 2017-21 and judged on 2022-24, scored against Qullamaggie's template (the average trade and the 10R+ rate, his 205 replayed trades: +1.06R, 2.9 per 100), the win rate allowed to fall; the exits tested are A (baseline), B, C and D (E dropped). Nothing live changes; any adopted rule is his call after the result.

> "Can we spot check a handful of big winners which quallamaggie gets big R and we don't buy or fail to get similar return, keep iterating to see what we're missing, different" (2026-11-01, after the template grid read FAIL in every step and located the gap in the count of 5R+ winners)

Recorded: a case study, iterated — Qullamaggie's own big winners (his replayed trades at 5R+) side by side with what breakout v1 did on each (listed? bought? when? stopped? exited?), the misses classified and read by a blind second reader, then the recurring patterns turned into the next testable rule changes.

> "You also say we buy later, we may be buying a later stage base vs the first base, this is somewhat related to the neglect idea, buying newer bases vs buying late base" (2026-11-01, on the spot-check: v1 bought 8 of his 28 biggest trades on another day, mostly later and higher; LCID listed only after a 120% run)

Recorded: a hypothesis for why v1 misses his big winners — BASE STAGE. He buys the first (early, neglected) base after a decline or a long flat stretch; v1's top-2% strength rule can only pass a stock that has already run, so it buys later-stage bases. Linked to the neglect idea (an early base is one the crowd has not found yet). The spot-check's numbers point the same way: his never-listed winners were down a median 42% into their low and sat at strength 79; v1's 5R+ fits had run +27% over 3 months. Added as a question to the next breakout block: the base stage of his picks (first base vs later) against v1's trades and same-day controls.

## 2026-11-02 — first breakout v1 paper morning: his chart calls (operator, verbatim)

> "bwmn is clearly a buyout candidate" (2026-11-02 ~07:00 PT, on BWMN's resting paper buy at $42.95 on a 7-cent stop — Bernhard Capital's $43 cash buyout, signed 2026-08-10)

> "yes to both, and deploy at 12" then "both" (to: cancel BWMN's order [already cancelled 09:49 by its volume pace] + a daily-range floor on v1's list; then to: the 4.26% floor vs a 1%-only pinned-deal rule)

> "mtw doesn't even look like a good setup" (2026-11-02, on MTW — breakout v1's FIRST paper buy, filled $23.98, stop $23.44, ADR20 4.06%)

Recorded: (1) v1's list gains the named pinned-deal gate (ADR20 >= 1%) AND the 4.26% daily-range floor (his reverse-engineered pool) — shipped in the 11-02 12:00 ET deploy (`docs/setups/consolidation_breakout.md` change log 2026-11-02). (2) A LABEL: MTW on its 11-02 breakout is NOT a good setup in his eye — the first paper buy is one he would not take; the floor would have kept it off (4.06% < 4.26%). The paper position runs on its own rules (no money); his label is the selection-quality ground truth for the lane.

> "in fact, i don't even see how it's a breakout and fits criteria. It's choppy around the 10/20ma and not really making higher lows, if anything the breakout attempt is 10/28-29. I don't see any breakout pattern at all. If anything, Sept 2 looks more like it through 19.6, but not 1+ as it made a lower low the day prior." (2026-11-02, on MTW, breakout v1's first paper buy)

Recorded as a LABEL with his reasons: MTW on 11-02 is NOT a breakout — (a) choppy around the 10/20-day averages (not riding one), (b) no real higher lows, (c) the only breakout attempt was 10-28/29, already past, (d) the better (still imperfect) moment was 09-02 through $19.60, marked down because the day before made a lower low. Each reason maps to a v1 gate (surf, higher_lows, the level/timing), so the label tests how loose those gates read against his eye.

> "I just looked at CODX and PENN, how are they not making higher lowers and surfing 10/20? Those fit perfectly, i attached charts I drew on to show this." (2026-11-02 ~07:50 PT, after the shape-gate test reported that its "riding the 10/20" and "rising lows" rules rejected CODX-1 and PENN-2 — two of Qullamaggie's graded good setups, not the operator's)

**🖼 Images (committed):** `docs/methodology/operator_shared_charts/2026-11-02_codx_penn_base_reads/` — `penn_2020_marked.webp`, `codx_2020_marked.webp`. TradingView daily, EMA(10) / EMA(21) / SMA(50) / SMA(200).
- PENN: a falling line from the early-June high to ~06-23, an arrow at the 06-23 breakout, a short rising line under the lows from the 06-11 shakeout; a measure of +99% over 14 bars (the May run).
- CODX: a rising line under the base's lows from the 03-10 bottom (~$167 adjusted) through late April; the averages riding under price; a measure of +1,330% over 24 bars (the Jan–Feb run).

Recorded as a LABEL with his reasons: both bases DO make higher lows and DO surf the 10/21 by his read. His read of "higher lows" = lows above a rising line drawn from the BASE'S BOTTOM (PENN 06-11 $27.52; CODX 03-10 $167.10), a shakeout allowed; "surfing" = price holding around the 10/21-day EMAs across the base. The 11-02 test rules (three back-to-back 5-day blocks; every close for 10 days above a 10/20-day SIMPLE average) do not encode that read and are void as definitions. Bars beside the test's values: `scripts/probes/_his_charts_1102/codx_penn_bars.out`.

## 2026-11-02 — breakout v1's scorecard is Qullamaggie's own trades (operator, verbatim)

> "MTW issue was not size, the problem is there's no setup, i don't see it, it looks nothing like qullamaggie breakouts. This is the problem, you refuse to internalize that we're trying to implement the breakout setup, we're not trying to buy random stocks and make it profitable. I don't care what you think is MTW's issue. I'm telling you, MTW doesn't fit breakout setup at all" (2026-11-02, to my "MTW's problem was size, not shape" + "resume paper?" — both retracted)

> "you keep diverting from the goal of finding and implementing the breakout setup, and keep chasing around random stocks when we have all teh winner trades from qullamaggie already, it's proven, we need to trade those and that's it. After two weeks of work, the first trade is MTW is an absolute failure."

> "if you don't trade his setups then it's a gap, if you don't include his big winners than it's a gap, stop citing how you can tweak random stuff to get better ariticial R, stick to the rules"

> "we need to get as close as possible, that is the starting point and then work backwards from there to define our rules. If there's still gaps to the remaining few, I will review their charts manually"

> "and if later you find his rules to introduce too many losers, I will review what they mean manually as well via looking at samples"

Recorded as THE METHOD for breakout v1 (#717): (1) the scorecard is Qullamaggie's dated breakout buys (269 in `holdings_1024/entries.tsv`, 2017-2023) and his big winners — every one not on the list the night before is a GAP; (2) START from a list that holds as many of them as possible, then work BACKWARDS, adding only rules that keep his buys; (3) the buys still missed go to him as charts; (4) if the rules built from his trades let in many losers, samples go to him to judge what they mean — never a tightening on returns, never R / book means / random thinning as a rule test. First read (11-02): today's v1 lists 60 of the 269 (22%) and 4 of his 26 big winners (`scripts/probes/_qm_breakouts_vs_v1_1102/`).

> His labels (2026-11-02, on `scripts/probes/_qm_breakouts_vs_v1_1102/charts/dropped_11.png` — the 11 of Qullamaggie's breakout buys the backward rules dropped, each chart ending on QM's buy day):
> "HFC - looks like a bit late buy / YPF - no / EW - looks good / LMT - yes, good / LRN - yes, good / MRNA - no, maybe a different criteria / W - no, maybe EP / DOCU - no / SQM - no"

Recorded as labels on QM's buys: GOOD setups = EW 2019-08-16, LMT 2022-04-05 + 04-06, LRN 2020-08-05; NOT setups = YPF 2019-04-17, MRNA 2021-11-29 ("maybe a different criteria"), W 2020-04-07 ("maybe EP"), DOCU 2020-12-04 + 12-15, SQM 2021-09-10; HFC 2018-07-31 = "a bit late buy". Consequence for the rules: the 2.8% daily-range floor and the 1.7-daily-range shallow-base limit dropped his GOOD ones (EW 2.1%, LMT 2.6-2.7%, LRN depth 1.5) -> both loosened to keep them; the 32% run-up rule dropped only "no"s (W, DOCU x2, SQM) -> kept.

> His picks on the BLIND sample night (2026-11-02, `charts/sample_night_blind.png` — 12 names from the rebuilt list for 2020-05-07, lettered): "D - looks decent / K - looks decent / L - looks good"

Recorded as labels on 2020-05-07: SETUPS = D GOTU (decent), K PDD (decent — Qullamaggie's own buy the next day, a big winner, picked blind), L APT (good); NOT setups (not picked) = A COLD, B GLNG, C CSII, E EXAS, F HAE, G ATVI, H CVGW, I EQX, J PGR. Key: `charts/sample_night_KEY.json`. The close-vs-21-day-EMA rule (>= -0.27 daily ranges) keeps all three and removes A B C F H J; it would drop 9 of QM's buys -> those 9 charts to him (`charts/ema21_drops_9.png`).

> His labels (2026-11-02) on `charts/ema21_drops_9.png` — the 9 Qullamaggie buys the close-vs-21-day-EMA rule (>= -0.27 daily ranges) would drop: "CODX - good / AVLR - okish but likely no / SE - no / AMC - ok, but this was a very volatile meme stock back then / DKNG - looks decent / BNTX - good / LAC - okish / MARA - good / TSLA - ok"

Recorded: GOOD = CODX 2020-04-06, BNTX 2021-09-23, MARA 2021-11-30; DECENT = DKNG 2021-02-26; OK = AMC 2021-02-22 (meme, very volatile), TSLA 2022-04-21; OKISH = LAC 2021-09-30; LIKELY NO = AVLR 2020-07-29; NO = SE 2020-09-14. Consequence: -0.27 is too tight (drops 7 of his ok-or-better); the limit loosens to keep them (TSLA, 'ok', sits lowest at -0.63).

> His picks on BLIND sample night 2 (2026-11-02, `charts/sample_night2_blind.png`, 2020-09-24): "A - ok / D - ok / G - ok"

Recorded: SETUPS (ok) = A GPRE, D EVRI, G EAT; not picked = B ABR, C GNRC, E NUAN, F FFG, H FIRY, I SCHN, K INMD, L RH, and J NVDA — Qullamaggie's own buy the next day (a big winner), NOT picked by him; it stays on the list as QM's trade (the scorecard), the disagreement noted. Key: `charts/sample_night2_KEY.json`. v1's "surf" count separates this night's picks perfectly but contradicts night 1 (PDD 6 vs EQX 12) and drops 5+ of QM's big winners at any useful line -> not used.

> His picks on BLIND sample night 3 (2026-11-02, `charts/sample_night3_blind.png`, 2021-10-22): "C - ok / D - ok / F - ok / G - good"

Recorded: SETUPS = C NEX (ok), D RES (ok), F SB (ok), G AR (good); not picked = A EDU, B REKR, E INDI, H EVBG, J GDS, K MARA, L RDW, and I LCID — Qullamaggie's own buy the next day, NOT picked by him (stays on the list as QM's trade). Key: `charts/sample_night3_KEY.json`.

> His labels (2026-11-02) on `charts/move70_drops_1.png` + `_2.png` — the 23 Qullamaggie buys whose 6-month move was under 70%, sorted highest first: "A - good / B - ok / C - no / D - no / E - good / F - no / G - good / H - no / I - ok / J - good / K - ok / L - good / M - ok / N - ok / O - no / P - ok / Q - no / R - no / S - looks more like EP / T - ok / U - no / V - good / W - ok but EP look"

Recorded (letters -> `scripts/probes/_qm_breakouts_vs_v1_1102/24_move70_labels.tsv`): GOOD = AMD 2021-08-23 (69%), RCL 2021-03-15 (66%), UAL 2021-03-11 (64%), SINA 2017-10-02 (56%), AMD 2019-12-12 (52%), PFE 2021-12-13 (36%); OK = SE 2019-12-19, SRPT 2017-10-02, TSLA 2018-08-07, QS 2021-10-29 (big winner), WORK 2020-03-05, SPLK 2018-05-08, EW 2019-08-16, MU 2021-12-21 ("ok but EP look"); NO = STNE 2019-11-18, ZS 2020-03-24, MDB 2021-12-27, ANET 2018-03-12, TDOC 2019-10-31, FEAC 2020-11-30, FCX 2021-12-07 + 12-27; EXEL 2020-04-20 = "looks more like EP". Consequence: his ok-or-better QM buys reach down to a 36% run-up (PFE good, MU ok) with NOs interleaved from 66% down, so no run-up line above ~36% fits his labels — the run-up is a strong sign on random list names (his 10 picks all >= 77%) but not a cut on QM's own buys.

> "One key reason for no I see was wide and loose bases or run ups, can you check that" (2026-11-02, after the run-up size could not separate his labels)

Checked on all 72 labels (31 ok-or-better, 41 no; `scripts/probes/_qm_breakouts_vs_v1_1102/27_loose_wide*.txt`): across the WHOLE base and run-up, width and looseness measured nine ways do not separate (depth, daily range, day-to-day swing, smoothness, deepest pullback: yes and no medians nearly equal). It shows in the LAST TWO WEEKS: the spread of the last 10 closes in daily ranges — yes median 1.5, no median 2.4; a random yes is tighter than a random no 78% of the time. Line at 3 daily ranges keeps 28/31 yes (drops TSLA 2018-08-07 ok, GOTU pick, SPLK ok) and removes 10/34 no.

> "Yes, the chart should tighten leading to the breakout, not the full base" (2026-11-02, confirming the last-two-weeks tightness)

Recorded as a RULE DIRECTION for breakout v1: tightness is read into the breakout (the last ~10 sessions), not across the whole base. Best measure on his 72 labels: the spread of the last 10 closes in daily ranges (a yes is tighter than a no 79% of the time; 7 and 15 sessions 77%; full-bar spreads 68-71%). At 3 daily ranges it keeps 28/31 of his yes and removes 17/41 no; it drops 29 of QM's 245 era-A buys (2 big winners) -> charts for his labels (`charts/tight3_drops_1..3.png`).

> His labels (2026-11-02) on `charts/tight3_drops_1..3.png` — the 29 QM buys whose last 10 closes spread over 3 daily ranges, loosest first: "A - no, buy point maybe a few days earlier / B - looks like EP / C - ok / D - buy few days earlier / E - ok, but maybe a few days ealier / F - no / G - no / H - no / I - good / J - no / K - maybe a few days ealier / L - good / M - ok / N - ok / O - ok / P - ok, maybe few days ealier / Q - EP look, day before maybe breakout / R - ok / S - ok / T - ok / U - ok / V - EP / W - ok / X - ok / Y - ok / Z - no / AA - ok / AB - ok / AC - good"

Recorded (letters -> `scripts/probes/_qm_breakouts_vs_v1_1102/31_tight3_labels.tsv`). NO = SHOP 2020-04-20 (buy point a few days earlier), ZS 2020-03-24, UAL 2020-05-27, PLNT 2020-05-26, JMIA 2020-11-18 (a big winner), ANET 2018-03-12; EP = UPST 2021-08-12, NVAX 2020-05-12, EXEL 2020-04-20; "a few days earlier" = INO 2020-04-23, TSLA 2020-04-14 (+ TSLA 2018-08-07 and SPLK ok-but-earlier); the rest ok/good, down to MSTR 2021-10-11 at a 6.1-range spread. SE 2020-09-14: 'no' on the EMA21 sheet, 'ok' here (the newer kept). Consequence: on QM's buys he accepts loose last-10 spreads, so tightness falls to 0.62 on all 95 labels and works only as a ranking (with run-up: 0.70); a nightly top-50 would keep only 88 of QM's 245 era-A buys.

> "Yes" (2026-11-02, to: measure the breakout-day volume against the last 10 days instead of the 50-day average — his F1 volume rule of 10-29)

Ruling recorded for the rebuilt breakout list (#717): the volume bar on the breakout day = 1.2x the average volume of the LAST 10 SESSIONS (the base), not the 50-day average (which carries the run-up's heavy volume). On QM's 245 era-A buys: 145 fire on his buy day (was 116), 21/26 big winners (was 15), ~24 breakouts a day on the rebuilt list (was ~20). Code + SSoT change ships with the rebuilt rules (paper is off until then).

> "signd off. What's the effort to build? Can we break up into stages and start some this week?" (2026-11-02, on `docs/analysis/cb_rebuild_from_qm_trades_2026-11-02.md`)

Recorded: HE SIGNED OFF the rebuilt breakout spec (7 list rules, the order score, the buy with the 10-day volume bar). Staged build, started this week: stage 0 (Tue 11-03) the three free checks; stage 1 (build Tue-Wed, deploy Wed 11-04 21:15 ET, market-agent only, no orders) the list; stage 2 (Sat 11-07, execution) the buy job scaled to ~250 names a night + slots by the order score; stage 3 the paper switch on his word.

> His verdicts on #594 sample 5 (2026-11-02, outcome-blind, `scripts/probes/_594_sample5_1102/sample5_blind.png`, each chart ending the session before the gap): "A - ok / B - poor / C - poor / D - ok / E - poor / F - really poor / G - ok / H - ok"
> "a caveat is day before may look poor but also depends how much of a EP it is, if gap up through all the choppy areas, it may be good"

Recorded in `tests/fixtures/must_not_trade_charts.py` (ruling date 2026-11-02, his words per name): OKISH_CHART = LIFE 2026-08-04 (A), DCTH 2026-08-06 (D), ABCL 2026-08-10 (G), ASPN 2026-08-06 (H); BAD_CHART = KOD 2026-09-28 (B), EIKN 2026-08-19 (C), NUAI 2026-09-21 (E), AESI 2026-09-25 (F, "really poor"). Revealed after: of the 4 HIGH alerts that rose (+17% to +45% at 20 sessions) he passed 3 (KOD +45% poor); of the 4 skipped names that fell (-30% to -57%) he rejected 3 (ASPN -35% ok) — 6 of 8 agree with the result, blind. With sample 4 (8 of 8 rejected: 5 HIGH that fell, 3 skipped that rose modestly): 14 of 16 outcome-blind calls line up with the 20-session result. His caveat ties the pre-gap chart to the gap itself: a gap that clears every choppy zone can make a poor-looking chart good ([[structure-is-a-supply-ladder]] — the zones the gap clears).

> "which letter was the KOD chart btw" then, told it was B (his "poor", +45% at 20 sessions): "on looking at longer period, it lookeed better. 1) the two pull back is into the previous base high (around end of Dec '25) 2) the gap up cleared all time high, but more importantly, clear the congestion areas 3) volume is higest ever" (2026-11-02, KOD 2026-09-28, #594 sample 5 card B)

Recorded: his re-read of KOD 2026-09-28 on a LONGER chart than the page showed (the page: ~6 months, ending the session before the gap). What made it better, his three reasons: (1) both pullbacks held the PREVIOUS BASE HIGH (end of Dec 2025) — old resistance acting as support; (2) the gap cleared the all-time high and, more important, the congestion areas ([[structure-is-a-supply-ladder]]); (3) the gap day's volume was the highest ever. Consequence for the review pages (#594): show a longer history (to the prior base and the all-time high) AND the gap day itself — two of his three reasons live on the gap day, which the page hid. The verdict field stays his "poor" until he says how KOD counts now (asked).

> "Yes" (2026-11-02, to: should KOD 2026-09-28 now count as a good chart?)

Recorded: KOD 2026-09-28 -> GOOD_CHART in `must_not_trade_charts.py` (his first word "poor" and the long-chart re-read both kept in operator_words). Sample 5 now agrees with the 20-session result on 7 of 8 (ASPN "ok", -35%, is the one miss).

> "I'd say apsn failed to clear a major gap down on Nov 6, longer time frame or looked poor" (2026-11-02, ASPN 2026-08-06 — #594 sample 5 card H, his first call "ok", -35% at 20 sessions)

Recorded: ASPN 2026-08-06 -> BAD_CHART (his first word "ok" kept in operator_words). His reason: on the longer time frame the gap did NOT clear a major GAP DOWN from Nov 6 (2025) — overhead supply left above it ([[structure-is-a-supply-ladder]]). With KOD's re-read, both of sample 5's misses turned on what only a longer chart shows; on the long view his calls agree with the 20-session result on 8 of 8.

> "Ok." then "i auth it" (2026-11-03, to: switch the open-below-the-gap-floor skip (#718) from shadow to on — "it's your own definition (the gap must exist at the open), and it only adds skips"); and his paste of the morning's ORB skip page: "• AEIS — Gap retreated below the entry floor before entry (rt 7.5% < 9% floor ...)" / "• FN — Gap retreated below the entry floor before entry (rt 5.6% < 9% floor ...)"

Recorded: #718 ON from 2026-11-03 10:05 ET (`docs/setups/magna53_ep.md` 2026-11-03); #706's skip-page half passes (one line per ticker).

> "how do we rank again? can it be the ranking is flawed?" then "yes, we should keep tightness as i think it may still be relevant" (2026-11-03, after the EP alert ranking's decision-grade read failed: its top quarter held 0 of the big winners at 5 sessions; answered: it ranks smaller gaps, tighter gap days and less extension higher, and the gap-day extension IS the event on his reference EP)

Recorded: a v2 ranking built from his reads — zones the gap clears, volume against the stock's own history, pullbacks holding an old base high — WITH tightness kept; pre-registered in `docs/analysis/ep_rank_v2_prereg_2026-11-03.md` (#594), scored on his outcome-blind rulings first.

> "Yes" (2026-11-03, to two free tests: re-test the existing 09:31 gap re-check on live data since late August, and redo the ranking test's "old base high" as the shelf the stock broke out of)

Recorded: both running — `scripts/probes/_gap_recheck_retest_1103/` (the 9 HIGH alerts the re-check skipped since 08-28, replayed without it) and `scripts/probes/_ep_rank_v2_1103/build_f3/` (feature 3 re-defined, calibrated only on his KOD read).

> "yes i see it" (2026-11-03, the Apollo Trades dashboard shows AEHR Size 3.9% / Stop 21.9% — #706 closed on it); "let's do the blind sample tmr" (#594 sample 6 -> Wed 11-04); "yes, let's check grading tmr as well" (#624: the low-cap lane graded 35 names, 0 HIGH — check whether its grading is too strict, Wed 11-04)

> His verdicts on #594 sample 6 (2026-11-04, outcome-blind, `scripts/probes/_594_sample6_1104/sample6_blind.png` — the new page he asked for 11-02: ~2 years of daily history and the gap day itself as the last bar): "A - bad, too choopy / B - good / C - bad, gap into congestion / D - bad, weak gap didn't break 200d / E - good / F - bad / G - good / H - ok'ish / I - bad / J - good / K - bad / L - bad"

Recorded in `tests/fixtures/must_not_trade_charts.py` (ruling date 2026-11-04, his words per name): GOOD_CHART = NTRA 2026-08-07 (B), KMT 2026-08-05 (E), BLMN 2026-08-05 (G), NESR 2026-08-10 (J); OKISH_CHART = RSKD 2026-08-12 (H); BAD_CHART = IOT 2026-09-04 (A), PAGS 2026-10-05 (C), CDRE 2026-08-06 (D), ONON 2026-09-22 (F), WGS 2026-08-04 (I), DORM 2026-08-04 (K), HLIT 2026-08-13 (L). His three stated reasons are chart reads: (1) a CHOPPY base before the gap is bad (A); (2) a gap INTO congestion — overhead supply left above the open — is bad (C; the same reason as ASPN 11-02, [[structure-is-a-supply-ladder]]); (3) a WEAK gap that does not clear the 200-day average is bad (D). Our alert agreed with his eye on 7 of 12 (two of our four HIGH alerts he called bad: ONON and HLIT — HLIT our top score, 96; two below-the-bar names he called good: NTRA and BLMN, plus RSKD ok'ish).

> "Idea: build a market breath and theme dash like this for a daily view to complement the longer term views we have and the alerts I get. This can be a separate tab for market breadth. Here's an example from another app. I believe we have this data already." (2026-11-04, with a phone screenshot of another app)

**🖼 Image (committed):** `docs/methodology/operator_shared_charts/2026-11-04_daily_breadth_dash_example/other_app_breadth_and_theme_tracker.png`. What it shows: **Market Breadth** — New Highs vs New Lows (339 highs / 316 lows, 52% highs), Advance vs Decline (3,865 / 1,824, 68%), Stage Analysis as one stacked bar (Stage 1 113 · 2%, Stage 2 1,925 · 34%, Stage 3 688 · 12%, Stage 4 2,893 · 51%); **Theme Tracker** — tiles of theme name + return with a Today / 1W / 1M / YTD toggle (Silver Miners +9.67%, Gold Miners +8.98%, Home Construction +7.26%, Medical +6.73%, Airlines +6.66%, Solar +5.76%, Retail +5.51%, China Internet +4.42%, Social Media +4.14%, Real Estate +3.27% on Today). Recorded: a daily breadth + theme view, as its own tab on the dashboard, beside the longer-term views and his alerts.

> "i didn't see 1min orb high in APPN, how did it enter?" then "i don't see it, i see first min bar high 56.28" then, to "keep the official bars, or count odd lots as your chart does?": "keep it for now" (2026-11-05)

Recorded: APPN 2026-11-05's first 1-minute bar — his chart shows a high of $56.28; the official consolidated bars (Apollo's Alpaca SIP feed, Yahoo) show $56.00, because the only $56.28 prints in 09:30:00-09:31:00 were three ODD-LOT trades (5, 9, 10 shares, condition 'I', 09:30:00.086-.589), which by tape rules do not set a bar's high or low (Alpaca trades read, 612 trades in the minute). The buy stop at $56.00 triggered at 09:31:42 on a round-lot print and filled $56.28. HIS RULING: the ORB high stays the official round-lot bar high ("keep it for now" — revisit on his word).

> "on your stop & buy point question, this should just be part of normal periodic review and we review trades to find areas to improve on in our setup and strategy which should be comprehensive and includes buy/stop/partial analysis." (2026-11-06, after the #482 cross-arm read: no bracket variant earns a live arm; era E 'disappoints' on 5 trades)

Recorded: no separate "re-open geometry?" decision. Buy point, stop, partials and exits are reviewed together in ONE periodic, comprehensive trade review (PLAN #720) that looks for improvement areas in the setup and the strategy; the per-mechanism gated reviews feed it. #482 closes on its own DONE-WHEN.

> "Go with rec, track what we miss" (2026-11-06, to breakout v1 stage 2's two paper-slot questions: when all 5 slots are full and a better-ranked name breaks out, keep the resting buy or cancel it to seat the better name — rec: keep it (hold-only); and should a name the full book turns away wait for a slot the same session instead of being dropped for the day — rec: wait)

Recorded: hold-only, and the overflow waits for a slot the same session; plus a record of every list name that broke out but never got a slot, read for outcomes in the monthly trade review (#720).

> His grades on the first breakout-list sheet (2026-11-07, `scripts/probes/_717_grading_sheet_1107/breakout_sheet_1106.png` — 12 names from Fri 11-06's breakout v1 list, 4 per rank band, chart ending on the list night, dashed line = the level; no ticker, rank or score shown): "A - good / B - looks extended / C - looks extended / D - good / E - okish / F - okish / G - depends how far it breaks out / H - ok / I - good / J - good / K - good / L - ok"

Recorded in `tests/fixtures/breakout_list_grades.py` (keyed on ticker + list night 2026-11-06): good = IAG (rank 145), PAYS (5), PAR (152), RSKD (41), PLSE (11); ok = APPN (14, "okish"), HAE (17, "okish"), FNKO (21), BHC (174); no = SIG (73) and VFC (134), both "looks extended"; conditional = PAY (30), "depends how far it breaks out". Detection labels only. Two reads to carry into the detector's review: "extended" names on the list (price already well above its base when the level is drawn), and a breakout's distance past the level as a condition.

> His verdicts on #594 sample 7 (2026-11-07, outcome-blind, `scripts/probes/_594_sample7_1107/sample7_blind.png` — the 2-year page, the gap day the last bar): "A - good / B - bad / c - bad / D - ok / E - good / F - good / G - choppy / H - good / L - good / J - bad / K - bad / L - ok"

Recorded in `tests/fixtures/must_not_trade_charts.py` (ruling date 2026-11-07, his words per name): GOOD_CHART = NX 2026-09-04 (A), MGNI 2026-08-06 (E), AMLX 2026-08-18 (F), MED 2026-08-04 (H), CODI 2026-08-11 (I); OKISH_CHART = SNOW 2026-09-03 (D, "ok"), BULL 2026-08-20 (L, "ok"); BAD_CHART = AFYA 2026-10-05 (B), PLAB 2026-08-26 (C), SAIC 2026-08-31 (G, "choppy"), KODK 2026-08-05 (J), BIRK 2026-08-13 (K). His first "L - good" sits between H and J and is read as card I. Our alert agreed on 7 of 12 (HIGH on AMLX, SNOW, BULL; below the bar on AFYA, PLAB, SAIC, BIRK); it disagreed on KODK (we alerted HIGH, he graded bad) and on four names we skipped that he graded good (NX, MGNI, MED, CODI).

> "Close it" (2026-11-07, to the #312 review finding: the chat assistant's market-agent tool can pass a free-text "/strategy <id> promote|demote|enable|disable" — or the plain-text "strategy <id> demote" form — so a chat message could move a strategy's rung, an eligible promote reaching LIVE; rec: close the chat route, keep his typed command and the Demote button)

Recorded: a strategy's phase or enabled state moves ONLY by his typed /strategy command or his tokenized Demote / No action button — never through the chat assistant relaying a request. Built with #312 (the next fix round, after round 2), with a test that drives the real chat dispatch and moves nothing.

> "Ok but let's put it for tmr" (2026-11-07, to the #312 final-review finding that the chat assistant can still send /resume, /partialnow, /timestop and /pause through its market-agent tool; rec: close resume, partial-sell and time-stop to the chat route, keep pause open as the safe direction)

Recorded: CLOSE /resume, /partialnow and /timestop to the chat route (his typed command only, the same origin gate as /strategy); KEEP /pause open to the chat. Built Sun 11-08 with #312's last fix round (the final review's lows + the EXPECT block), before #312's deploy.

> "This should probably go into the market breath dash then. The reason it doesn't work may be my portfolio has many different assets, eg I have a lot of exposure to previous metals miners and it was doing really well Jan to March this year while NASDAQ was correcting" (2026-11-07, after the hedge replay on his account: a standing Basso index hedge 2020-26 cost +81% → +43%, cut 2022's loss ~5 points; the Nasdaq explains about a third of his weekly moves)

Recorded: Basso's hedge-timing rule becomes a market-risk light on the Market Breadth tab (PLAN #721), a signal to slow new buys, not a hedge instruction. His explanation, checked against the data: Jan–Feb 2026 his account +7.9% / +7.2% while QQQ +1.2% / −2.3% (fits); March he fell −20.1% vs QQQ −5.0% (his own holdings, not the index). Follow-up offered (personal): measure each sleeve against its own index (miners vs a miners ETF, tech vs QQQ).

> "For the theme leaders, does it make sense to show bigger grouping? I see these mostly just that 3-5 stocks, hard to tell what's the real moving themes" then, to the rec (lead the Market Breadth tab with Apollo's 19 ecosystem groups, each stock counted once, themes as the drill-down; built Sun with #312's deploy): "Aligned" (2026-11-07)

Recorded: PLAN #722.

> "Breath looks good." (2026-11-07 evening, the Market Breadth tab on his phone after the first published snapshot) — #719 closed on it.

> "Yes, the improvement I'll ask is to make it more compact if possible for mobile" (2026-11-07 19:57 PT, with a phone screenshot of the two market warning lights: S&P ON since Oct 30, Nasdaq-100 ON since Oct 22) — #721 closed; the compact layout rides #722 (Sun 11-08).

> "By compact, it's typically better to have more info within same vertical space to reduce scrolling, so if both warning lights can be side by side that'll be better" (2026-11-07) — his rule for dashboard layout: density per screen over hiding detail; the two lights go side by side at phone width (#722 build).

> "ok" (2026-11-08, to the two phone-width mocks: Market Breadth — the two warning lights side by side + 19 group tiles with themes on tap; Positions — tile size = position $, one R, stop in % — with the recs: groups of 10+ stocks first, small groups after; the positions map fits one screen, small tiles show ticker, R and $ only) — #722 + the personal Positions build go ahead as mocked.

> "leave it" (2026-11-08, to whether /syncnow — the broker reconcile that places a missing stop or sells a position already past its stop, as the 16:05 / 21:00 ET jobs do daily — stays open to the chat assistant; rec: leave it open) — /syncnow stays open to every route.

> "Put the market breadth indicators above the theme groups" (2026-11-08, after the #722 page render) — done on the dashboard branch: lights, then the breadth card, then groups, then the theme tracker.

> "looks right" (2026-11-08, the Market Breadth groups on his phone) — #722 closed.

> "qq the market breadth page, are all data live? one use case is to look at it during market hours and see what the latest breadth looks like" then "Yes, market breath should be live" (2026-11-08) — PLAN #723.

> "Only today needs to be live" (2026-11-08) — #723 scope: only the Today view refreshes intraday; 1W / 1M / YTD stay on the last close.

> "Go" (2026-11-08, to the #723 week plan: design Mon, reference file Tue, intraday job Tue-Wed + deploy Wed 21:15 ET, page Thu, live check Fri)

> His grades on the second breakout-list sheet (2026-11-09, `scripts/probes/_717_grading_sheet_1109/breakout_sheet_1105.png` — 12 names from Thu 11-05's list, 4 per rank band, names graded before excluded): "A good / B good / C good / D already gapped up / E - no / F ok / G no / H ok / I ok / J no / K looked extended / L ok"

Recorded in `tests/fixtures/breakout_list_grades.py` (list night 2026-11-05): good = EVH (rank 9), BILL (31), AMPH (97); ok = OSCR (23), CVLT (15), MANE (3), BLKB (13); no = ONT (146, "already gapped up"), CHTR (147), DUOL (145), PLNT (106), ASO (93, "looked extended"). Across both sheets (24 names) his "no" calls by rank band: top 20 — 0 of 8; 21-100 — 2 of 8; 101+ — 5 of 8 — the list's order leans the right way (24 charts, directional only).

> His verdicts on #594 sample 8 (2026-11-09, outcome-blind, `scripts/probes/_594_sample8_1109/sample8_blind.png`): "A no / B good / C good / D no / E good / F no / G no / H no / I good / J ok, maybe / K no / L no, worse of group"

Recorded in `tests/fixtures/must_not_trade_charts.py` (ruling date 2026-11-09): GOOD_CHART = ATRO 2026-08-12 (B), WPP 2026-08-06 (C), SITM 2026-08-06 (E), EFXT 2026-10-01 (I); OKISH_CHART = PICS 2026-10-05 (J, "ok, maybe"); BAD_CHART = FLR 2026-08-07 (A), CRK 2026-09-01 (D), YEXT 2026-09-01 (F), WOR 2026-09-23 (G), AMRC 2026-08-04 (H), VOYG 2026-08-04 (K), CNH 2026-08-03 (L, "worse of group"). Our alert agreed on 7 of 12 (HIGH on ATRO, SITM; below the bar on FLR, CRK, YEXT, WOR, CNH); it alerted AMRC and VOYG he graded no, and skipped WPP, EFXT, PICS he graded yes. The shelf-distance lead held a third time (0.714; RESULT 5).

> "I'm looking at app to see why it didn't alert few days so, it score lower the 65 but /why doesn't tell me anything on the score" → "Revenue growth was 53% last quarter" → "what's milestone" → "leave app for now" (2026-11-09)

Recorded: APP 2026-11-05 (gap ~33% on a Q3 beat, revenue +55% vs +53% the quarter before, raised guidance) scored 52.5 < 65 because the earnings rubric graded the catalyst routine (composite 20.6 < 22: revenue 3/5 — 50%+ growth needs +5 points of acceleration for a 4; margins 2; beat-vs-estimates no data; guidance 3; milestone 0). By design, not a bug; as strong it would have scored 65 / 71.2. His call deferred ("leave app for now"): not added to the real-EP list, no rubric proposal. Evidence: `scripts/probes/_why_app_1109/` (INVESTIGATION.md, q.out-q4.out). The /why wrong-day bug fixed on branch why-date-fix (rides Wednesday's deploy).

> "the 5 stocks you listed don't look like breakouts at all" → "e.g. abcl, where's the higher low, where's the surfing moving avg? if anything, it's still flagging at best, no higher lowers, etc." → "oust is worse, just chopping around, no pattern at all" (2026-11-10, ~07:10 PT, on breakout v1's first paper session — the five names holding the paper slots: MRNA, SPCE, ABCL, OUST, NVAX)

Recorded in `tests/fixtures/breakout_list_grades.py` (list night 2026-11-09, sheet `scripts/probes/_717_723_verify_1110/breakout_live_1110.png`): all five "no". Bars back his read: ABCL's swing lows fall 11.89 → 11.69 → 11.08 → 11.05 → 10.76 with both the 10- and 21-day EMAs falling; OUST fell 39 → 27, chopped, then popped back to 38.57; NVAX and SPCE make lower lows under a falling 21-day; MRNA rides its averages but ran 180 → 269 (extended, the 11-06 "looks extended" class). His two criteria the v1 list does NOT test: HIGHER LOWS inside the base, and price SURFING a RISING short moving average (10/21-day). The list's only average checks are close ≥ 0.63 daily ranges below the 21-day EMA and close above the 50-day.

## 2026-11-10 — dashboard: theme tiles and theme detail (his phone screenshots)
> "On Market Breadth, I want to expand the tiles for the themes. Can we also just list the member stocks symbols? We don't have to list everything if there's too many stocks, but at least whatever fits in one additional line."
> "When I click into the theme detail, there is better use of space. For example, the key stats are vertical consecutively, they can be side by side. And also there is a bit of scrolling needed to get to the member stocks, maybe we should put the member stocks at the very top."

Built same day on portfolio-app2 branch `dash-themes-1110` (`2e6dafa`): one clipped line of member symbols under each theme in an open group tile; the theme detail's stage / rank / RS / above-20-SMA in one row and the members first.

## 2026-11-11 — breakout shape: Qullamaggie's higher lows come first (#717 contrast sheet)
> "I can adjust my ratings, on second look the charts on first line can be interpreted as not making higher lows, what's fine, stick with qullamaggie first. On ABCL, i drew lines on the chart, it's clearly not making higher lows."

Sheet `scripts/probes/_717_shape_gates_1111/contrast_sheet.png` (top: RSKD, FNKO, MANE, CVLT, IAG — his good/ok that the higher-lows / rising-average rules rejected; bottom: ABCL, NVAX, SIG — his no that passed). His drawing `scripts/probes/_717_shape_gates_1111/his_lines_abcl_nvax_1111.png`: ABCL boxed in a DOWN-sloping channel from its high (lower highs and lower lows — a flag at best, not higher lows); NVAX a rising line under its last few lows after a spike and collapse. Recorded: the five top-row names regraded `no` in `tests/fixtures/breakout_list_grades.py`. Rule taken: Qullamaggie's breakout rules (higher lows inside the base) win over his earlier looser grades; a base drifting down in a channel is not a breakout setup.

## 2026-11-11 — his grades on the #717 would-buy sheet (amendment 2, list night 11-10)
> "A - maybe / B - maybe, a few more tight days / C - ok / D - a few more tight days / E - ok / F - no / G - no / H - few more tight days / I - no / J - no / K - no, needs more time / L - no"

Sheet `scripts/probes/_717_shape_gates_1111/bought_sheet.png` (key beside it): A PLSE, B BLKB, C CVLT, D VEEV, E EVH, F DOCS, G CTSH, H NCNO, I AMPL, J AMLX, K APPN, L BLLN. 2 of 12 ok (DoD (3) bar 80%: FAIL). Four of the twelve are "not yet — a few more tight days": the list fires before the base has tightened. Recorded in `tests/fixtures/breakout_list_grades.py` (maybe / few more tight days = `conditional`). The main loop's own first pass (A, D, I, K good; E, L no) disagreed with him on 6 of 12 — his eye is the label, not mine.

## 2026-11-11 — the 21 missed high-confidence Qullamaggie buys
> "these are qullamaggie buys, they all look good"

Sheet `scripts/probes/_717_qm_confidence_1111/sheet_high_missed.png` (key beside it): all 21 (20 distinct; PBR shown twice) = yes. Rule taken: Qullamaggie's own buys are ground truth — they are not graded by him; a rule must keep them. They are now the must-keep set for the initial rules (with the other 63 High-tier buys).

## 2026-11-11 — #717 rebuilt on Qullamaggie's buys (his rulings, verbatim)
> "why are we not mapping to all of qullamaggie trades?"
> "rate each buy with how confident we know it's a breakout and where the buy point is, then let's first focus on the high confidence ones to craft initial rules, then expand as needed"
> "I'll say it again, we are trying to buy like qullamaggie, stop with all the random tangents, buy his setups period"
> "Apt, is there a lower range break out he's buying" → "Fix it" (the wick rule: a 5-day high set by a day closing in its lower half is replaced by the high of the sessions after it — APT 2020-02-21 bought through ~5.40, not the 5.98 spike)
> "we need to look at the moment he buys not after the fact" → "drop it" (volume no longer a buy condition: at the minute his buys crossed the level, 1 in 3 ran under a 1.2x pace, incl. DOYU 0.38, MDB 0.60, JMIA 0.86, NVDA 1.00 — `scripts/probes/_717_qm_confidence_1111/15_pace_at_cross.out`)

Taken: the target for breakout v1 is Qullamaggie's own stream-dated buys (757); his grades of our list charts are a report column. Wired on main `7b646781` (pending his sign-off before paper): 566 listed / 465 fired / 26 of 26 big winners (daily-bar proxy).

## 2026-11-12 — breakout: Qullamaggie's daily-range minimum
> "qullamaggie always say don't trade low ADR stocks, i think he uses 4-5 as minimum" → (4% shown with its table) "aligned"

Taken: breakout v1's daily-range floor ADR20 >= 4% (was 2.1% since 11-02). Era A replay (`scripts/probes/_717_precision_1112/03_adr_floor.out`): breakouts a day 213 -> 68, all 26 big winners kept; Qullamaggie's buys under 4% are mostly undated panel sightings, funds and large caps. Deployed 2026-11-12 12:01 ET (`0210a5f0`), paper OFF.

## 2026-11-13 — his grades on the learned ranking's picks (#717, 2021-22, none a Qullamaggie buy)
> "A looks ok, caveat is the run up (post huge EP day) then quickly giving it all back, not much time to build range after that volatility / B no pull back or basing , I don't see a setup / C don't see setup, it's in a large base / D looks ok / E looks ok / F no setup, gapped down and moved back into base/range, no breakout / G choppy, very large bars (red), no tightness / H random stock, nothing in it, no setup at all, large ranges, no run up / I looks ok / J nothing at all, downtrend, gap down, large bars, no setup at all / K random, still in large range, no building higher lows, poor / L maybe ok but not great, where's the runup and tightness"

Sheet `scripts/probes/_717_pick_model_1113/sheet_model_picks.png`: A ATYR, B X, C ZIM, D TELL, E CAR, F LCID, G SWAV, H FLGT, I VUZI, J F, K MVIS, L FUTU. 4 ok + 1 maybe of 12. His recurring reasons for no: no recent run-up; no pullback/base, or still inside a large base/range; no tightness / very large bars; a gap down back into the range; downtrend; no higher lows. Recorded in `tests/fixtures/breakout_list_grades.py` `MODEL_PICK_GRADES`.

## 2026-11-13 — second sheet of learned-ranking picks (#717, 2021-22, none a Qullamaggie buy)
> "A looks good / B no, choppy, volatile, large range and still within that range, gappy / C looks decent except 50ma is above and curling down / D no / E ok but don't really see higher lows / F no / G no / H no, why is it so tight, looks suspicious / I No / J ok / K no / L no, downtrend, lower lows"

Sheet `scripts/probes/_717_pick_model_1113/sheet_template_picks.png`: A MRNA, B DVAX, C CLR, D DQ, E ATOS, F HAPN, G TIGR, H OCGN, I AFRM, J APHA, K BEAM, L DOCN. 3 ok/good + 1 conditional of 12. New reasons: a 50-day average above price and curling down; suspiciously tight (OCGN); downtrend with lower lows. Likeness to Qullamaggie's average shape (key): his ok charts at the 46th/100th/93rd percentile, his no charts mostly lower (median ~47th).

## 2026-11-13 — the 4% floor's cost on Qullamaggie's high-confidence buys
> "keep for now unless there's evidence that it degrades performand or drop key stock/big winners"

Context: the 4% floor drops 22 of the 84 high-confidence buys (PBR, ALB, AMD, ABNB, NUE, DHT, AVLR, SLV …), all 26 big winners kept. Re-open only on evidence it hurts results or drops big winners.

## 2026-11-14 — third sheet: the picks after the one surviving check (#717, era A, none a Qullamaggie buy)
> "A ok / B no, choppy, looks like in downtrend, recent up move made lower high / C maybe / D no, large choppy range, where's the tightness and building higher lows? / E no, no tightness just chop / F ok / G maybe, but looks like needs to build sideways tight more days / H ok / I no, just downtrend, where's breakout? / J no / K ok / L maybe"

Sheet `scripts/probes/_717_reasons_1114/sheet_stack_dollar_volume_picks.png` (check: out when more than 3% under a falling 50-day; ranked by dollar volume): A CRWD, B THC, C NVTA, D CDE, E TWTR, F TTD, G AZUL, H ADMS, I REN, J RIOT, K WDC, L W. 4 ok + 3 maybe of 12 (bar for paper: 8 good/ok). His reasons for no, again: choppy wide range with no tightness; downtrend / a lower high on the recent up move; no higher lows; no breakout. "Maybe" = needs more sideways tight days. Recorded in `tests/fixtures/breakout_list_grades.py` (`MODEL_PICK_GRADES`, `_MODEL_1114`).

## 2026-11-14 — side by side: his rejects vs Qullamaggie big winners the matching check drops (#717)
Sheet `scripts/probes/_717_pairs_1114/pairs.png` (TWTR vs JMIA; THC vs APT; REN vs BE). Asked whether the difference is the 50-day line's direction and the run-up before the base: *"except for TWTR, the other two now looks ok"* — THC and REN are rejects for the long decline under a falling 50-day (APT and BE sit above a rising one after a big run-up). On TWTR vs JMIA (both last 10 days span ~4 daily ranges): > "TWTR has these wide lose bars, large up and large down, it's not tightening". The distinction is the BAR SIZE and its contraction, not the 10-day box.

## 2026-11-14 — fourth sheet: 1d + the 50-day falling over 10 sessions with a negative 6-month return (#717, era A, none a Qullamaggie buy)
> "A - still no, this is just so wide and lose, chopping wide up and down, this is a def no / B ok / C ok but looks to have broken avbove range already, maybe a bit late / D no no no, super choppy, huge wide ranges, def no / E maybe but if so, late / F ok, but maybe needs to tighten up more / G no huge wide ranges / H maybe but not really build tight higher lows if 50/50 at best / I a bit late, if not, needs to build tight a few days / J ok / K ok / L late, looks broken out already"

Sheet `scripts/probes/_717_context_1114/sheet_context_a2_dollar_volume_picks.png`: A TDOC, B OKTA, C PS, D MELI, E GBT, F MDCO, G RRC, H COUP, I WPX, J CHWY, K ZS, L PINS. 3 ok + 4 conditional of 12 (bar 8). No downtrends left; the rejects are now (1) WIDE LOOSE BARS / chop (A, D, G) and (2) LATE — already broken out above the range (C, E, I, L). Recorded in `MODEL_PICK_GRADES` (`_MODEL_1114B`).

## 2026-11-14 — his read of the Qullamaggie buys that measured as wide and loose as his def-no charts (#717)
Sheet `scripts/probes/_717_wideloose_1114/sheet_qm_wide_loose.png`. His verdict: **"None of these look like the def no i said"**. Per chart:
> "AMC it's tighten after huge run up / W tighten over days after large drop over weeks and run up then tigthen / APT range is getter smaller, lower highs and higher or same lows, like a triagle flag / PENN huge gap down over days then rebound, not wide lose range up and down / (skipped a few that looked fine) / MRNA - may look choppy at first but it's building higher lows, range is shrinking and tigthening / NVAX range is tightening instead of widening after initial up and down move / VIR this one i'm not sure about / LAC this one i'm not sure about, he may have bought earlier possibly?"

The rule this states: a wide range is NOT the defect. The defect is a range that does NOT CONTRACT — wide, erratic up-and-down that stays wide or widens. Qullamaggie's buys show the range SHRINKING into the buy (lower highs with higher or equal lows — a triangle/flag; higher lows; tightening over days after the big move). Earlier (2026-11-14): chop = "wide range, chopping up and down erratically", "wide lose bars ... not tightening".

Follow-up, same day: > "of the def no, MELI is the worse IMO" — MELI 2018-09-17 is the anchor example of the defect.

## 2026-11-14 — his markups: MELI / TDOC (def no) vs FIRY / BLDP (Qullamaggie buys) (#717)
> "FIRY looks nothing like MELI. Look at my mark ups, his buys looks great with higher lows, MELI has nothing, I don't get how rules can say they are similar when they look nohting alike."

Chart with his drawn lines: `docs/methodology/charts/2026-11-14_markup_meli_firy_tdoc_bldp.png` (on `scripts/probes/_717_pairs_1114/pairs_v3_blockers.png`). What he drew:
- MELI: two FLAT parallel lines — a wide horizontal box, top and bottom both flat; nothing converging, no higher lows.
- TDOC: flat top, a lower line that SLOPES DOWN — the lows are falling.
- FIRY: lower highs AND higher lows — converging lines (a triangle), the range narrowing into the buy.
- BLDP: flat top at the buy level, lows RISING steeply to it — an ascending triangle.
The rule he draws: the base's LOWS must be rising (the lower line slopes up) and the lines converge into the buy level; a wide base whose lower line is flat or falling is the defect. Swing SIZE alone cannot tell these apart — the lines' direction does.

## 2026-11-14 — the Qullamaggie buys the lower-line check drops, and the fifth sheet (#717)
On `scripts/probes/_717_lowline_1114/sheet_qm_flagged.png` (Qullamaggie buys the check would drop): > "QS - maybe buy point is wrong / BNTX not good, don't think he bought on this day (possible some of our buy days are wrong) / rest looks sus as well, we may have wrong buy time/date so might be fine if we skip these on those particular days". Read: none looks like a real setup on the recorded day — the dropped rows are likely mis-dated buys, so skipping them on those days is acceptable.

Fifth sheet `scripts/probes/_717_lowline_1114/sheet_lowline_picks.png` (1d + A2(10) + lower line; dollar-volume top 5): > "A looks ok but seems extended / B ok / C ok / D ok / E ok / F ok / G no, erratic, huge wide moves without enough time to tighten / H ok / I ok / J ok, might be extended / K ok / L looks extended". A WPM, B AU, C AKRX, D RETA, E CVNA, F XYZ(SQ), G NEM, H FOUR, I ONCE, J TAL, K CIG, L TRXC. **9 ok (+ A ok-but-extended) of 12 — first sheet over the paper bar of 8.** Remaining defects: one erratic chart (NEM) and EXTENDED (A, J, L).

## 2026-11-14 — SIGNED: the #717 rule changes (build today)
On the sign-off table (rows: 1 skip >3% under a falling 50-day; 2 skip when the 50-day fell over 10 sessions AND the 6-month return is negative; 3 skip a wide re-widening base whose 30-session lower line is flat or falling; 4 slots ranked by dollar volume, unchanged; 5 slots taken only on an actual break, not resting buys on the top 5 at 09:35): > "ok, let's build it today". Paper stays OFF until his "paper on". **CORRECTION (2026-11-14, same day) to row 4:** "slots ranked by dollar volume, unchanged" was WRONG as a description of the live system — the live slots were ranked by the ORDER SCORE (the 6-month run-up and the last-10-close spread), never by dollar volume; dollar volume was only a research ranking. His quote is unchanged; the row was our wording. Since his later word the same day ("pick model, let's continue to eval and keep all the old models we have as backup") the order is the pick model, the order score and dollar volume kept as stored backups — `docs/setups/consolidation_breakout.md`, change log 2026-11-14.

## 2026-11-14 — ranking sheets: live order score vs pick model vs dollar volume (#717)
Sheets `scripts/probes/_717_rank2_1114/sheet_rank_{1,2,3}.png` (list nights 2021-01-15, 2021-06-02, 2021-09-03; rows = live order score / pick model / dollar volume, top 5 each). His words: > "Live ranking isn't bad, most charts look good, XOG looks off, maybe buy out. dac looks extended, clov doesn't look ready. Pick looks good too". Live row reads: XOG (sheet 2) off; DAC (sheet 3) extended; CLOV (sheet 3) not ready. Pick-model rows: good. Counts (`_717_rank2_1114/01_rank2.out`, Era A, after the three checks): Qullamaggie buys in the daily top 5, 2021-01..2022-03 — live 19, pick model 41, dollar volume 47.
⚠ Correction: row 4 of the 11-14 sign-off table said "slots ranked by dollar volume, unchanged"; the live slot order is the ORDER SCORE (6-month run-up + 10-day tightness, `breakout_v1_list.rank_rows`), not dollar volume. Disclosed to him the same day.

## 2026-11-14 — Qullamaggie buys the live ranking buries (#717)
Sheet `scripts/probes/_717_rank2_1114/sheet_missed_by_live.png` (12 of 50 buys the pick model ranks top 5 and the live order score 20th or lower). His words: > "SPCE doesn't look right, i bet he bought earlier, our dates may be off / NVAX same, i bet he bought earlier juding the chart, there's a setup a week or so earlier / VIR i dont like this chart, maybe not a breakout buy / TSLA i konw this did well, maybe he broke some rules here". Reads: SPCE 2020-01-22 and NVAX 2020-06-29 likely mis-dated (an earlier setup); VIR 2021-12-15 maybe not a breakout buy; TSLA 2020-03-26 an exception to his rules. The other 8 (ZM, SRNE, PDD, FSLY, PTON, CAN, LAC, MP) passed without comment.

## 2026-11-14 — SIGNED: the pick model orders the breakout list (#717)
His words: > "pick model, let's continue to eval and keep all the old models we have as backup". Built: the pick model sets list_rank; order score and dollar volume computed and stored nightly as switchable backups (`mi_safeguard_state` breakout_v1_ranking). Paper stays OFF.

## 2026-11-14 — breakout setup grades A+ / A / B / C (#717)
His words: > "on ranking breakouts, do we keep a record of ranks? Idea, if we record whats an A+ setup, A, B, C, setup etc. we can go back to review if our ranking/rating is good, and I can review charts of A+ vs others to help refine as we gather breakouts each week". Agreed plan ("aligned"): grade by pick-model SCORE (not nightly position) with cutoffs from the research's Qullamaggie buy rates per score band, shown to him before live; a weekly A+ vs B/C chart sheet for his eye. Cutoffs + a sample sheet Sun 11-15 with the #594 sheet.

## 2026-11-15 — #594 sample 9 grades (outcome-blind)
Sheet `scripts/probes/_594_sample9_1115/sample9_blind.png` (12 random gap days, seed 1115). His words: > "A good / B ok / C ok / D ok / E 50/50 / F no, gapped into it's choppy range still / G no / H maybe / I ok / J maybe / K no / L no". Key: A TVTX 08-05, B SMWB 08-12, C CRWV 08-12, D UMAC 08-14, E ACN 10-01, F SWIM 08-05, G INTR 10-05, H ANF 08-26, I WOLF 10-08, J CART 08-07, K SGMT 09-30, L TATT 08-05. Filed in `tests/fixtures/must_not_trade_charts.py` (good GOOD, ok OKISH, no BAD; E/H/J undecided, not filed). New reason: F "gapped into its choppy range" — a gap that lands inside old chop is not a breakout from it.

## 2026-11-15 — breakout grades sample read (#717)
Sheet `scripts/probes/_717_grades_1115/sheet_grades.png` (6 random A+ vs 6 random C, 2021-01..2022-03). His words: > "grades look good except BNGO looks somewhat extended". Read as approval of the grades (cutoffs in `scripts/probes/_717_grades_1115/cutoffs.json`: A+ ≥ -3.4942, A ≥ -4.1845, B ≥ -4.8715 log-odds). BNGO (A+) flagged extended — the extended-pick checks measured 11-14 all dropped 5–29% of Qullamaggie's buys, so it stays an eye note, not a rule.

## 2026-11-17 — breakout paper buy read: ANDG is not ok (#717)

His words on the first paper buys' chart sheet (`scripts/probes/_717_paper_1117/buys_1117.png`): *"Andg doesn't look ok, large red bar the day before, breaking the tightness."*
- The bar: Fri 11-13 opened 62.82 (gap down from 65.42), range 8.9% of close, closed 60.06 (-8.2%) on 1.03M shares (about 1.7x the prior week). The base before it had traded 64-68 for two weeks on 2.6-4.2% ranges. Mon 11-16 bounced to 62.85.
- The buy level the list used, 63.87, is the HIGH of that red bar, not the base's top (about 66.9-68.4). Bought 11-17 09:38 at 64.32, stopped at 62.18 (-$550).
- Lesson as a label: a big down bar inside the base breaks the tightness; the name is not a breakout set-up until it re-tightens. A labelled NO for the breakout detector; no rule change made on one example.
- His refinement, same thread: *"If it rebuilds tightness after that, maybe ok, but need a few days."* So the big red bar resets the clock: the base qualifies again only after a few tight days AFTER that bar (ANDG had one bounce day, 11-16, then bought 11-17).

## 2026-11-17 — breakout paper buy read: PPC is not ok (#717)

His words on the same sheet: *"Ppc looks choppy, I don't like it."*
- The daily chart: no run-up before the base; a wide, overlapping range around 26-33 for months with big bars both ways; bought 11-17 10:50 at 29.35 (level 29.13, stop 28.45).
- A labelled NO: choppy price action is not a consolidation after a run-up. Same family lesson as his structure rule (a runup plus a flat, holding base is the gate). No rule change on one example.

## 2026-11-17 — Family A push: FNGD is not a set up (a leveraged ETF)

His words on the 11-17 Family A push (Confirm fire FNGD, buy 35.09, stop 29.36): *"Fngd is a levered etf"*. FNGD is the −3× inverse FANG+ ETN. Applied as a display rule: the push and `/anticipation` show only names breakout v1's universe admits (stocks, single-asset funds per his 10-29 ruling); the shadow still records every fire. Replay of 60 days of fires: 5 dropped (FNGD, MSFL, MSFU, MUU, AIS — all funds), no stock lost.

## 2026-11-21 — Bear market: momentum strategies are expected not to work

His words (Sat 11-21, Apollo session chat): *"We are in bear market and I expect momentum strategies to not work during the period fyi"*
- A standing frame, not a rule change: returns from this period are read against the regime; a losing stretch in a bear market does not by itself mean a setup is broken. Mechanics defects (fills, stops, exits) are still judged on their own.

## 2026-11-21 — Shelf distance on EPs: use as a lean, keep testing chart readings

His words (Sat 11-21, Apollo session chat), after the 2017-2024 test (EPs nearest their shelf became big winners 12.9% vs 9.6%, 1.36x, real but under the 1.5x bar; Qullamaggie's EP buys sat near the shelf but did not clearly beat same-day alternatives): asked *"So rec is to add as tie breaker?"*, then *"Aligned, but we should keep testing this idea or other chart readings"*
- The shelf distance is recorded beside the live slot ranking (records only) so we can see how often it would change which trade gets a slot; acting use still needs his sign-off. The chart-reading program (#594) stays open: more samples and other chart features.

## 2026-11-21 — Qullamaggie: review thousands of charts to find edge

His words (Sat 11-21, Apollo session chat, right after the shelf-distance ruling): *"Qullamaggie suggests to review 1000s of charts to find edge"*
- Method note: edge is found by looking at very many charts (especially the big winners), not by a few hand samples. Applies to the chart-reading program (#594): scale the read from 12-chart samples to the full history of EP events.

## 2026-11-21 — Qullamaggie's EP entries: 1, 5 and 30-minute opening-range highs, varied

His words (Sat 11-21, Apollo session chat): *"I know qullamaggie uses 1, 5, 30 min orb high entries, don't know exactly how but he varies"*
- Method note: Qullamaggie buys EPs on the break of the opening-range high, using a 1-, 5- or 30-minute range, and varies which; the rule for choosing is unknown. Apollo's live EP entry is the 1-minute ORB high; a 5-minute shadow lane and hourly arms are recorded (#482, magna53_ep.md). Which range to use is an entry question for the periodic trade review (#720 cadence), not a one-off change.

## 2026-11-21 — EP winner gallery: failures sit in downtrends; volatility is a feature, not a flaw

His read of EP winner gallery A sheet 1 (12 monsters, 2016-2020) and its paired failures (Sat 11-21, Apollo session chat):
> "on failures, several are on clear downtrends, even EP gap didn't make much difference to break it.
> ACB clear downtrend, weak
> GE, downtrend, EP didn't break out of it, still under 200d
> CRC ugly downtrend
> on contrary, TLRY broke out of downtrend, move above 200d, then 200d turned up and turned into uptrend
> same with NVAX downtrend started basing the flipped up above all moving avg"

His ruling on volatility, same message:
> "on your point about more volatile stocks have more +50%, that is not a negative catch, qullamaggie suggests looking at higher ADR stocks precisely because it can lead to bigger moves. Purpose is to make money, %50 is same regardless of stocks volalitity, we shouldn't penalize high ADR stocks for it, in fact we may want to look for it provided risk adjusted it makes sense and we can place stop adequently."

- Chart read: an EP that gaps but stays inside a downtrend (under the 200-day average) tends to fail; one that breaks the downtrend, gets above the 200-day (then the 200-day turns up), or bases and flips above all its moving averages tends to win.
- Volatility: a high daily range (ADR) is a reason to LOOK at a stock (Qullamaggie), not a confound to discount. The test is whether it makes money risk-adjusted — with a stop that can be placed sensibly.

## 2026-11-21 — An EP that only works after the gap day is not a catchable EP

His words (Sat 11-21, Apollo session chat), on TLRY 2020-11-05 looking like a failure at the open and only reclaiming the 200-day later: *"hit rate is low so we may miss some, if on EP day it doesn't look good and later it works, that may just mean it's not a catchable EP"*
- Gap-day reads judge the chart as it stands at the open; a name that only turns good after the gap is accepted as a miss, not a reason to add a later-day read.
- His follow-up, same exchange: *"unless there's some subtlety we missed, this is where the ongoing chart reading comes into play"* — the #594 chart samples are where a gap-day subtlety the coded reads miss (a TLRY-like name that WAS readable at the open) gets found.

## 2026-11-22 — Qullamaggie's partial is time-based: 1/3 after 3-5 days, in profit
- His words (11-22, on the exit grid): *"qullamaggie sells 1/3 at profit 3-5days after buying to lock in something, so vary based on timeframe as well"*
- Read: Qullamaggie's first sale is set by TIME, not by a price multiple — a third sold 3 to 5 days after the buy when the trade shows a profit, to lock something in. Apollo's live partial is price-based (1/3 at +8R).
- Action: added as its own arm to the #594 exit test (`docs/analysis/ep_winner_study_prereg_2026-11-21.md` §14.1), registered before any cell is read. Any change to the live exit stays his call (THE LINE).

## 2026-11-22 — Sell an EP that is stuck in a range, to free the slot
- His words (11-22, on the exit grid): *"also, what if stock is stuck in range after EP, test selling out to free up slot if stock is not moving"*
- Read: a time stop for dead money — if the stock has not moved within some days of the EP buy, sell the whole position so the slot can take a new trade. Apollo has no such rule live (exits are the stop, the +8R third and the trail).
- Action: added as its own arm to the #594 exit test (§14.2 of `docs/analysis/ep_winner_study_prereg_2026-11-21.md`), registered before any cell is read. Any change to the live exit stays his call (THE LINE).
- 2026-11-22 follow-up, his words: *"Do we have dead money rule live? That's one we should eventually add regardless"* — no live rule exists for EP (the 9M Day-2 time stop is retired and only alerted). Ruling: add one eventually; the §14.2 test sets its numbers. Filed on #594.

## 2026-11-22 — Market liquidity alongside market breadth (new research ask)
- His words (11-22): *"I've been looking to add market liquidity along with market breath but don't have a sure fire way to look at it. Inspired by this x post, I want to explore adding liquidity indicator. The author, matt, looks at JNK amongst other things, ideas is if junk bonds trends down, it indicates lowering liquidity. There's a thousand other things to look at, bonds, interest rate, yields comparison, Fed action, market dynamics, etc, so this needs full research"*
- Read: a liquidity read to sit beside the live breadth read (Market Strength Map project). Seed idea from an X post by "Matt": junk bonds (JNK) trending down = liquidity draining. Wide field — bonds, rates, yield comparisons, Fed action, market dynamics. Needs full research before any build. The post (screenshot shared 11-22, `docs/methodology/shared_images/2026-11-22_caruso_liquidity_post.png`) is by Matt Caruso, CFA, CMT, transcribed: *"Everyone continues to look shocked that AI names are falling, as most of the arguments behind this drop have largely been around since the start of the April bull market. The reality is that this is actually a money problem, and monetary conditions have changed substantially in recent weeks. So every analyst talking about P/E, forward guidance, AI growth, token prices, RPO, etc., is missing the plot. The most important people to watch now aren't Sam Altman or Dario Amodei. The focus should be on Kevin Warsh and the Federal Reserve. Their pivot is what will mark a bottom. Until then, markets remain under severe pressure, and anyone who doesn't recognize this fundamentally misunderstands the market's true drivers right now."* Follow-up: *"And companies have been vocal about it themselves, only everyone largely ignored it. @Crowded_Mkt_Rpt and I spoke about this continuously over the past couple of months [youtu.be/fdH9aFki8_U] … It is always critical to know what the market's key driver is, and markets have been forced to look past forward promises and respect current monetary conditions."* Linked video: "Is the Stock Market Heading for a Liquidity Crisis?" (Markets Unscripted, 'The money is running out'). The JNK detail is from his description, not this screenshot.
- Action: research card set launched 11-22 (`docs/analysis/market_liquidity_research_2026-11-22.md`). Breadth/regime are display and context, not money — but anything that later gates entries or sizing is THE LINE.
- 2026-11-22 follow-up, his words: *"Liquidity is not just for EP, it's indicator I want to see along with market breadth for me own use as well. On JNK, I see Caruso look at it vs 20d as well, and it's trend. Another indicator I've seen is gold/silver ratio, rising is tighter monetary condition, dropping opposite"*
  - Read: (1) the liquidity read is a DISPLAY for his own market read beside breadth, not only an EP filter — it ships as a view regardless of the EP test; (2) JNK is read vs its 20-day average as well as its trend (Caruso); (3) gold/silver ratio: rising = tighter monetary conditions, falling = easier.
- 2026-11-22 follow-up after the composite result, his words: *"The turning points and trends is also important"* — Read: the panel must show when each indicator TURNS and the direction it is trending (not only today's state), and the test should ask whether TURNS in liquidity mark turns in the market (Caruso: the Fed pivot marks the bottom) — run 2 judged states, not turns.

## 2026-11-22 — EP score grades A/B/C/D, and the calibration loop
- His words: *"Is there, or is it a good idea to break down our EP score into more granular grades? … ABCD … So then we can both use it as a tiebreaker and also have more granular evaluation of how we score EPs. And also when we do reviews, we can see how each bucket performs."* Then: *"I like the idea, but I don't want to overcomplicate it. … if we can simplify it, the better. Or if we have, you know, an easy way to map these simply … A may not be the best performing. We can do reviews. … if the finer buckets have some signal, like let's just say C is consistently the highest score, and there may be something in C to look into and adjust their score, so then the characteristics in C get bumped up and those C turn into A, and vice versa. If something in A that makes them low performing, we can bump those down, and then over time we get to the point where A is in fact, or whatever the highest score is in fact the best EP."*
- Read: a simple letter grade mapped straight from the 0-100 score; reviews track each grade's results; when a lower grade outperforms, find what its EPs share and re-weight the score so they grade higher (and the reverse), until A really is the best — a standing calibration loop. Tiebreaker use waits until a grade shows a real difference.
- 2026-11-22 follow-up, his words: *"i believe caruso and cmr has been talking about liquidity for a few months, as early as July, any indication of that? We shoulddn't expect 100% signal, but more of a warning, when liquidity drains, use caution"* — Read: the liquidity read is a WARNING, not a timing signal; imperfection is expected. (The composite read Draining 2026-07-24 → 09-11 and again from 10-26 — `scripts/probes/_liquidity_1122/current_read_2026-11-22.txt`.)

## 2026-11-25 — VOR is a wide flat range; Qullamaggie's better no-base buys tighten going in
- His words (11-25, on breakout v1's VOR paper buy): *"just saw stopped VOR in paper, looked at chart and don't see anything or breakouts, random"*, then *"the chart looks random to me, i don't see any pattern, any breakouts, there's no pattern"*.
- His words on the sheet of VOR beside the 6 Qullamaggie big winners our base detector also found no base on (marked-up image `docs/methodology/shared_images/2026-11-25_vor_vs_qm_no_base_markup.png`): *"I agree, many of these charts are messy, i've marked it up, SKLZ, QS and maybe OSTK have some higher low / tightness going into it so perhaps they are better. VOR is just a wide flat range."*
- His markup: VOR — a flat box, top ~$21.2, bottom ~$17.2, no tightening. SKLZ 2021-01-05 — a rising lower line (higher lows) under a falling upper line: a converging coil into the buy. QS 2021-10-29 — a falling upper line over a flat lower line: lower highs tightening into the buy. OSTK 2021-01-22 ("maybe") — a rising lower line (higher lows) into the buy. APT, MDB, JMIA — no marks.
- Read: what separates a buyable chart from VOR is CONTRACTION going in (higher lows and/or lower highs narrowing toward the buy), not the presence of a flat range. A wide flat range with no tightening is not the setup. Higher lows was a list gate removed 2026-11-02 (his CODX / PENN); this note is about tightness INTO the buy, not a blanket higher-lows rule.
- Action: labelled examples for #717 (buy his setups); scored with the base-detector work Sat 11-28. Any list-rule change still comes to him.
- 2026-11-25 follow-up after the contraction gate read NULL, his words: *"I lean on the narrow list, but keep qullamaggie original (our interpretation) filter intact so we can keep comparing. My guess is that during 2020-2021, he may have loosened threshold to buy due to the COVID crash and recovery, I'm not sure"*
  - Read: build a NARROW list (the tightening reading applied) to trade from, while the original list stays computed unchanged as the comparison arm.
  - His COVID guess, checked the same day ($0, `scripts/probes/_contraction_1125/02_by_era.out`): NOT supported — Qullamaggie's 2020-21 buys were as tight or tighter than 2017-19 / 2022-23 (window 40: 78% tight in 2020-21 vs 61% / 72%); 220 of the 269 buys are 2020-21, so the other eras are thin.
  - His picks: (1) "Narrow trades, original tracked" — paper buys ONLY narrow-list names; the original list is computed unchanged and records what it would have bought (one paper book); (2) swings_shrink, window 40, tight if ratio <= 0.6 (unscored = pass). Built: branch `narrow-list-717`, SSoT `docs/setups/consolidation_breakout.md` change log 2026-11-25.

## 2026-11-25 — COT: line up the news BEFORE it lands, then judge it against expectation
- His words (after the code-vs-doc explanation; "Ok" = go on the stricter-rule test): *"What Shapiro does is watch for news failure, so ideally we'll have news lined up already, so setup or close setup should expand for news to watch for and what's expectation, once news is here, we assess vs expectation, bullish v bearish, and market action after it"*
- Read: the set-up / close-list cards expand to a NEWS WATCH — the scheduled events ahead for that market and the expectation (consensus; which outcome would favour the crowd). After the release: actual vs expectation -> bullish or bearish for the market (with or against the crowd), then the market's action after it (first reaction, the close) -> failure or not. This is Shapiro's sequence, and it is the doc's rule (news should favour the crowd, first reaction the crowd's way, close against) shown step by step.
- Action: built on the COT page + nightly export; the stricter-rule test runs on his trades. Alerts only; nothing trades.
- 2026-11-25 follow-up, his words: *"i'll continue to share CMR report so we can adjust our news accordingly if there are gaps, over time, I want our system to be self sufficient"*
  - Read: each new CMR issue he shares is also a NEWS-GAP check — every event Shapiro watched or traded on that our calendar / news watch did not line up (or read differently) is a gap to close. The goal is self-sufficiency: the system lines up the right news and reads it without the newsletter.

## 2026-11-25 — COT wording: state the news as bullish / bearish for the asset, not "with / against the crowd"
- His words (with a screenshot of the COT alerts log, SILVER LONG tile expanded): *"The cot alert wording I want changed, it keeps mentioning going against crowd, trades with crowd etc. should be changed to the specific fact instead. We can mention it's crowded long or short in setup, but the news should just be interpreted as bearish/bullish, e.g. PCE came in higher than expectation, bearish the asset with first move down. We don't need to keep mentioning the crowd everywhere"*
- Read: the crowd is named ONCE, in the set-up line (crowded long / crowded short). Everything after it is stated in the asset's own terms: the news fact (e.g. inflation hotter than forecast) = bullish / bearish <asset>; the first minute moved up / down; the asset closed up / down. Internal codes (WITH / AGAINST, verdict keys) stay; only the words change. No alert rule, score or verdict changes.
- Action: wording rewrite on the dashboard COT page (alert tiles + news-watch cards) and on the server text (Telegram COT alerts, the news-watch "watch for" sentence).

## 2026-11-26 — Breakouts out of a V-shaped rally tend to fail (his gallery-A read, breakout big-winner study)
- His words (after the first 3 pairs of winner gallery A): *"I can't immediately spot the difference, but one thing i noticed that should be checked if when buying breakout from a v-shaped rally, it's prone to failure, the reason maybe the sharp rally (after sharp drop) already used up the momentum, and it's time for the stock to consolidate if it were to move up again, i think i see more of these in the failure buckets, there's still some that worked, but mostly it didn't is what I sense. This is only one of the failure patterns I see, there may be others I can't spot"*
- Read: a breakout bought straight off a sharp drop-then-sharp-rally (a V, no consolidation before the level) has spent its momentum and is more likely to fail; the stock usually needs to consolidate first. Direction he states: V-into-breakout → FEWER big winners. One failure pattern among others he can't yet name.
- Action: coded as the study's gallery read #1 (§5.7), definition frozen before the check years are read; tested once on 2021-2024.
- 2026-11-26 follow-up, his words: *"another thing is that even if pattern is good, stock can still failure as there's no guarantees, the setup works over many trades with tight stop loss and letting big winners run, so it may be possible or even likely that the same pattern have winners and failures, but the strategy works if the pattern/setup gives us tight stop loss points and control downside and gives us enough big winners to make up for it"*
  - Read: judge a pattern by its RATE of big winners against a tight, controlled stop — never by whether it avoids failures. A good pattern will hold failures too; the edge is tight downside plus enough big winners. (Framing, not a gallery read — takes no slot; matches the study's big-winner-rate statistic and [[measure-the-tail-not-the-median]].)

## 2026-11-26 — Chart sample 11 (#594, outcome-blind): his worded reads
- His words: *"A - no, still chopping around in range"* (HRI 2026-10-27) and *"J - no, clear downtrend, gap didn't change anything"* (WEN 2026-10-28); the other ten were one-word grades (all 12 in `tests/fixtures/must_not_trade_charts.py`, session 2026-11-26).
- Read: a gap out of a stock still chopping inside its range, or one inside a clear downtrend, is not an EP setup — the gap has to change the chart's state, not just add one up-day.
## 2026-11-26 — Size by market phase: scale back now; maybe size up MORE in really strong uptrends (an idea, not a ruling)
- His words: *"we are in a market correction and near bear-market territory, so I expect momemtum strategies like breakouts and EP to do poorly, this is where we scale back. I'm curious ones the market swtiches to bull phase, we'll of course size up, but wonder if we should think about further sizing up in really strong uptrends, just and idea for now"*
- Read: today's regime sizing (#456, `safeguards.md`) tops out at 1.00x in Bull (Choppy 0.75x, Correcting 0.50x, Crisis 0.25x). His idea is a tier ABOVE Bull — a "really strong uptrend" multiplier > 1.0x. Sizing is his authority (THE LINE); nothing changes until he rules. Evidence would need a definition of "really strong uptrend" fixed in advance and a replay of trades in those windows, judged on the tail (big winners), not the median.
- Action: none now ("just an idea for now"). Raise at the #720 periodic trade review if he wants it scoped.

## 2026-11-27 — COT news lines must state the actual fact: whose release, the number vs forecast, and WHY it is bullish/bearish
- His words (with a screenshot of the COT alerts log, SILVER and NEW ZEALAND DOLLAR tiles, 11-25 "GDP, PCE"): *"the cot write up still needs work, it says stuff like "GDP is bearish new zealand dollar", but how, what GDP, US GDP or Australia GDP, why is it bearish, did it go up and that's bearish or go down, compare to what, etc. so much info is missing."*
- Read: every news line names the COUNTRY and the release (e.g. "US GDP, Q3 second estimate"), gives the ACTUAL vs the FORECAST (and which way it surprised), then the chain to the market in plain words (e.g. "stronger US growth → higher US rates/dollar → bearish New Zealand dollar (NZD/USD)"). "Bearish X" alone is not a read. Follows his 11-25 ruling (state the fact, bullish/bearish for the asset; crowd named once).
- Action: server text + nightly export + dashboard tiles show the release's country, period, actual, forecast and the why-chain; old alerts get the same via the export.

## 2026-11-29 — breakout study stage 8, blind sheet combo_sheet1 (outcome, ticker and date hidden)
> "1 - nice uptrend but looks extended on breakout day / 2 - extended, breakout happend several weeks ago / 3 - bad, no high lowers, in chop / 4 - ok / 5 - ok / 6 - huge wide range over period, no / 7 - looks odd, tight with gappy periods, looks thinly traded maybe / 8 - ok / 9 - ok / 10 - looks like it's still in a large base / 11 - ok, but coulde be late stage as uptrend for a long time already / 12 - no, random, no tightness"

Recorded in `scripts/probes/_breakout_winner_study_1124/stage8_blind/grades/combo_sheet1.tsv` (5 ok, 7 no; none recognised — he did not say). Reasons for no: extended on the breakout day or breakout weeks earlier; no higher lows / chop; a huge wide range; thin, gappy trading; still inside a large base; no tightness. Scored against the key only after all six sheets are graded (amendment A4).

## 2026-11-29 — breakout study stage 8, blind sheet combo_sheet2
> "1 - no, extended / 2 - no, short term exteded which huge gap already happened / 3 - ok / 4 - maybe, but higher low is iffy given it's just started to come out of base/bottom / 5 - ok but likely need a few of tight days to be A / 6 - no, multiple gappy days already after huge drop / 7 - maybe but need few more tight days / higher low / 8 - looks extended / 9 - ok / 10 - short term extended and choppy / 11 - ok but somewhat extended / 12 - ok"

Recorded in `.../stage8_blind/grades/combo_sheet2.tsv` (5 ok, 2 maybe, 5 no). Recurring reason across both sheets: EXTENDED at the breakout (already ran / gapped before the level) — 6 of 12 no's so far. An A needs a few more tight days and a clear higher low.

## 2026-11-29 — breakout study stage 8, blind sheet f01_sheet1 (his "Sheet 3")
> "1 way extended, recovered gap down and ran multi week / 2 ok / 3 risky, need to know what happend to the major gap down and recovery / 4 ok / 5 still in choppy base, what's the breakout? / 6 maybe, prefer more tight days prior to breakout, build higher lows / 7 already broke out / 8 no higher lows, still in downtrend / 9 random chop / 10 random chop / 11 maybe but no higher lows built yet / 12 gappy, choppy, bad"

Recorded in `.../stage8_blind/grades/f01_sheet1.tsv` (2 ok, 3 maybe, 7 no). New reasons: a major gap down needs its story before trusting the recovery; random chop; still in a downtrend.

## 2026-11-29 — breakout study stage 8, blind sheet f01_sheet2 (his "sheet 4")
> "1 bad, chart is complete garbage, super tight (for a period, why?) then super gappy and choppy / 2 extended, maybe / 3 ok / 4 no, random, chop / 5 ok with few more tight days / 6 no, choppy still in base, random bars / 7 extended / 8 no, still in downtrend, chop / 9 already broke out / 10 maybe, extended / 11 ok / 12 maybe, more tightness better"

Recorded in `.../stage8_blind/grades/f01_sheet2.tsv` (3 ok, 3 maybe, 6 no). New reason: an unexplained super-tight stretch followed by gappy chop reads as garbage (likely a halted / deal-pinned or illiquid period).

## 2026-11-29 — breakout study stage 8, blind sheet f09_sheet1 (his "sheet 5")
> "1 no, higher lows not really there / 2 no, wide ranges, chop / 3 no higher lows, gapped up then random for long period / 4 way extended / 5 ok but extended / 6 ok / 7 no, random chop in basing period / 8 needs more tightness / 9 maybe / 10 no higher lows / 11 ok / 12 clear downtrend, short term extended"

Recorded in `.../stage8_blind/grades/f09_sheet1.tsv` (3 ok, 2 maybe, 7 no). Missing higher lows is the leading reason on this sheet (3 of 7 no's).

## 2026-11-29 — breakout study stage 8, blind sheet f09_sheet2 (his "sheet 6")
> "1 no higher lows / 2 random chop / 3 ok, / 4 no tightness / 5 maybe / 6 maybe, few more tight days / 7 maybe / 8 ok but very gappy / 9 ok with few more tight days / 10 no, gappy, random bars / 11 ok / 12 maybe with more tight days"

Recorded in `.../stage8_blind/grades/f09_sheet2.tsv` (4 ok, 4 maybe, 4 no). All six sheets graded (72 charts); none recognised. His reasons across the six, most frequent first: extended / already broke out; no higher lows; chop / random bars; not enough tight days; still in a base or downtrend; gappy.

## 2026-11-29 — on the stage-8 result: trade the volatile breakouts differently, don't discard them
> "yes, maybe there's a different way to trade those volatile stocks, maybe taking profits earlier to protect downside, etc. if they do in fact produce large gains, we shouldn't discard them but figure out how to profit from it, it could be a variation of breakout setup we have yet to discover/create rules for"

Recorded: the volatile third (high daily range / the combination) holds the +50% breakouts ~4x as often, while his eye rates those charts worse. His direction: keep them, and find the entry / stop / profit-taking that makes them pay — possibly a new named breakout setup (its own buy and stop, per SETUP vs FAMILY). Filed as a PLAN task (Family A).

## 2026-11-29 — #737 test-plan rulings (chat)
- Years: pick the exit on 2017 to 2020-10-06, confirm once on 2021-24 (2025-26 stays sealed).
- Breakout day: daily bars now; minute bars later.
- Minimum gain for the two take-profit-at-+1R exits: 0.05 of the risk per trade.

## 2026-11-29 — breakout scoreboard direction after W1 (chat)
> "25% not a set up seems like setup filter we need to improve, this is what I've been trying to do with charts. Then liquidity"

Recorded: next work on the breakout list is the SETUP FILTER — the other breakouts of his buy days that Qullamaggie calls "not a setup" (W1, `docs/analysis/scoreboard_w1_why_he_passed_RESULT_2026-11-29.md`) are today's false positives; the chart work he has been doing is meant to catch exactly these. Liquidity (his buys trade a median $158M a day vs $24M) comes after.

## 2026-11-29 — what "late" and "not tight" mean (his read of the W3 chart pages, chat)
> "The second one is more clear, they are extended with multi day up with no rest and digestion. The first is harder to tell, one thing might be that it ended with a wider bar the previous days, do needs to tighten up again perhaps"

Recorded as the definitions for the two setup checks (scoreboard W3): LATE = several up days in a row with no rest or digestion (no sideways / inside day) into the night we would buy; NOT TIGHT (his tentative read) = the last day or days before the buy print wider bars than the base had, so the base needs to tighten again. Pages: `scripts/probes/_scoreboard_w3_1129/sheet_{late,not_tight}.png`.

## 2026-11-29 — good-but-skipped setups count as good; run candidate variants in parallel (chat)
> "For setups that are good but skipped by qullamaggie, technically then, they are good setups; at the end of the day, we need to select from list of good setups if its abundant, so our filters shouldn't exclude them, our ranking need to pick top ones as best we can from the valid list."

> "instead of going in circles, we should run parellel paper trades, is that possible? We can have multiple variations of the rules, the best ones we have and run them all in parallel and refine them in parallel so we cna collect data for multiple candidates and improve until we settle on one; instead of keep testing and updating one paper setup. Unless there's a limit, we should run many that are candidates, ones that are as close to qullamaggie as possible, and our finer variations, etc."

Recorded: (1) the breakout target widens from his exact buys to GOOD SETUPS — his buys plus the setups he liked but skipped (W1: 28% of the breakouts he discussed). A filter is judged on not excluding good setups; the ranking on picking the best of them. His exact buys stay the recall check. (2) Parallel candidates: run several rule variants side by side on live data instead of one paper setup at a time, then keep the winner.

## 2026-11-29 — Qullamaggie has no fixed position count (chat)
> "qullamaggie doesn't really have position # limits, although ofcourse limit by funds but I've seen him have 10-15 or even 20 positions in raging bull runs though not everything is breakout setups, how should we take that into account"

Recorded: in the variant simulator the number of open positions is a variant setting, not a constant — 5 (live paper today), 10, 15, 20, and a funds-limited variant (no count, total exposure capped by the account). The live paper cap of 5 shared slots is a safeguard and stays his call; the simulation measures what each count would have taken and missed.

## 2026-11-29 — conviction sets size; the ranking decides it (chat, "not now")
> "We don't need to do this now, but stronger convictions have more capatical since not all 20 positions are equal weight, this may be where ranking comes in"

Recorded for later (not now, his words): a sizing variant in the variant simulator — positions weighted by conviction, the ranking giving the weight (top-ranked names larger, the tail smaller), against equal weight at the same position count. Only after the recorder has collected enough days for the count variants.

## 2026-11-29 — HTF: flag depth sets the entry (shared tweet, Leif Soreide — NOT Qullamaggie)
He shared a screenshot of a tweet by Leif Soreide (@LeifSoreide), "saw this on HTF". Transcribed:
> "With High Tight Flags, the depth of the flag influences where I look to buy. A breakout from a flag correcting 15% or less has better odds than one from a flag correcting closer to 25%. On shallow flags, I'll buy the breakout to new highs, where a normal 5% stop is more likely to hold. On deeper flags, I lean toward an earlier entry inside the flag, usually off an inside day on dead volume."
(The tweet also advertises a free write-up with 8 rules and CELH / ASTS / CDNA marked up — not read.)

How it maps to Apollo (`docs/setups/htf.md`): our flag-depth gate admits ≤25% on the low and has ONE entry (close above the flag high on ≥150% volume). Every candidate-day already records `depth_on_low` / `depth_on_close` (#610), so his split (≤15% vs 15-25%) can be measured on what we hold without new data. The deep-flag entry (inside day on dead volume, inside the flag) would be a SEPARATE named setup with its own buy and stop (SETUP vs FAMILY) — not a tweak to the breakout. A third source: supplementary, never ground truth over Qullamaggie's own trades. HTF stays behind EP and breakouts in priority; no change made.

## 2026-11-29 — Leif Soreide's HTF guide (PDF, "Here's the HTF guide from him") — NOT Qullamaggie
Source: *The High Tight Flag*, Leif Soreide / Champion Team Trading, version 12, 2026-11-25 (free PDF; copyrighted — summarised here, not copied). Third-party, supplementary to Qullamaggie.

**His definition vs ours (`docs/setups/htf.md`, `flag_detector.py`):**

| Part | His guide | Ours | Match? |
|---|---|---|---|
| Pole | up 90%+ (ideally 100%+) in ≤8 weeks, from a clear base high; no >50% pullback inside the pole | `pivot_high / 40d low ≥ 1.9` | yes on size; we lack the inside-pole pullback limit and the "clear base high" anchor |
| Flag length | 3–5 weeks; longer = caution | 3–25 sessions | top matches; our minimum is far shorter than his 15 |
| Flag depth | ≤25% high-to-low; best 10–15%; ASTS allowed just over 25% on a huge pole | ≤25% on the low | yes; the 15% split is not used |
| Volume | big in the pole, drying up through the flag, flag drifting lower to the right | pole spike day + volatility-relative dry-up | close; "drift lower to the right" not checked |
| Trend | 50-day > 150-day > 200-day, 200-day rising ≥1 month | close ≥ 50-day, 10 ≥ 20 ≥ 50, close ≥ 200-day, near 52-week high | different stacks |
| Entry | **break of a dead-volume inside day (or double inside day) inside the flag** — all three examples; new-high breakout only on flags ≤15% | close above the flag high on ≥150% volume | **different** — his main entry is not ours |
| Stop | ~5%, never past 8%, below a recent low | tightest-day low / 10–20 EMA | different |
| Sell | sell some into strength; earnings pops are the sell; protect once up 1–3R; strong ones ride the 21-day EMA | 10/20 EMA close trail | different |

**His other rules:** look left a year for overhead supply; avoid a flag that wedges up (higher highs + higher lows) into the buy point; the second stacked HTF fails more often; expect a check-back to the buy point; don't buy right before earnings without a cushion; something new (the N in CANSLIM); Nasdaq above its major averages (trade smaller otherwise); a failed first breakout can reset and buy again (ASTS, CDNA); the daily count of HTF scan passes is a market-strength read.
**Cousins:** Low Tight Flag (pole 60–90%, flag 6–10 weeks, ≤25%, usually ≤15%); Rocket Base (pole 100%+, base 6–10 weeks, 25–50% deep — a failed HTF that rebased).
**His examples:** CELH 2020-06-18 (flag 18%, double inside day ~$9.70 pre-split), ASTS 2024-07-23 (flag just over 25%, dead-volume inside day, ~$13), CDNA 2026-08-19 and 2026-09-04 (flag 9.5%, double inside day ~$50.50).

No change made — any criteria change goes through CHANGE_PROCESS; HTF stays behind EP and breakouts.

## 2026-11-29 — HTF buy points: run variations side by side, early inside-day buys included (chat)
> "How about the variation on buy points, I think early buys inside days would be considered"
> "Similar to breakouts, we can test variations"

Recorded: HTF gets the same no-money variant setup as breakouts — record every HTF flag's path nightly (daily + minute bars while the flag is open, then forward bars), and score many buy-point / stop / exit variants on the same live days: our flag-high buy, Leif Soreide's dead-volume inside-day buy inside the flag (and double inside day), his depth hybrid, with his stop (~5% below a recent low, max 8%) beside the tight inside-day-low stop. Inside-day buys stay under consideration despite the 11-29 daily-bar null, which used the tight stop.

## 2026-11-30 — first weekly breakout A+ vs B/C sheet graded (chat, #717)
Blind sheet: 12 list names from 11-23..11-27, 6 graded A+ and 6 graded B/C by the list, shuffled, titled #1..#12 only (rule in `scripts/probes/_717_weekly_sheet_1130/README.md`, key hash `73aa46c0b20698a4` committed before he graded).
His grades, verbatim:
> "1 ok
> 2 no, choppy
> 3 ok, but better with another couple tight days
> 4 no
> 5 ok with couple more tight days
> 6 no
> 7 ok
> 8 no
> 9 no
> 10 no, where's higher lows
> 11 no, random and gappy
> 12 maybe,"

Unblinded (key `scripts/probes/_717_weekly_sheet_1130/key_do_not_show.txt`, hash matches):

| # | Ticker | List grade | His grade | His words |
|---|---|---|---|---|
| 1 | OKTA | A+ | ok | |
| 2 | ALMR | C | no | choppy |
| 3 | GKOS | A+ | ok | better with another couple tight days |
| 4 | VAC | C | no | |
| 5 | QLYS | A+ | ok | with couple more tight days |
| 6 | SEZL | A+ | no | |
| 7 | KOD | A+ | ok | |
| 8 | LMB | C | no | |
| 9 | U | A+ | no | |
| 10 | CALY | C | no | where's higher lows |
| 11 | GRDN | C | no | random and gappy |
| 12 | BOBS | C | maybe | |

Read: 4 of 6 A+ ok (two of them "with a couple more tight days") vs 0 of 6 B/C ok (one maybe). One sheet of 12 charts is one read, not a measurement. Recorded as his words only: no rule change (any list or grade criterion change goes through CHANGE_PROCESS).

## 2026-11-30 — the 26-of-26 big-winner bar binds the original list only (chat, #717 close)
Asked: should "keep all 26 of Qullamaggie's big winners" also bind the narrow list the paper account buys from (it keeps 22: misses BLDP, CODX, JMIA, APHA), or only the original list (keeps 26, tracked, no orders)?
> "original"

Recorded: the bar stays on the original list; the narrow list is a comparison arm judged on its results. SSoT `docs/setups/consolidation_breakout.md` change log 2026-11-30.

## 2026-12-01 — monthly sweep: ONT was a real EP; the flag-break check is dropped (chat)
Asked (from the 12-01 monthly backward-check sweep): was ONT 2026-11-05 — blocked by the M&A filter as a "proposed target" with no buyer named, then +33% — a real EP? And may the #94 intraday flag-break check leave the monthly sweep (its parent flag detector was ruled a structural no-go, #92)?
> "ONT is legit gap on earnings and have continued to do well. OK on flag"

Recorded: ONT 2026-11-05 added to `docs/methodology/operator_labelled_eps.md` (and the must-not-miss fixture); the open-window release fix is in the `magna53_ep.md` change log 2026-12-01. #94 retired from `quarterly_review.py`'s roster (script kept, runnable by hand).

### 2026-12-02 — HTF tweet: CDNA (Leif Soreide), HTF → continuation "Rocket Base"
- Pole 08-31 46.69 → 10-30 90.87 (+95%, 44 bars); flag to 11-20 (−24%); tight base, breakout 12-02. "Stocks that already showed what they can do often give the best second chance."
- Our board: unqualified (run-up read 87% < 90% — 40-bar window missed the 08-31 low), then out of the scanned universe after 11-19. Record: `docs/analysis/htf_surfacing_gap_2026-08-25.md`.

### 2026-12-02 — BB "was a clean breakout" (Nick Schmidt weekly chart, breakout ~10.18 on 12-02)
- His read: a clean breakout out of a ~3-month base (weekly chart).
- Our breakout v1: on the 12-01 list (#98 of 377, grade C, level $10.06); broke at 09:37 but ORIGINAL-LIST ONLY — the narrow filter dropped it (swings ratio 0.96 > 0.60 over 40 daily sessions), so no paper order. Earlier (11-17..11-25) every try skipped as stop too wide (level − day low > ADR20).
- One labelled example: the daily 40-session narrowness reads choppy what the weekly shows as a clean base. Not tuned on one name (the scoreboard anchor is Qullamaggie's buys). Probe: `scripts/probes/_bb_1202/`.
- His correction (same day): "On daily it looks choppy day to day but if you look at a longer range you see local tops and bottoms forming as clean flat base which is what the weekly shows, it's not erratic." → base quality = repeated local tops and bottoms in a flat band over the longer range, not day-to-day bar noise. Our narrow rule (`swings_shrink`: mean of the last 2 swing legs ÷ the biggest leg ≤ 0.6 over 40 sessions) demands SHRINKING swings, so a flat rectangle with even swings reads ~1.0 and fails — BB 0.96.
- Follow-up: "We might want to investigate looking at different timeframes to spot patterns" — the base reads clean on the weekly where the daily looks choppy. Folded into #790 (weekly-bar reading scored alongside the daily).

## 2026-12-02 — catalyst flag stays on after the ONT alert (his ruling)
- The catalyst-tier monitor flagged ONT (it announces each missed name once). Both of ONT's grades were routine, so turning the flag off would not have changed the result. His words: "keep it on". No change made.

## 2026-12-02 — BB /setup reply in the paper chat (for #790)
- BB has been on the breakout list since 11-12 (grade A on 11-16). Entries were refused 11-17, 11-19, 11-20, 11-24 and 11-25 because the stop was too wide (level minus the day's low was more than the 20-day average range).
- From 11-27 to 12-02 only the original list would have bought it. #790 scores both the dropped list days and the wide-stop refusals against Qullamaggie's buys.

## 2026-12-03 — NTSK 12-03 was not an EP; he wants the backtest, and the cybersecurity sector news counts (chat)
- What happened: NTSK reported fiscal Q3 on 12-02 (revenue +27% year over year, a beat, full-year guidance raised about 1%). It gapped about 15% and was up 30% by 09:55 ET. The earnings scorecard (`catalyst_rubric`) scored it 20 of 39 against a floor of 22, so the grade went from strong to routine and the catalyst scored 0 of 25. Final score 37.5 against a bar of 50, so no alert. Revenue scored only 2 of 5 because growth slowed slightly (+27% decelerating gets the same score as +10% decelerating).
- His words: "backtest, also there's bigger news for cybersecurity stocks that is part of this move, material news"
- Recorded: (1) a backtest of a softer revenue score for fast growers whose growth is easing, against `operator_labelled_eps.md` and outcomes (CHANGE_PROCESS; no live change without his sign-off). (2) His view that same-day sector news for cybersecurity was material to NTSK's move; sector or sympathy news is currently demoted (lattice rule 4). How the system should weigh it is in the same study. Probe: `scripts/probes/_ntsk_1203/`.
- Follow-up, same day (his words): "IMO this is huge catalyst that is industry moving not just for cyber, but also for quantum, and crashed crypto. It's market moving news for sure"
- The event: the NSA's 12-02 advisory urging faster migration to post-quantum encryption, backed by Microsoft, Google, Amazon, Apple, OpenAI and Anthropic. On 12-03 cybersecurity names gapped (NET, FTNT, CRWD, FFIV, SAIL, NTSK), quantum names gapped (IONQ, RGTI) and crypto fell. The news grader marked every gapper routine ("sector move, no company event"); the tier correction lifted several to strong. Earnings names such as NTSK got no credit, because the earnings scorecard has no sector input.
- Recorded as his label: a market-moving industry or policy event is a real catalyst, not "sector momentum". Study: `scripts/probes/_mktnews_1203/`. It covers how often such events appear, how they were graded and how the names did; any grading change goes through CHANGE_PROCESS with his sign-off.

## 2026-12-03 — Marios Stamatoudis's theme scatter; he wants it on the dash (chat, ideate first)
- What he shared: three images, saved in `docs/methodology/operator_shared_charts/2026-12-03_marios_theme_scatter/`.
  - Marios's post: "Cybersecurity has been sitting among the strongest themes for a few weeks now. And the Post Quantum Cryptography sub theme has been the strongest over the past few days, 'signaling' sth. The big news emerged today. The attached pictures show the outlook from 3 days ago, before the news."
  - The views: a bubble scatter of themes, then sub-themes, each dot plotted by a recent return against a longer-window return, with SPX as a diamond reference point. Dot size is member count; colour is green or red. Beside it is a list sorted by top performer: Cybersecurity +9.5% (8 sub-themes); Post-Quantum Cryptography +33.8% (12 stocks).
- His words: "i saw Mario tracking themes with these views, i like it alot. We have multiple ways to see themes, but we should add this or replace one of ours we have a lot of view of theme data in dash. Ideate first."
- Why it matters: it is the theme north star (subtle relative strength before the news; [[theme-north-star-early-rs-before-mainstream]]). The sub-theme was leading for days before the 12-02 NSA advisory.
- Follow-up (his words): "they also caught post-quantum cryptography which is very impressive given the news catalyst today, we don't have that sub-theme, we should look into how they arrived at that theme and how we can improve ours"
- First read: we had "Network Security & Zero-Trust Edge" (Accelerating 11-24) and a 4-name "Quantum Computing Hardware Pure-Plays" theme born 12-02, but no post-quantum theme. LAES, ARQQ, BTQ and WKEY are not in our ranked stock universe (`mi_stock_scores`) at all, although LAES is the #1 one-week RS leader on the dashboard, with no theme. Study: `scripts/probes/_pqc_1203/`.
- Replays (12-03; $28.85 in total, Sonnet news grader, 204 stocks × 3 runs, `scripts/probes/_mktnews_1203/replay/`):
  - narrow rule: lifted 0 of the 6 12-03 names;
  - broader rule: lifted 4, but demoted SRRK's FDA approval;
  - fix wording: lifted CRWD, FTNT, IONQ and NET; 0 of 52 sector-momentum or commodity moves; 0 demotions. One merger target (MFIC) drifted from mna.
- His words: "ship". The rule goes into the live grader with a guard: the target of a signed deal keeps "mna". Built, then deploy on his OK.

## 2026-12-05 — weekly breakout grade sheet 2 (week of 11-30), his grades (chat, #717 review)
- Sheet: `scripts/probes/_717_weekly_sheet_1205/sheet_week_1130.png`, drawn blind by the frozen README rule (seed 1205); key hash committed before grading (e1215868) and verified at unblind.
- His words, verbatim: "1 ok / 2 ok / 3 ok / 4 needs a few tight days / 5 3 up days in a row, wide bars, need to tighten / 6 needs tight days / 7 maybe in a few days / 8 maybe / 9 no, chop / 10 no / 11 ok / 12 no, chop and just came straigt up from bottom with no rest, late"
- Unblinded: #1 DHT B ok · #2 MRNA A+ ok · #3 QLYS A+ ok · #4 TBCH C needs tight days · #5 ATEX C needs to tighten · #6 PANW A+ needs tight days · #7 ULS C maybe in a few days · #8 OKTA A+ maybe · #9 FWRG C no (chop) · #10 P A+ no · #11 CRWD A+ ok · #12 BEAM C no (chop, straight up from the bottom with no rest, late).
- Read ("needs tight days" counted as maybe): A+ 3 of 6 ok, B/C 1 of 6 ok. Running (2 sheets): A+ 7 of 12 ok, B/C 1 of 12 ok. (QLYS and OKTA were on both sheets: QLYS ok both times, OKTA ok then maybe.)
- Recurring reason in his words: the base is not tight yet ("needs tight days", "wide bars") — 3 of the 12, one an A+ (PANW). Feeds #720's monthly review; no rule change from one sheet (CHANGE_PROCESS).

## 2026-12-19 — weekly breakout grade sheet 4 (week of 12-14), his grades (chat, #717 review)
- Sheet: `scripts/probes/_717_weekly_sheet_1219/sheet_week_1214.png`, drawn blind by the frozen README rule (seed 1219, names from sheets 1-3 excluded); key hash committed before grading (62a87931) and verified at unblind (sha256 edc16d45…).
- His words, verbatim: "1 - no, few days down, needs to hold, rise and tighten up / 2 - maybe, seems extended, more tight days better / 3 - no, need more days / 4 - maybe / 5 - maybe, more tight days / 6 - no, wide and lose / 7 - no, wide and lose, need to tighten / 8 - maybe / 9 - no, extended already and gapped already / 10 - ok / 11 - no / 12 - multiple down days, need to stop dropping and tighten"
- Unblinded: #1 ONT C no · #2 GTN C maybe · #3 TXG A+ no · #4 APP A+ maybe · #5 OABI C maybe · #6 TSLA C no · #7 BHVN C no · #8 NET A+ maybe · #9 LSCC A+ no · #10 FTNT A+ ok · #11 PTLO C no · #12 KYMR A+ (no grade word; his reason reads as not ready — not ok either way).
- Read: A+ 1 of 6 ok (FTNT; 2 maybe, 3 not ready), B/C 0 of 6 ok (2 maybe, 4 no). Running (4 sheets): A+ 8 of 24 ok, B/C 2 of 24 ok.
- Recurring reason in his words: not tight yet / needs more days ("tighten", "more tight days", "need more days") — 6 of the 12; plus wide and loose (2) and already extended (2). Feeds #720's monthly review; no rule change from one sheet (CHANGE_PROCESS).
- His follow-up, verbatim: "Yes, those may still try turn out to be ready and I may grade them well later". So a not-ready grade is timing, not a rejection. From sheet 5, earlier names he graded maybe / not ready that return to the list are re-shown on a separate re-check strip (max 6, not in the blind tally); the share he later grades ok measures how early the list flags names.

## 2026-12-13 — weekly breakout grade sheet 3 (week of 12-07), his grades (chat, #717 review)
- Sheet: `scripts/probes/_717_weekly_sheet_1212/sheet_week_1207.png`, drawn blind by the frozen README rule (seed 1212, names from sheets 1-2 excluded); key hash committed before grading (6332f491) and verified at unblind (sha256 7bf5e8b5…).
- His words, verbatim: "1 no, need to tighten, just came up from bottom / 2. no, same, just came all the way up, need tight days to settle / 3. maybe, last day is a wider red bar, few more days would be better / 4. no, huge gap up then multiple red bars, wide ranges, went back up with no tight ddays / 5 maybe, need more days / 6 no, higher lows still building, very short term down, few more days / 7 no, choppy with lots of big gaps / 8 no, wide and choppy / 9 ok / 10 maybe but needs to tighten first / 11 no / 12 maybe but need few more days first"
- Unblinded: #1 ERAS A+ no · #2 HLF C no · #3 FROG A+ maybe · #4 SLS A+ no · #5 VOR C maybe · #6 WING B no · #7 MYGN C no · #8 CGON A+ no · #9 LBRX C ok · #10 ZS A+ maybe · #11 ARQQ C no · #12 NTSK A+ maybe.
- Read: A+ 0 of 6 ok (3 maybe, 3 no), B/C 1 of 6 ok (LBRX; 1 maybe, 4 no). Running (3 sheets): A+ 7 of 18 ok, B/C 2 of 18 ok.
- Recurring reason in his words: not tight yet / needs more days ("need to tighten", "need tight days to settle", "few more days") — 8 of the 12, all four A+ maybes and two A+ no's among them. Feeds #720's monthly review; no rule change from one sheet (CHANGE_PROCESS).

## 2026-12-05 — rally-page Add does not pull a name out of another live theme (his ruling, #793)
- The question: FFIV was listed on the 12-04 cyber rally pages but got no Add because it already sits in another live theme ('Application Delivery & Web Security Infrastructure Re-Rating'). Should Add be able to move a name that sits in another live theme?
- His answer: "No". The Add checks stay as built; the page keeps showing where such a name sits. The former-member Add build (branch worktree-wf_cccd3407-5e0-1) is not merged.

## 2026-12-06 — the sealed 2025-26 test's trigger is re-pointed (his ruling, #710)
- The question: #710 waited (his 10-25 "1") for an entry and an exit that reproduce Qullamaggie's trades; every registered route ran and failed or is short of data (`docs/analysis/710_trigger_reachability_2026-12-06.md`). A: keep waiting; B: run the sealed test once a full rule set beats the scoreboard anchor (his 236 calls through our current buy and sell rules: +0.64R, 1.85x).
- His answer: "b since there's no way to meet a". #710's trigger now reads B; nothing runs on the sealed data until a full rule set beats that anchor.

## 2026-12-06 — COT family: the bonds-down-on-inflation-news failure is Shapiro's current read, not a rule (his ruling, #727)
- The question: the 12-06 issue counts a metals / AUD news failure only when bonds sell off on inflation news and metals still rise; adopt it as the detection rule (4 of this week's alerts would not count) or keep the current rule?
- His answer: "no, that's only the current read". The detection rule stays as is; the 10-year notes' close stays display only (#727 bond_close).

## 2026-12-09 — COT family: a news failure needs the news read, not the first minute alone (his ruling, #727)
- The question: on FOMC 12-09 the newsletter went long AUD on a news failure (the Fed was judged hawkish; AUD and the metals fell first, then closed up). Apollo read the rate only (in line) and could not call it. Count "a big first minute one way, then a close the other way" as a news failure when the news itself has no read?
- His answer: "no, we need actual news to go with the price action. We need to interpret Fed action in this case". The first-minute shape stays display only; the gap is reading the Fed's decision itself (statement, projections, press conference) as hawkish or dovish.

## 2026-12-09 — theme sector cap: a theme stays separate when most of its stocks fail the merge check (his ruling)
- The question: on 12-09 one of 18 LNG stocks passed the merge check into 'Offshore Drilling & Oilfield Services Equipment'; that one stock merged the whole LNG theme, which retired and left 17 stocks with no theme. Should a theme stay separate when most of its stocks fail the check?
- His answer: "Yes". `_cap_keep_distinct` now keeps a theme when fewer than half of its judged stocks pass; nothing moves.

## 2026-12-10 — COT family: judge on the settlement, approximated in real time (his ruling, #727)
- The question: the 17:15 ET run reads Yahoo's late last trade, not the settlement (12-10 the 10-year notes read flat but settled up; 12-09 gold read +0.52 of a day's range vs +0.04). Judge on the settlement or the last trade? Then: CME's own settlement page blocks automated reads, so use a free approximation (each market's minute price at its settlement time) or a paid official feed?
- His answer: "Settlement", then "let's use approximation, then review once delayed settlement is available and keep track if we're within reasonable range". Build: verdicts use the settlement-time minute price; when the delayed official settlement is available, record it beside the approximation and track the gap per market.
- CORRECTION (same evening, before any build): the question behind that ruling was wrong. The 17:15 read is the post-news session close (the 16:59 last trade), and the metals settle at 13:00-13:30 ET, before a 14:00 FOMC statement, so a settlement close would judge Fed days before the Fed speaks (12-09 gold: settled +0.04 of a range, closed +0.52 after the statement). The only real defect was a stale 10-year-notes bar on 12-10 (display only). Re-asked; nothing built.
- RE-RULED (same evening): "5 pm close (Recommended)". Verdicts stay on the 5 pm last trade, which includes afternoon news such as a 14:00 FOMC statement; the settlement approximation is NOT built. The one fix: read the 10-year notes' close from the 16:59 minute bar so a stale daily bar cannot read "flat" (display only).
- CORRECTION (2026-12-11, at build, his ruling unchanged): the notes bar was not stale — the stored 12-10 close was the 16:59 last trade. The "flat" came from the previous close: Yahoo's daily notes series was still the December contract (a settlement) while the minutes were March. The fix that ships reads BOTH closes from 16:59 minute bars (5 pm to 5 pm, display only; deployed on his "deploy" 12-11). Open for Sunday 12-13, his call if it matters: every market's verdict compares today's 5 pm trade with the previous day's settlement.

## 2026-12-12 — COT family: every market's close is read 5 pm to 5 pm, audited against the settlement (his ruling, #727)
- The question: every market's verdict compared today's 5 pm trade with the previous day's settlement, which during a Yahoo roll lag is another contract. Measured 12-12 (`scripts/probes/_basis_1212/results.md`): 5 of 73 stored judged news verdicts flip on a 5 pm-to-5 pm basis; 14% of 792 market-days disagree in direction. Read every market 5 pm to 5 pm from minute bars ("5pm", recommended) or keep?
- His answer: "5pm". Then: "we should audit with settlement to see if we're off".
- Build: every market's close (alerts, the news watch, the Friday check) = its last 1-minute bar at or before 16:59 ET against the same on the previous session; the daily bar stands in when the minutes are missing. The next day each judged news-watch row is checked against the settlement-to-settlement move (`settle_check`, record only), and disagreements are named in the run's audit row.

## 2026-12-13 — themes: post-quantum security is an emerging cross-industry theme (his read, chat)
- His words: "There's a post-quantum theme emerging, e.g. LSCC, did our system see anything here?" Then: "it's an emerging theme tied to cyber security and cryptography news, it's not a clean single industry theme but a new emerging theme where post-quantum security is the headline."
- What the system saw (prod read 12-13, `scripts/probes/_pq_1213/`): on 12-03 the NSA advisory moved NET, IONQ and FTNT (all three gapped; the judge tied each to post-quantum). The co-gap lane named "Post-quantum cryptography migration push" with only NET and IONQ, under the 3-stock floor, so it never entered the birth ledger; FTNT went to the PANW-results cybersecurity group, and the judge's own 3-stock group was labelled "Judge: Technology". LSCC (RS 56 on 12-02, 97 by 12-11) was grouped only as low-power FPGA / robotics. No re-sighting followed.
- His follow-up (same evening, "go"): "post-quantum is exactly the nascent emerging subtle theme I want apollo to spot early, by nature they are not obvious with many RS stocks in the list or from single industry, same type of companies. In this case there are Semis (like LSCC), quantume (like QNT), cybersecurity (like NTSK), etc. These are subtle strength being built around a subtle theme. over hte past week, it has become more obvious"
- His ask (same evening): "i'm thinking how best to highlight some subtle but potentially very big themes, maybe they deserve separate alert or separate spot in market summaries or dash, thoughts? THis should be rare." Recommended: one Telegram alert on the day an early cross-industry theme is found, then a pinned "early theme" spot on the dashboard theme page until it goes mainstream or fades; rarity set by a bar stated in advance (news-tied, 3+ industries, members' RS rising from below the leaders), target ~1 a month, checked on the replay. His answer: "yes".

## 2026-12-13 — theme birth gate: a fading theme does not swallow a larger new cohort (his ruling)
- The question: the 12-03 replay (`docs/analysis/cross_industry_theme_early_2026-12-13.md`, branch cross-industry-theme-early-1213) widened the post-quantum cohort to 12 names across cyber, quantum and semis; the birth gate's join arm folded it into the 5-name Fading quantum theme because it held 4 of that theme's names (0.80 of the smaller group, 0.33 of the new cohort). Should a fading theme be allowed to swallow a much larger new cohort? Recommended: no; fold only when most of the new cohort already sits in the old theme.
- His answer: "no".

## 2026-12-13 — themes: CSCO belongs to the post-quantum theme (his read, chat)
- His words: "on the post-quantum theme, check out CSCO, i think it's related to the need to upgrade hardware for more secure networks"
- What the system saw (prod data 12-13, `scripts/probes/_pq_1213/data/`): CSCO's RS rose from ~20 (mid-Nov) to 83 by 12-11; it gapped 7.3% on 12-03, the advisory day, and was cut at the 9% EP gap floor, so it carried no story. The shadow lane proposed "Cisco-led networking" groups on 12-08 and 12-09 (never born); from 12-10 it sits in the live "Network Security & Zero-Trust Edge" theme, not under a post-quantum label.
- Change: the theme-only story fetch now reaches gappers down to 5% (the EP floor stays 9%), names under 9% ranked by RS after the trade rejects, 40 a night (replay: 9-32 names a night, ~$5/month).

## 2026-12-21 — breakout research: test on every day, not only Qullamaggie's 156 buy days (his ruling, #710)
- The question: "Shall I replace the one-test-set rule with this wider set and run that first test?" The reasons put to him: one trade (SOL 2020-12-14) makes most of the profit on the 236-call set, 96% of the 2017-20 trades tested there are from 2020, and Apollo trades every day. The limits: same entry, stop, exit and account; one change per test; build on 2017-20 and check once on 2021; every rule reports how many of the 236 buys it keeps.
- His answer: "ok". This amends the 2026-11-29 one-frame ruling. First test: our list against random breakouts on the same days (`docs/analysis/scoreboard_l1_list_vs_random_prereg_2026-12-21.md`).

## 2026-12-21 — breakout research: rebuild the test set on Apollo's own buys (his ruling, #710)
- The question: "Should I download the missing price data and rebuild the test set on Apollo's own buys?" He was told first that the earlier claim ("it matches live trading") was wrong: that set is trendline breaks and holds about 27% of the breakouts Apollo would buy; that the download is free, up to 42,000 stock-days; and that Qullamaggie's 236 buys need re-scoring and older results will not compare.
- His answer: "Yes".

## 2026-12-23 — COT family: 5 pm prices stay after the settlement audit's first week (his ruling, #727)
- The question: "OK to keep 5 pm prices for #727 (futures positioning alerts)? Settlement disagreed once in nine, on near-flat copper." The case: copper retail sales 2026-12-16, 5 pm +0.17 of a daily range against settlement -0.15, no contract mix; the other eight rows judged 12-14..12-17 agreed.
- His answer: "keep 5 pm prices". The next-day settlement check goes on recording; this is the one review of its disagreements that #727 asked for.
