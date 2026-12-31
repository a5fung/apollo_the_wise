# COT family — crowded-positioning fades (Jason Shapiro's CMR method)

**Owner of:** the COT family's definition, its setups, their buy and stop, findings and change log.
**Phase:** alerts only (2026-11-15: two read-only jobs send research alerts; no strategy row, no orders). Futures; Alpaca cannot trade futures yet. Since 2026-12-13 the daily job makes ONE paid model call on a Fed decision / Fed minutes day (the Fed read below) and ONE on an OPEC / IEA monthly oil report day (the oil report read below); everything else is free public data.
**Operator's framing (2026-11-15):** *"This is part of Apollo, we can't trade futures with it yet, but this is just
another setup for Apollo. The long term plan is that Apollo trades many strategies with ultimate goal it being about
to trade several uncorrelated strategies successfully."* — and *"Let's make this the cot setup family."*

Research workspace: `~/cmr_lab` (private; the newsletter text stays out of every git repo — its licence forbids
building a database from it). This file holds only the method and the measured results.

## FAMILY vs SETUPS (CLAUDE.md definition)

The FAMILY is the **condition**: a futures market whose three trader groups are at opposite crowded extremes on the
COT index. It is not tradeable alone — Shapiro "will never enter a trade based on a market becoming max crowded".
The SETUPS inside it each have a buy point and a stop:

| Setup | Trigger (on a set-up market) | Buy | Stop |
|---|---|---|---|
| **COT news failure** | scheduled news that should move the market WITH the crowd; first reaction goes that way; the day closes AGAINST the crowd | that session's close (or the next open when posted after the close / over a weekend) | a CLOSE beyond that day's high (shorts) / low (longs); never trailed |
| **COT correlation failure** | the market closes against the crowd while a closely tied peer closes strongly the crowd's way (e.g. Soybean Oil red, Crude green) | same | same |
| **COT Friday confirmation** | the failure happened earlier in the week; Friday's new COT data completes the set up | next open (Sunday night) | a close beyond the failure day's high / low |

**Exit (all three):** a close beyond the stop, or when the relevant group's index returns to ~50 (Commercials for
equity indices; any group otherwise). No targets. **Size:** 0.7% of the account at risk; half size when the signal is
weaker or a correlated position is already on.

## The COT index (rebuilt exactly, 2026-11-15)

- Data: CFTC legacy Futures-Only report; nets of Commercials, Non-commercial (Large Specs), Non-reportable (Small Specs).
  **Two reports a week from the 2026-12-16 release** (CFTC release schedule: Wednesday = data as of Monday, Friday =
  data as of Wednesday; one a week before that, dated Tuesday, Monday in a holiday week). **Every report is kept under
  its own as-of date** (2026-12-20; never the Tuesday of its week).
- Index per group = 100 × (net − min) / (max − min) over a market-specific lookback of N **calendar weeks** back
  from the report's own date, every report in them (operator 2026-12-20, "Calendar weeks"); rounded half up.
  0 = max crowded short, 100 = max crowded long. **The exact window:** the reports dated from (report date − 7 × N
  days) through the report date, where a report dated **Monday counts as the Tuesday after it** at both ends
  (`_window_date`; that is how a holiday week's Monday report always counted). The window is a length of time, not a
  number of reports: N + 1 reports at one a week (the old window, number for number), about 2N + 1 at two a week. A
  week a market has no row for is simply absent from its window; no older report is pulled in to make up the number.
- Set up: Commercials ≤ 5 and both speculator groups ≥ 95 (short), or the mirror (long); equity indices on
  Commercials alone.
- Close to a set up (his footnote: "markets of interest based on Jason's review and Commercials reaching max or very
  close to max crowded levels and waiting for both speculators to reach max levels"; operator: a speculator group at
  the opposite extreme is not a set up): not a set up, Commercials ≥ 95, Large Specs ≤ 15, Small Specs ≤ 80 (long),
  or the mirror (short: ≤ 5, ≥ 85, ≥ 20). Equity indices: Commercials 90–94 / 6–10. His review drops a few each week;
  the rule cannot see that.
- Lookbacks (calendar weeks, unchanged): equities 26–27; Pound / Yen / CAD / Swiss 30; AUD / NZD ~80; Euro / Dollar Index 90; bonds ~97;
  Crude / Heating Oil / Gasoline 40; Natural Gas 68; Gold 24, Silver 23, Platinum 16, Copper 86; Coffee / OJ 8,
  Cocoa 10, Cotton 40, Sugar 131; Wheat 10, Meal 30, Bean Oil 34, Corn 86, Soybeans 127; Hogs / Cattle 13;
  Bitcoin / Ether 89. Full table: `~/cmr_lab/data/lookback_final.csv`.
- Verified: our formula reproduces his unadjusted index on 126 of 129 cells for 2026-11-08 (misses = Oats, no longer
  reported by the CFTC). His published index adds a small adjustment for Tuesday→Friday price / open-interest moves
  (usually 0–3 points). The set-up rule on his official index reproduces his newsletter set-up list at 92% precision /
  98% recall.
- Open: lookbacks drift over 2021–2026 (some re-tuned in 2025).

## Findings (research, 2023-08 → 2026-11; his 69 eligible trades)

| Feed | Alerts / month | His trades caught (strict / ±1 day) | Notes |
|---|---|---|---|
| A: event day closes against the crowd, or peer divergence | 11.7 | 43% / 51% | pre-registered; PARTIAL vs a 60% bar |
| A + Friday confirmation | 13.0 | 48% / 55% | Friday alert exploratory |
| First tick read on HOURLY bars | 1.8 | 13% | too coarse: the hourly bar matches the first 5 minutes 2 times in 3 |

- Precision counting trades he took OR said he missed: ~15% of alerts.
- His 5 timed labelled news failures: the first hour moved the way he described in all 5.
- Open: a true first-tick (1-minute) test; the news's own bullish/bearish read vs expectations (consensus) before
  watching for the failure — the operator's point, 2026-11-15.

## Live alerts (2026-11-15) — alerts only, no orders

**Phase: alerts.** Two read-only jobs send research alerts to the paper chat so the weekly newsletter can score them
forward. No strategy row, no order, no sizing, no broker import. Code: `agents/market_intelligence/cot_family.py`
(rules copied from the research and frozen; nothing tuned live).

| Job | When (ET) | What it does |
|---|---|---|
| `cot_weekly` | Fri 17:40, retry 18:40 | Reads the CFTC report (released Fri 15:30; from 2026-12-16 the Friday report holds data as of Wednesday), computes the index for 40 markets (Oats left out: no longer reported), stores the report, sends ONE message: this report's set ups (main rule, and the close list: Commercials at max, waiting on the speculators), markets that LEFT a set up or reached neutral ~50 (the exit signal for anyone holding), and the Friday-confirmation alerts. One message per REPORT (two a week from 2026-12-16: this one, and the Wednesday release that `cot_daily` picks up); "new", "left" and the Friday check compare with the report IMMEDIATELY before; the retry is a no-op once it has gone. |
| `cot_daily` | Mon–Fri 17:15 | For each market set up (main or close list) in the week **known before today**: today's daily bar, today's scheduled events, feed A. ONE message when there is an alert; silence otherwise; one audit row every run. Mon–Thu, after the day's calendar read and before the alerts, it picks up a CFTC release that landed on that day — the Wednesday report (data as of Monday) every week from 2026-12-16, or a holiday-delayed one — and then sends that report's message, entry "the next open". |

Why after 17:00: the futures daily bar ends at 17:00 ET, and the Friday check needs Friday's bar. The daily job
refuses to run on a bar that is not final.

**No look-ahead.** A week is stored with `known_from` = the ET day we first held it; a day's alerts use the latest
week with `known_from` BEFORE that day (the research's timing: the issue in hand before the session). A week older
than 17 days (the research's 12-day carry past the issue Sunday) is not used. On the FIRST run only, a report more
than a week old is stamped known from its scheduled Friday (it was public long before the job existed). After that,
a report first seen today is known from today however old its date — a backlog release after a CFTC outage is not
used on the day it lands — and the reports between it and the last stored one are stored too (no message for those).
With two reports a week the same rule gives: the Monday report (held Wednesday evening) is used Thursday and Friday,
the Wednesday report (held Friday evening) from Monday through Wednesday.
A report more than 10 days old gets no Friday-confirmation check — that moment has passed.

**What a daily alert is (feed A, as scored in the research — 11.7 alerts / month there):**
- News failure (N1): the market has a scheduled event today and closed AGAINST the crowd (down for a short set up).
- Correlation failure (C1): it closed against the crowd while its peers' median close was at least 0.5 of their own
  20-day daily range the crowd's way.
- The move is measured as (close − previous close) / the average true range of the 20 sessions before.
  **Since 2026-12-12 (his "5pm") both closes are 5 pm closes**: each market's last 1-minute trade at or before
  16:59 ET (a market that stops earlier, its own last trade from 12:30 ET on), today and the previous session; the
  daily bar stands in when either minute is missing (`close_source`). The ATR stays the daily bars'.

**What an alert contains:** market, direction (fade the crowd), kind (news / correlation / Friday), the event,
entry = today's close (or the next open), stop = a daily CLOSE beyond today's high (short) / low (long), the three
index values and whether the set up is main or close-list, and two LABELS on news alerts:
- *First minute:* the close of the 1-minute bar that starts at the release minute, minus the last bar before it, in
  units of the market's 20-day daily range; stored signed the crowd's way, printed in price terms (up / down); "big" at 0.25 or more. Measured on the future's
  own 1-minute bars (the research measured it on ETF minute bars in ETF-range units — not the same number).
- *News vs consensus:* stated for the market (bullish / bearish Silver, in line with forecast, no clear read), from actual vs forecast; the stored class stays WITH / AGAINST the crowd (since 2026-11-25 the alert text, `news[].fact` / `news[].read` and the news-watch sentence carry the price-terms reading, and the crowd is named once, in the set-up line)
  (surprise ÷ the series' 2023–2026 typical surprise, in line under 0.25; the research's mapping of which way a
  surprise pushes each market). Central-bank decisions other than the Fed, and WASDE, have no consensus: unknown.
  *In plain words (2026-11-27):* every news line says WHOSE release and WHICH one with its period ("US GDP (Q3, second
  estimate)", "Australia CPI inflation (October)"), the FIGURES (actual vs forecast, previous; each series' own way:
  stronger / hotter / as forecast, unemployment above forecast = weaker), and WHY it is bullish / bearish for this market
  in one chain ("stronger US growth lifts US interest rates and the US dollar against the New Zealand Dollar → bearish New
  Zealand Dollar"). The chain comes from `cot_family.WHY`, keyed (event family, market group); each entry declares the sign
  it explains and must equal `news_sign` (a test walks every pair the calendar can attach). A pair with no read (news_sign 0
  or no mapping) and an in-line surprise state the fact and give no reason. Stored per item in `detail.news[]`: `country`,
  `release`, `series`, `surprise`, `why`, `text`. A non-US release (Australian CPI, a central bank) prints its figures off
  its own country page with no read. The Friday confirmation names the releases (no figures: it reads none).
  Fed minutes, RBA minutes, Australian jobs (Employment Change) and Australian wages (Wage Price Index QoQ) are
  watched news days too (2026-11-17) with no consensus read: unknown. (Since 2026-12-13 the Fed decision and the Fed
  minutes are READ as hawkish / dovish / neutral — "The Fed read" below; the other three still read unknown.)
  Added 2026-11-22: **PCE** carries a consensus read (the four PCE price series, mapped like CPI); **Australian CPI**
  (Inflation Rate MoM on the Australian page), **OPEC+ meetings** and **USDA weekly export sales** have none: unknown.
  An OPEC+ meeting has no release minute, so its first-minute label reads "no release time".
  Added 2026-12-01: **ISM** (manufacturing and services, 10:00 ET) is watched as TWO event types on each release day so
  growth and inflation are never averaged into one number: `ISM` = the headline PMI, read as growth data (like jobs /
  retail sales / GDP), and `ISM_PRICES` = the prices-paid index, read as inflation (like CPI / PCE). Both carry a
  consensus read; a card lists only the series that day's release carries.
  Added 2026-12-02: **Australian GDP** (`AU_GDP`, GDP Growth Rate QoQ on the Australian page) carries a consensus read
  for the Australian Dollar only: stronger Australian growth is BULLISH the Australian Dollar (the opposite of US
  growth, which is bearish it). A figure counts only for the types of its own country's page, and it is read on the
  session day its release belongs to (an Australian 11:30 Sydney release = the next weekday's session).
  Added 2026-12-06: the **USDA monthly fats and oils stocks report** (`USDA_FATS_OILS`, soybean oil only, a dated rule
  like export sales) is a watched day with no consensus read: unknown; released after the grains close, it is the next
  weekday's session.
  Added 2026-12-13: the two **monthly oil agency reports** — OPEC's Monthly Oil Market Report (`OPEC_MOMR`) and the
  IEA's Oil Market Report (`IEA_OMR`) — are watched news days for crude oil, heating oil and unleaded gas. Neither has
  a consensus forecast. The sign is the sign of a READ of the report: bullish oil (demand growth revised up, supply
  revised down, a tighter balance than last month's) is the positive side for all three markets. The IEA row carries
  its release time (10:00 Paris, 04:00 ET); the OPEC row carries none (OPEC names the minute on the day and it moves),
  so its first-minute label reads "no release time". A day with no read of the report is **unknown**, never "in line".
  The report is READ since the same day — "The oil report read" below.

**The Fed read (2026-12-13, his 12-09 ruling: *"no, we need actual news to go with the price action. We need to interpret
Fed action in this case"*; his ask *"So it will read Fed minutes and fomc q&a?"*).** On an FOMC decision day and on a
Fed-minutes release day the 17:15 run reads the Fed's own documents and says **hawkish / dovish / neutral**, and that read
IS the news class of the day's FOMC / FED_MINUTES items — on the alert (`mi_cot_alerts.news_class`, `detail.news[].fed_read`)
and on the news-watch rows (`news_class`, `surprise_z`, and the new `mi_cot_news_watch.fed_read`). Code:
`agents/market_intelligence/cot_fed_read.py` (documents, prompt, parser) + `cot_family.fed_news_class` (the mapping).
- **What is read** (federalreserve.gov, public): the **statement** released at 14:00 ET
  (`/newsevents/pressreleases/monetary<YYYYMMDD>a.htm`), **diffed sentence by sentence against the previous meeting's
  statement** (the previous meeting = the newest earlier statement on `/monetarypolicy/fomccalendars.htm`); the
  **projections medians against the previous projections** when the meeting published them
  (`/monetarypolicy/fomcprojtabl<YYYYMMDD>.htm`; its Table 1 carries the previous medians itself; a 404 = "none published
  for this meeting", so no month list is hard-coded — 2027's projection meetings are Mar / Jun / Sep / Nov); the **rate
  against its forecast** as the calendar printed it. On a minutes day: the **minutes** released that day
  (`/monetarypolicy/fomcminutes<MEETING YYYYMMDD>.htm`, found by its "Released" date on the meetings page), cut to the
  policy discussion, with that meeting's statement as the context the market already had.
- **The press conference is NOT read.** The only official text is the transcript PDF
  (`/mediacenter/files/FOMCpresconf<YYYYMMDD>.pdf`), posted 8, 13 and 1 days after the meetings of 2026-09-16, 10-28 and
  12-09 (Last-Modified, read 2026-12-13); the day itself has video only. No dependable same-day source was found, so every
  FOMC row says "Press conference not read" (`fed_read.documents.press_conference`).
- **The meetings page is a helper, never a gate.** The day's statement and projections are fetched by date alone. The
  page only names the previous meeting (for the diff) and the minutes' release day; when it cannot be read, or does not
  list today's minutes yet, `cot_family.FED_DECISION_DAYS` (2026-12-09 + the 2027 table) stands in: the previous meeting
  = the newest earlier one, the minutes = those of the meeting 14-35 days back whose page answers. What was not read is
  named in `fed_read.documents` (`meetings_page`, `prior_statement`, …) and the read goes on without it.
- **In the Telegram message** the full sentence (stance + the model's reason, at most 320 characters, + "Press conference
  not read.") is printed ONCE at the top of the code block; each market's news line carries only "Fed statement and
  projections read HAWKISH" (`fed_read.line`). A neutral read says "neutral: no read either way", never "in line with
  forecast". Six alerts on a Fed day were already more than one Telegram message before this (the sender splits it); the
  read adds under 700 characters.
- **The model call.** ONE call per run and event type (role `COT_FED_READ_MODEL`, sonnet tier, tracked by the resolver,
  never a hand-pinned id; ceiling `cot_fed_read`; logged to the spend table). The prompt asks for the verdict FIRST
  (`VERDICT: HAWKISH | DOVISH | NEUTRAL`) and the reason after; no tool, no forced tool choice. About 16 calls a year
  (8 decisions + 8 minutes), a few cents each. The alert label and the news watch share the one call; a read already
  stored OK on the day's rows is reused (a re-run pays nothing and cannot flip a verdict).
- **Mapping to each market: the one sign table.** Hawkish is the POSITIVE sign — the same convention as a rate above
  forecast — so `news_sign("FOMC", market)` maps it like every other class (FED_MINUTES takes the same sign): hawkish =
  bearish gold, silver, copper, platinum, every currency against the dollar (Australian Dollar, Swiss Franc, …), bonds and
  notes, stock indices and crypto; bullish the Dollar Index; no read for palladium. Stored `surprise_z` = +9 hawkish / −9
  dovish / 0 neutral (the FOMC convention for "a surprise"); WITH / AGAINST by the crowd as always; **neutral = INLINE**.
  The read replaces the rate-only class (the model is shown the rate against its forecast).
- **A read that failed is visible and is never "neutral".** A failed fetch, a model error, a cut-off answer or an answer
  that does not open with a verdict line gives `fed_read.status = "not read"` with the error, the line "Fed statement not
  read (…)" in the alert and on the card, `label_errors["fed read FOMC"]` / `news_watch.errors["fed read FOMC"]` in the
  audit row (counted on the summary line as a news-watch error; it never pages and never blocks the alert), and the class
  reads **UNKNOWN** — unless the rate itself surprised, which keeps its own WITH / AGAINST. INLINE is only ever a neutral
  READ.
- **This is not display-only.** The class decides the alert headline (NEWS FAILURE vs "news unread"), the watch `verdict`
  and `strict`. The alert SET is unchanged (any event + a close against still alerts). No order, no sizing.

**The oil report read (2026-12-13; the same 12-09 ruling: a news failure needs the news itself read).** On an
`OPEC_MOMR` / `IEA_OMR` day the 17:15 run reads what the report changed against last month's and says **bullish / bearish
/ neutral for oil**, and that read IS the news class of the day's items for crude oil, heating oil and unleaded gas — on
the alert and on the news-watch rows, exactly as the Fed read is. Code: `agents/market_intelligence/cot_oil_read.py`
(the feed, the prompt, the parser); the mapping is the Fed read's own (`cot_family.fed_news_class`, `_fed_read`).
- **What is read: the day's news headlines about the report, NOT the report.** Neither agency lets a script read its
  site: on 2026-12-13 (from a laptop) opec.org's report page and PDF, publications.opec.org and iea.org's report, schedule
  and event pages all answered HTTP 403. The reachable public summary is the Google News RSS search
  (`https://news.google.com/rss/search`, one GET, no key; HTTP 200 the same day), asked for the agency's report over the
  last two days. A headline is used only if it was published **on the report day (ET) and before the run**, names the
  agency, and is about the oil balance (demand, supply, forecast, surplus, stocks, output …); one per distinct title,
  at most 40. Every row says "The report itself was not read" (`fed_read.documents.report`).
- **Three guards against a confident read of nothing; each is a failed read.** (1) Fewer than 5 usable headlines.
  (2) The model's fourth answer, `UNCLEAR` ("the headlines do not say how the forecasts changed against last month") —
  never stored as neutral. (3) A verdict the model's own reason does not support: the answer must END with a `CONFIRM:`
  line repeating the verdict after the reason, and a mismatch discards it (the 12-13 replay, below, is why).
- **What counts** (the prompt): world demand growth raised = bullish, cut = bearish; supply (outside the producer group,
  or world) raised = bearish, cut = bullish; the implied balance (the call on the producers' crude, a surplus or deficit,
  stocks) tighter = bullish, looser = bearish; forecasts left unchanged, or offsetting = neutral.
- **The model call.** ONE call per run and report (role `COT_OIL_REPORT_READ_MODEL`, sonnet tier, tracked by the
  resolver; ceiling `cot_oil_read`; logged to the spend table), verdict line FIRST, then the reason, then the confirm
  line; no tool, no forced tool choice. About
  24 calls a year, under a cent each. Shared by the alert label and the news watch; a read stored OK is reused on a re-run.
- **Mapping.** Bullish is the POSITIVE sign: `news_sign` = +1 on the three oil markets. Stored `surprise_z` = +9 bullish /
  −9 bearish / 0 neutral; WITH / AGAINST by the crowd; **neutral = INLINE** and reads "neutral: no read either way".
- **Where it is stored.** The `fed_read` column / key (no new column), with `kind = "oil_report"`: {`status`, `stance`
  bullish / bearish / neutral, `reason`, `documents`, `sources`, `headlines` (the titles read), `model`, `read_at`,
  `text`, `line`}. The Telegram message prints the full sentence once ("OPEC monthly report read BEARISH from 14 news
  headlines: … The report itself was not read."); each market's line carries the short form.
- **A read that failed is visible and is never "neutral".** `fed_read.status = "not read"` with the error (the feed's
  HTTP code, "only 1 headline(s) …", the model's failure, UNCLEAR, a verdict and reason that disagree), the line "OPEC monthly report not read (…)",
  `label_errors["oil report read OPEC_MOMR"]` / `news_watch.errors[…]` in the audit row (it never pages and never
  blocks the alert), class **UNKNOWN**.

**Friday confirmation:** a market that is a main set up in this report and was not in the report immediately before
it, with a failure day (N1 or C1) between the Wednesday of the report's week and the release day, whose stop has not
since been closed through. (Two reports a week, 2026-12-20: the check runs on each report; the window start is
unchanged, so a Monday report released Wednesday checks that Wednesday only and a Wednesday report released Friday
checks Wednesday to Friday — an open decision, see the 2026-12-20 change-log entry.)
Entry "Sunday open" (or "the next open" in a delayed week), stop = a close beyond the failure day's high / low.
The row stores NO entry price (the open is not known yet; the failure day's close is in `detail`), and is dated the
day the week was first held, so a message retried on a later day updates that row. The check reads this week's
calendar itself (the daily catch-up runs it after the day's calendar read); a failed read is named in the message.
**New install (2026-11-15):** the calendar table holds nothing before its first day, so when the check's window
starts before the earliest stored event date it reads those days from the sources itself — the past US weeks (whole
weeks, same empty-week rule as below), the six central banks, the WASDE dates and the earnings dates — and uses
them for this check only (nothing is stored). A source that cannot be read back is named in the weekly message with
the days ("The Friday check could not read WASDE for 11-11 to 11-16 …"); a refusal earlier in the run sends no
further FXEmpire request. The audit row carries `calendar_backfill` (from, to, stored_from, rows, failed).

**Exit signal in the message:** "left" = was a main set up in the previous report and is not now; "neutral ~50" = the
first report since its last main set up (within 26 calendar weeks, every report in them) that Commercials (stock
indices) or any group (others) is back at 50.

**News watch scoring (2026-11-25, his ruling "news to watch for and what's expectation, once news is here, we assess vs expectation"):**
the judged row's news read, verdict and `strict` are scored against the LINED-UP forecast: the frozen pre-release figure
(`series[].forecast` / `forecast_seen_at`), never the figure the source lists after the release (`forecast_after`). If no
pre-release figure was ever stored the release-day read stands and the card labels it "forecast read after the release". In a mixed event (some series stored, some not) only the stored-forecast series are scored; the others are marked "(not scored: no forecast lined up)".
The card prints the figure it was scored on and, when the after-release figure differs, a second small note; where the alert
label (`mi_cot_alerts.news_class`, release-day read, unchanged) differs, one short line says so (it claims a "release-day forecast" only when a stored forecast exists and the later figure differs; otherwise it says the alert label was a day-level read, since two releases can share a day). A row left `pending` (no bar
at the 17:15 run) is judged again by the next runs within the 7-day window once a bar exists. A watch error never pages; its
count is on the audit summary line ("NEWS WATCH ERRORS n") and the page captions a null `news_watch_asof`.

**News watch (2026-11-25, display only):** his ask — *"What Shapiro does is watch for news failure, so ideally we'll have
news lined up already, so setup or close setup should expand for news to watch for and what's expectation, once news is
here, we assess vs expectation, bullish v bearish, and market action after it"* — makes a set-up or near-set-up card
expandable. Spec and the fork list: `docs/design/cot_news_watch_2026-11-25.md` (a finding, not an owner; THIS section
owns the rules). Table `mi_cot_news_watch`, one row per (session day, event, market), written by the two existing jobs
and read by nothing that alerts, trades or sizes: `detect()`, the alert rule and the Telegram messages are unchanged.
- **Before a release** (every `cot_daily` run, next 7 days, the newest stored COT week; `cot_weekly` rebuilds the same
  rows when it stores a week, with no calendar request): the forecast and prior as the source lists them, and one plain
  sentence written in Python from `news_sign` x the crowd — e.g. "Crowd is SHORT Silver. News that favours the crowd:
  jobs stronger than forecast (payrolls above 82.0K, unemployment below 4.2%) = bearish Silver. Failure to watch for:
  that news, a first move down, then a close UP." The favouring side is `crowd_sign(direction) * news_sign`; a test
  pins that the sentence and `news_class` agree for every mapped pair. Three kinds of event: **A** forecast + crowd read
  (US macro, Fed decision, EIA, earnings), **B** forecast shown, no crowd read (Australian data, other central banks,
  any pair `news_sign` calls ambiguous — NOT upgraded to a read here: that needs a frozen typical-surprise number and a
  mapping from the research), **C** no forecast (WASDE, OPEC+, export sales, RBA minutes). Since 2026-12-13 the Fed
  decision's sentence reads "a hawkish Fed decision (a rate above the 4.25% forecast, or a statement or projections
  tighter than expected)" and the Fed minutes carry a crowd read too (no forecast figure: "Fed minutes that read hawkish").
- **The forecast is frozen at the release:** a read made BEFORE `release_et` that carries a figure refreshes `forecast`
  and stamps `forecast_seen_at` (so the stamp is the LATEST pre-release read, not the first); a blank read never erases;
  a read at or after the release only fills `actual` and keeps the figure then listed apart, as `forecast_after`.
- **After a release** (judged in the 17:15 run, for every set-up or near-set-up market with an event today, alert or not,
  on the week known BEFORE today — the week the alert used): three steps — (1) actual vs forecast -> bullish or bearish
  -> with or against the crowd, (2) the first minute, (3) the close vs the crowd — and a verdict. The news read, first
  minute and close are the SAME values the alert label uses. `strict` = the three-step rule (news favours the crowd, first
  minute their way by more than 0.01 of a day's range, close against); `alerted` = a news alert row exists (the live rule:
  any event + a close against). Both are stored on every row, so the strict-vs-live comparison builds itself, including
  the days no alert fired. `strict` is per EVENT row (two releases on one day are two rows): count a market-day as strict
  when ANY of its rows is, and as alerted when any is (the alert is per market-day). Verdicts: `failure_full`, `failure`, `followed_news`, `against_unread`, `shrugged`,
  `no_failure`, `pending` (table in the design doc §1.3).
- **Extra reads:** one more FXEmpire request a weekday (next week's US page, so a Friday card holds its own figures; its
  trigger rows replace that week's stored ones only when the answer holds one — an empty or failed read is recorded, never
  paged), reused from the Monday refresh on a full-refresh day; a non-US event today adds that country's page for its
  actual; one 1-minute pull per set-up market with a timed event today (shared with the alert label); yfinance earnings
  rows for the tickers involved. They run AFTER the alert path, each part in its own try: a failure is recorded in the
  audit row (`news_watch.errors`) and changes no alert, message or outcome.

**Sources (all free and read-only, except the one model call of the Fed read; federalreserve.gov for the Fed's statement,
projections, minutes and meeting dates since 2026-12-13):** CFTC public reporting API (legacy futures-only; the yearly history zip as the
fallback); Yahoo continuous futures via yfinance for daily and 1-minute bars; FXEmpire's economic calendar for US
macro, EIA, Fed minutes, central-bank decisions and the Australian minutes / jobs / wages (this week re-read every day, three more weeks every Monday); USDA's WASDE
release dates; yfinance earnings dates for NVDA MSFT AAPL AMZN GOOGL META TSLA MU INTC AVGO. Since 2026-11-22 the
same FXEmpire pages also give PCE (US page, re-read every day) and Australian CPI (Australian page, Monday refresh),
and two sources are NOT read from the network: **OPEC+ meetings** are a dated table in the code
(`OPEC_MEETINGS`, each date as announced in an opec.org press release) and **USDA weekly export sales** is a rule
(Thursday 8:30 ET; Friday in a federal-holiday week). Neither schedule could be read by a script on 2026-11-22
(opec.org and www.fas.usda.gov answered 403; two guessed apps.fas.usda.gov paths answered 404).
Since 2026-12-13 the two monthly oil agency reports are dated tables too (`OPEC_MOMR_DATES`, `IEA_OMR_DATES`, each
under its own source string): opec.org and iea.org both answer a script with 403, so the Monday refresh writes the
rows from the tables.
Since 2026-12-01 the FXEmpire US page also gives ISM (`ISM Manufacturing PMI` / `ISM Services PMI` and
`ISM Manufacturing Prices` / `ISM Services Prices`; re-read every day with the rest of the US page).
Since 2026-12-02 this week's Australian page is re-read every day too (one request; the alert label and the news watch
reuse it), stored under the same source label the Monday refresh uses. A failed Australian read is one problem line,
paged after the alerts; it never blocks the US read.
Their rows are written by the Monday refresh (or when the last full refresh is over a week old).

**STANDING STEP — every weekly CMR scoring (operator 2026-11-22: *"yes, we should continually expand our news
failure sources"*).** When a week's issue is scored, list EVERY event he names as a news-failure trigger that our
calendar does not carry (`EVENT_MARKETS` is the list of what it carries), and add each one the same way, that week:
1. Find the source: the exact served name on the FXEmpire page for its country (read it from a stored answer under
   `scripts/probes/` or one polite fetch), else an official schedule, else a dated table or a rule with its source
   named in the code.
2. Add the type: its markets (`EVENT_MARKETS`), its name (`FX_US_TRIGGERS` / `FX_COUNTRY_EVENTS`) and its release
   time (`RELEASE_CONVENTION`).
3. Consensus read ONLY when a frozen typical-surprise number already exists in `~/cmr_lab`
   (`data/event_surprises_components.csv`) and the research's mapping covers the type; otherwise it reads unknown.
   Never fit a new number for the label inside this step.
4. Tests (markets, time, class, the parse from a real answer), a change-log entry here (NEW, trigger = the issue
   date), and the open list below when a source could not be confirmed.
The dated OPEC+ table is part of this step: a test fails (and the weekly refresh records an error) once opec.org's
press releases were last read for a new date more than 21 days ago — the newer of the last past meeting and
`OPEC_CHECKED_ON`. A future date in the table never silences it. Since 2026-12-14 the seven-country monthly meeting
is gone (see the change log), so the stamp, not the next meeting, is what keeps the table read.

**Tables:** `mi_cot_nets_weekly` (CFTC nets cache), `mi_cot_weeks` (one row per REPORT: known_from, message sent),
`mi_cot_index_weekly` (report_date, market, comm, lspec, sspec, setup, close_setup; `lookback_weeks` = the
lookback in calendar weeks), `mi_cot_calendar` (scheduled
events), `mi_cot_alerts` (one row per alert day / market / direction / kind, with entry, stop and the two labels),
`mi_cot_news_watch` (the news watch above: one row per session day / event / market; since 2026-12-06 its
`bond_close` holds the 10-year notes' close on CPI / PCE / ISM prices paid / FOMC rows, display only; since 2026-12-13 its
`fed_read` holds the Fed read on FOMC / FED_MINUTES rows: {status ok | not read, stance, reason, error, documents (what
was read and what was not, per document), sources, model, read_at, text}).

**Failure handling:** one market's error never stops the rest: the readable markets alert and send first. Then any
of these raises AFTER the audit row, which pages: ANY set-up market with no bar today or a failed read (nothing
re-reads it; on a weekday the stock market is shut a market with no bar is a quiet no-bar, a failed read still pages), a CFTC fetch that failed,
a calendar source that failed or refused (news alerts may be blind), an undelivered message, or STALE COT data —
no report stored, or the newest stored report more than 17 days old (the CFTC source can keep answering with old
rows; paged on the first weekday it is too old, then on Mondays while it lasts: a Monday for a report dated Tuesday
or Wednesday, a Friday for one dated Monday). A missing peer only drops out
of the correlation median (`peers_unread` in the audit row). An exception anywhere else still leaves the run's one
audit row (FAILED). An undelivered message is retried on the next run; a re-run never sends the same alert twice.

**An empty calendar answer is a failed read (2026-11-15).** An HTTP-200 answer from FXEmpire is taken as real only
when the body is JSON with a `calendar` list and a `last` flag (both are present even for an empty range). A US
WEEK with no trigger row at all — this week's daily read, or NEXT week's in the Monday refresh — is a failed read:
every real week lists the EIA releases (the weeks of 11-09, 11-16 and 11-23 read whole on 2026-11-15 held 2-3
trigger rows each). The stored rows are kept, the reason is in the audit row, and the run pages through its normal
problems path. The Monday refresh replaces each of the three forward US weeks on its own, and only a week whose
answer holds a trigger row; a far week the source does not list yet (it lists ~2 weeks out) replaces nothing.

**A set-up market with no usable price series (2026-11-15, OJ=F).** On that day Yahoo answered ORANGE JUICE with one bar. A
set-up market whose 3-month daily read holds SOME bars but fewer than 21 sessions (the 20 a reading needs, plus
the day) can never alert, so it does not page: the weekly message names it once ("No usable price data for: …"), the weekly and
daily audit rows list it (`no_price_data`), and the daily job skips it. It stays in the index and the set-up list.
An EMPTY answer is never excused (that is also how a rate-limited read looks): it stays a no-bar and pages. The
rule is judged only when some other series in the same run IS usable — if nothing is, the source is down and the
run pages as before. A usable series that only lacks today's bar still pages.

**A short daily read is asked again first (2026-12-24).** Every daily-bar read that answers with 1-20 bars is
repeated after 15 s, then, if still short, asked as a 6-month request cut back to a 3-month span. A retry answer is
taken only when it is longer than what is held AND reaches at least its newest date; a retry that fails, answers empty
or has lost the newest day changes nothing. An empty or failed FIRST answer is not retried. A ticker that stayed short
is not retried again in that run, and after 3 such tickers no later one is. The pauses are bounded too: once 3 tickers
have waited in a run, a later short ticker is still re-asked, without the pause.
The audit row records every short read under `short_reads` (per ticker: each request with its bar count and first and
last date, or its error; `used` and `recovered`, the retry's own result; `waited` when it was paused for). A separate
later read of a recorded ticker that returns bars is added with `later_read: true` (an empty one is not recorded) and
by itself changes neither `used` nor `recovered`, so a ticker that stayed short keeps one of the 3 places even if a
later read is full. A ticker whose retry had worked and that is short again is retried again, and `used` / `recovered`
then describe that newest retry. A run with no short read has no
such key. A series still short after this is handled as above, with one addition to "some other series IS usable": a
series whose ticker was short on any read in the run so far does not count as that proof, even when the retry read it.
If no series was usable on its first answer, nothing is excused and the run pages as before. Cost, stated: a series
that is still short after the retries is skipped for that market without a page (it is in the audit row); a ticker
that stays short (as OJ=F did on 2026-11-15) is asked three times in every run that reads it, with a 15 s pause unless
3 tickers have already waited, and takes one of the 3 retry places.

**Known limits (state them when reading the alerts):**
- The research alert rates were measured on the newsletter's official index (with its small price adjustment). Live
  uses our rebuilt index without it, so a market within a few points of 5 / 95 can be in or out differently.
- **Close basis (RULED 2026-12-12: 5 pm to 5 pm, see the change log; the 11-15 note below is the history).** Yahoo restates PAST daily closes to a settlement-like
  value, but the newest bar's close is the last trade near 17:00 (ES 11-12: 7615.25 restated vs 7621.75 last trade;
  ZW 584.25 vs 582.50; GC 3885.3 vs 3881.7). So at 17:15 the job compares today's last trade with yesterday's
  settlement, where the research compared settlement with settlement: a market that settled one side of the prior
  close and traded to the other by 17:00 reads the wrong side. Detection is unchanged (a different close source is
  a rule change). The daily audit row now carries `closes` = each set-up market's close and previous close; one
  day's `close` against the next day's `prev_close` is the size of the gap, and how often the sign of the move flips.
- Yahoo bars can be broken (a close or open outside the day's own high-low; seen on Bitcoin and Coffee). The
  research data has the same rows, so they are judged as they come; the alert says "price bar looks broken" and the
  audit row lists `suspect_bars`.
- The calendar comes from FXEmpire, not the official schedules the research used. Measured in the research
  (2023-08 → 2026-11): it carried CPI 39 of 39, PPI 38 of 39, jobs 39 of 39, retail sales 39 of 42, GDP 37 of 40,
  Fed 26 of 26, EIA petroleum 170 of 172, EIA natural gas 169 of 172. It lists a release only a week or two ahead
  (so this week is re-read every day), and on 2026-11-15 it showed no Bank of Canada / RBA / SNB decision rows
  (those three event names are unverified until one appears).
- **OPEC+ meetings are a hand-kept table** (one announced date at a time). An extraordinary meeting, or a date moved
  after the announcement, is not seen until the table is edited. The seven-country monthly meeting and the full
  ministerial meeting are not told apart: every announced date is one OPEC day for crude oil, heating oil, gasoline.
  Since 2026-11-29 the seven consult through the JMMC (every two months), whose dates were not announced: a JMMC
  meeting is in the table only once a date is published, so one can be missed between re-reads.
- **USDA weekly export sales is a rule, not a read.** FAS states: Thursdays 8:30 ET unless a change is announced, and
  Friday when the Monday or the Friday before is a national holiday. INFERRED (not on the FAS page as we read it): a
  holiday on the Tuesday, Wednesday or Thursday also moves it to Friday — Thanksgiving week 2026 gives Fri 11-27, the
  date in his issue; the rule's 2024 output (Fri 06-21, Fri 07-05, Fri 12-27) matches what we recall of that year but
  was not checked against a FAS page. OUR OWN GUESS, from no source: when that Friday is itself a federal holiday
  the rule takes the next working day (first case: New Year's Day, Fri 2027-01-01 → Mon 2027-01-04 — check that
  week against FAS before trusting it). A change FAS announces on its own (a shutdown week) cannot be seen.
- **ISM (2026-12-01).** (1) The prices-paid typical surprise (manufacturing 3.98861, services 3.12654) was computed
  for this change, and the research never mapped prices paid to a direction at all; reading it as inflation is the
  design of 2026-12-01, not a research finding. The headline's numbers and its growth mapping are the research's own.
  (2) Under the inflation mapping prices paid had **no clear read for Copper and Platinum** (and Palladium) until
  2026-12-06 (they now take gold / silver's sign, see that entry; Palladium still has none), and the headline has none
  for stock indices (incl. the Russell), Platinum, Palladium and crypto. (3) The
  research scored ISM days only as extra events, never as a news-failure trigger. (4) The sub-indices (New Orders,
  Employment, Business Activity) are not read. (5) A card built before the source lists a figure for the day shows
  both the manufacturing and the services series name until one carries a figure. (6) An ISM-day alert carries two
  news items that can disagree (headline stronger, prices cooler); each item states its own read, but the ONE
  alert-level label takes "with the crowd" over "against" when both are present (the existing rule for any day
  with two events) — on an ISM day that now happens by construction, so read the items, not the single label.
- **Heating oil on his close list is his discretion (2026-12-06, not built).** Three weeks running he lists heating oil
  as a close long while its Large Specs sit past the close rule's 15 band on HIS OWN published heat-map numbers (all three reports, the latest above 40;
  ours 92 / 46 / 0). The rule cannot reproduce it without moving the band it was fit on
  (11-16 study: a plateau from 15 to 40, and his latest figure is above even that), so heating oil stays off our close list and gets
  no daily watch. A criteria change would need the close-rule study rerun and his sign-off.
- **USDA monthly fats and oils report (2026-12-06) is a rule and an inference.** Which report his 12-01 after-close
  soybean oil trigger was is OUR inference (the NASS Fats and Oils stocks report is the USDA soybean-oil stocks
  release dated that day). Dates follow the first-federal-business-day rule (38 of 40 listed releases; a shutdown
  moves them unseen); the 15:00 ET time is a convention, not stated on the release pages. Its session is the next
  weekday (after the grains close, before 17:00), keyed by its own builder. No forecast: no bullish / bearish read; the
  first-minute label reads no bar (the market is shut at release; the reopen gap he describes is not read).
- **The Fed read (2026-12-13; replaces "FOMC = the rate only", 2026-12-06).** (1) **One labelled day.** The read was
  checked against ONE day with a stated direction (2026-12-09, hawkish) plus public controls; a single case. (2) **The
  press conference is not read** — a statement that reads one way and a press conference that turns it is read on the
  statement. (3) **"Against what was expected" is approximated**: the model sees the rate against its forecast, the
  statement against the PREVIOUS statement and the medians against the PREVIOUS projections; it has no market pricing of
  the rate path, so a hawkish shift the market had fully priced still reads hawkish. (4) The model's answer is a
  judgment: the same documents could read differently after a model release (the role tracks the newest sonnet; the
  stored read is never re-asked). (5) A read that failed at 17:15 is asked again only if THAT day's job is re-run; a later day's run does not
  go back (the row keeps "not read"); (6) rows judged before 2026-12-13 keep their rate-only class and carry no `fed_read` (the export still heads them
  "US Fed decision — rate only, statement not read"). (7) The minutes are cut
  to the policy discussion (30,000 characters at most); the staff reviews are not read. (8) An unscheduled Fed action is
  read only if the calendar source lists it as a rate decision.
- **The monthly oil reports are hand-kept tables (2026-12-13), and the dates were not read off the agency pages
  directly.** Both sites refused a direct read (403 / 402), so each date is the agency's own page as a web search of
  that page returned it on 2026-12-13 (two searches each, the same answer; the IEA weekdays check against the 2027
  calendar in a test). OPEC: 2026-12-14 only — its page listed no 2027 date, so NONE is in the table and the January
  report is not on the watch until someone adds it. IEA: 2027-01-20, 02-12, 03-16, 04-14, 05-13, 06-15 (10:00 Paris);
  July-December 2027 were not listed. A test fails, and the Monday refresh reports a calendar problem, once a table's
  newest date is more than 21 days past (OPEC: from 2027-01-05). A date an agency moves is not seen until the table is
  edited. The OPEC report has no release minute, so its first minute is never read.
- **The oil report read rests on headlines (2026-12-13).** (1) The report is not read; a headline writer's choice of
  angle is the input. (2) On the stored OPEC feed of 2026-11-11 the ten same-day headlines carry output figures and one
  demand level, no revision against the month before — the right answer there is UNCLEAR, so **an OPEC day will often
  read "not read"**; the IEA feed of 2026-12-11 states the revisions outright (2027 supply forecast cut, a smaller
  surplus). (3) The replay is small: three headline sets, three runs each, through the Claude CLI and not the shipped
  client (change log); a wrong stance that is self-consistent is not caught by anything. (4) The feed was reached from a laptop only; the production server's address was
  never tested, and a refusal there reads "not read" with the HTTP code. (5) The search engine picks the headlines; a
  quiet day or a changed feed format gives too few and the read fails rather than guesses. (6) A headline published on
  the day about LAST month's report would be read as today's. (7) The 17:15 run reads once; a later run that day
  reuses an OK read and retries a failed one.
- **FOMC days are a hand-kept table too (2026-12-13).** `FOMC_MEETINGS` holds the 2027 decision days from the Fed's
  meetings page (tentative until confirmed, the page says); FXEmpire's own row lands on the same key. A date the Fed
  moves is not seen until the table is edited (the old row would stay beside FXEmpire's new one). The page labels
  Oct 26-27 2027 a "Monetary Policy Strategy Meeting": it is in the table as a watched day, and reads "Fed statement not
  read" if no statement is posted. Once the last listed day has passed, the Monday refresh pages "add the next year's
  dates".
- **Copper / platinum on rates news (2026-12-06).** They read like gold / silver on US inflation releases (CPI, PPI,
  PCE, ISM prices paid) and the Fed rate; that sign is our reading of his grouping, not a research finding. Copper keeps
  the OPPOSITE sign on growth data (stronger = more demand = bullish), so on a day with both (GDP + PCE, ISM headline +
  prices paid) its two items can point opposite ways and the one alert-level label takes "with the crowd" (11-25:
  stronger GDP bullish copper, hotter PCE bearish copper → the alert reads WITH). Read the items. Platinum has no
  growth read; palladium has no read at all.
- A missed day re-run by the job-recovery sweep holds its Telegram (the sweep's summary names it); it does not run
  the weekly catch-up and leaves the alert rows unmarked.
- A federal-holiday week moves the CFTC release; the daily job picks it up the day it lands.
- **Two reports a week (from 2026-12-16).** The lookback is calendar weeks (his 2026-12-20 ruling), so a window keeps
  its length in time and holds more reports as the twice-weekly ones fill it (gold: 25 reports today, about 49 once
  the whole 24 weeks are twice-weekly). The first two-report week could not tell this from "the last N + 1 reports"
  (the same reports in all 40 markets, 117 of 120 cells vs his numbers either way); the two part from the report
  dated 12-21 on, at first by ONE report (the oldest in the window), so only a cell whose min or max sits on that
  report can tell them apart: a week's total of about 117 may say nothing. The weekly scoring should score his
  column under both rules (the probe's block (d) holds both) and count the cells where they differ. A match that
  falls as the windows fill would mean his workbook counts reports; what to do then is his call, not a defect.
  **First report that can tell them apart (dated 2026-12-21, scored 2026-12-23 vs his 12-23 workbook): calendar weeks.**
  The live rule equals 116 of 120 cells, "the last N + 1 reports" 104. They differ in 15 cells (9 markets): calendar
  weeks is right on 13, counting on 1, neither on 1. The other misses are S&P 500 (a 27-week window would fit this one
  report; ours is 26, which fitted the three before it, so one week changes nothing) and lumber, the standing gap.
  **Second report (dated 2026-12-28, scored vs his 12-30 workbook): calendar weeks again**, 119 of 120 cells against
  108; they differ in 13 cells (10 markets), calendar weeks right on 12, counting on 1 (lumber). S&P 500 matches at 26 weeks.
  His cell values are private: the comparison lives in `~/cmr_lab/scripts/verify_1224/` and `verify_1231/`, never in this repo.
  **Edge, an open decision (13 in the 2026-12-20 entry):** for a report dated Monday or Wednesday the window is
  exactly "dated on or after the report date − 7N days"; the Monday-counts-as-Tuesday rule only ever adds a report to the window of a report dated
  TUESDAY (the Monday report 7N + 1 days back). Under the new schedule a Tuesday date can come back in a holiday week
  (a Wednesday holiday, or a Monday federal holiday if the CFTC then dates that report Tuesday; how it will be
  dated is not known). That window holds one report more than a plain date count wherever a Monday report sits
  7N + 1 days back: no market for a report dated 2027-01-19, coffee and orange juice first on 2027-02-16.
  `tuesday_of` still drives four day-count clocks (the Friday-check window, a report's age, the first run's back-dated known_from, the exit trail's 26 weeks); none
  keys a report.

## Change log

### 2026-12-31 — cleanup, no behaviour change
- Removed the one-off index recompute (`recompute_report_index`, `scripts/cot_recompute_index.py`, their three tests),
  used once on 12-21. The `cot_index_recompute` audit row it wrote stays in prod; nothing writes that event now.
- `build_series` values no longer repeat the report date (it is the key). The two-reports-a-week explanation lives in
  the `cot_family.index_at` docstring.
- Checked by building the index table, exit signals, new set ups, stored weeks, alerts and messages from seeded
  synthetic nets before and after: identical.

### 2026-12-24 — a short daily-bar read is asked again and recorded (cocoa)

**Trigger**: the 17:15 ET runs on the server on 12-23 and 12-24. Cocoa's (CC=F) 3-month daily read came back with
some bars but fewer than 21, so it was treated as a dead ticker (`no_price_data`) and skipped. From another machine the
same function returned 65 bars two hours later on 12-23, and 64 bars minutes later on 12-24. **The cause of the short answer is NOT KNOWN**: the run kept neither
the bar count nor the dates.

**What changed** (`agents/market_intelligence/cot_family.py`): all five daily-bar reads (daily, weekly Friday check,
weekly scan, the news watch's 10-year notes read, the settlement audit) go through `_daily_bars_retried`: the same
request again after 15 s, then a 6-month request cut to 13 weeks; capped, and accepted, as above. A ticker short on
its first answer is no proof that the source is healthy (`_dead_tickers`; `no_price_data` itself is unchanged). Every short read is recorded in
the audit row (`short_reads`), and the fetcher logs the frame's row count against the bars kept, because our own
filter (NaN rows, weekends) could be what makes a series short. This is a retry and a recorder, not a proven fix.

**Type**: read-robustness BUG FIX. No detection rule, threshold, message wording or paging rule moved.

**Evidence**: a single-case trigger (one market), flagged as such: two evenings, CC=F on 12-23 and 12-24. No alert was lost: no event type watches cocoa and it
has no peers. Live check from a laptop on 12-24 (CC=F, CL=F, GC=F, ZN=F): the cut 6-month read and the 3-month read
agreed on every open, high, low and close over their shared dates; the cut one holds one older session more. It was
not run on the server, and none of the four was short when checked. The extra older session changes no reading: a day's
range is taken from the 20 sessions before it, and the days judged are all recent.
OJ=F, the ticker behind the 11-15 rule, has been served in full since (judged closes on the 12-22 and 12-23 runs; 64
bars on 12-24).

**Anticipated effect**: a short answer that is momentary is read on a later attempt and the market is judged as usual;
one that lasts is skipped as before, with `short_reads` showing what each request returned. A healthy run makes the
same price requests as before.

**Reversion-flag**: NEW (a re-read in front of the 2026-11-15 short-series rule; that rule is untouched).

**Status**: built; deploy scope market-agent (no file of this change runs on the execution service). Awaiting field
validation. The next short read in the audit row says whether the retry recovers
it and whether rows were lost in the source or in our filter (server log).

### 2026-12-20 — two CFTC reports a week: every report kept under its own date, the lookback stays in calendar weeks (operator "yes, fix", then "Calendar weeks")

**Trigger**: the 2026-12-20 scoring (`~/cmr_lab/docs/score_week_2026-12-20.md`). From the 12-16 release the CFTC
publishes the futures-only report twice a week (Wednesday: data as of Monday; Friday: data as of Wednesday; CFTC
release schedule page, saved 2026-12-21 04:14 UTC). `build_series` keyed every report by the Tuesday of its week, so
the first pair (reports dated Mon 12-14 and Wed 12-16) collapsed into one slot. Seen live: the Monday report dropped
out of every lookback window; prod's 12-16 index matched his heat map on 99 of 120 cells; soybean oil was a main set up
for us and on the close list for him; the 12-18 run compared report 12-16 with report 12-08 (last week's), called the
set ups new again and stored three Friday alerts (ids 58, 59, 60), one of them for a failure day already alerted on
12-16 (ids 52 and 58).
`load_nets` read with no ORDER BY, so which report won the slot was not guaranteed. His ruling 2026-12-20 on the ask
"keep both weekly releases": "yes, fix". Asked the same day how the lookback is measured, "Count reports" or
"Calendar weeks", he chose **"Calendar weeks"**: L calendar weeks back from the report's real date, both reports
kept, so every lookback keeps the length in time it had.

**What changed** (`agents/market_intelligence/cot_family.py`):
- `build_series` keys each report by its real as-of date, ascending; `load_nets` reads `ORDER BY code, report_date`.
- `index_at` window = L calendar weeks back from the report's real date, every report in them: the reports dated
  from (report date − 7 × L days) through the report date, a Monday report counting as the Tuesday after it at both
  ends (`_window_date`). L per market unchanged. A week a market has no row for is absent; nothing older is pulled in.
  Why the Monday rule: the old code put every report on the Tuesday of its week, which is what made a holiday week's
  Monday report count as that week. Measured on the bare dates, such a Monday report sits 7L + 1 days before a
  Tuesday report and falls out of its window: 39 historical index rows in 21 markets would change (one flag). Putting
  only Monday reports on their Tuesday keeps all of history and never merges the two reports of a week.
- `ensure_week` works on real report dates: the previous report is the one immediately before (the Monday report for a
  Wednesday one), so "new", "left", the close-tier moves and the Friday check all compare with it; a report found
  between the last stored one and the newest is stored under its own date.
- `recompute_report_index` + `scripts/cot_recompute_index.py`: a one-off, dry-run-by-default rewrite of ONE stored
  report's index rows (for report 12-16; below). Removed 2026-12-31 after its one use on 12-21.
- Stale-data page (pager timing only): sent on the first weekday the newest report is too old to use, then on
  Mondays. A report dated Tuesday or Wednesday still gets its first page on a Monday, as before; one dated Monday
  goes too old on a Friday (date + 18 days) and was otherwise unpaged until the Monday after.
- Not changed (not approved): the set-up and close thresholds, every lookback length, the failure-day rules, the
  Friday check's window and age limits, the 17-day carry (still 17 days from the report's own date; decision 7), the
  no-look-ahead rule.
- Not touched, so the deploy stays market-agent only: the comments in `db.py` (the DDL still says "a Tuesday; Monday
  in a holiday week" and `lookback_weeks`) and the `cot_weekly` comment in `scheduler.py` ("ONE paper-chat Telegram
  per report week"). Both files also run on the execution service, and a comment is not worth an execution deploy;
  this file is the owner of what those columns mean (§Tables).

**Type**: bug fix in how reports are keyed. The lookback rule is the one already in force (calendar weeks), now
measured from the report's real date; his ruling keeps it, so no lookback gets shorter or longer in time.

**Evidence** (`scripts/probes/_cot_two_reports_1220/replay.py`, output beside it; old code = `d2ac563d`):
- History, CFTC files 2015-01-06 .. 2026-12-08: 623 reports (617 dated Tuesday, 6 Monday), 22,075 market-reports.
  Old vs new index, set-up flag, close flag, nets, report date: **0 differ**, with and without the two new reports in
  the data. 596 runs replayed (previous report, the "new" main list, the exit signals): **0 differ**. The probe
  re-states those three lines of `ensure_week` itself; it does not call `ensure_week`. For `ensure_week` itself the
  check is the existing suite: its one-report-a-week cases in `tests/test_cot_family.py` (fixture nets) pass on the
  new code with their expected values untouched.
- The pair vs his workbook (`official_index_weekly.csv`, numbers only): report 12-16 vs his 12/18 column — old code
  **99 of 120** cells, new code **117 of 120**; report 12-14 (with 12-16 also held) vs his 12/16 column — **117 of
  120**. The 3 cells left are Dow and Lumber both times (the standing differences; report 12-08 vs his restated 12/11
  column: 115 of 120, unchanged by this fix). These are the 99 / 117 of the lab's scoring.
- The window rules compared on the same data (probe block (d)):

  | Window rule | History rows differing from the old code (of 22,075) | Report 12-16 vs his 12/18 column | Report 12-14 vs his 12/16 column |
  |---|---|---|---|
  | **Built: weeks back from the real date, a Monday report counts as its Tuesday** | **0** | **117 of 120** | **117 of 120** |
  | Bare dates (date ≥ report date − 7L days) | 39 (21 markets, 1 flag) | 117 | 117 |
  | Weeks counted from the Tuesday of the report's week (the lab's 108 row) | 0 | 108 | 117 |
  | Count reports (the last L + 1; built first today, replaced by his ruling) | 0 | 117 | 117 |

  The built rule and "count reports" pick the same reports for both reports of the pair in all 40 markets (each
  window holds L + 1 reports), so every number below is the same under either. They first part on the report dated
  12-21 (calendar weeks: L + 2 reports; count: L + 1).
- Lumber has no row for the weeks of 2023-02-28 and 2023-03-07 (its contract switch). Those weeks are absent from
  its windows: 143 lumber reports (2023-03-14 .. 2025-12-02) are indexed over fewer than its 144 reports, exactly as
  under the old code (0 differ).
- Lists for report 12-16: old code 4 set ups (crude oil, Dow, orange juice, soybean oil) + 4 close; new code 3 set ups
  (crude oil, Dow, orange juice — his 3 exactly) + 5 close (soybean oil moves there, where he has it).
- The two live runs against the stored alert rows (lab export of `mi_cot_alerts`): run 12-16 (report 12-14) calls
  crude oil and Dow new under both codes (alerts 52, 53: unchanged). Run 12-18 (report 12-16): the old code called
  crude oil, Dow and soybean oil new (alerts 58, 59, 60); the new code calls only orange juice new (close in report
  12-14, main in 12-16), so **none of 58 / 59 / 60 would have been written** — 58 repeats 52's failure day, 59 is a
  second Dow confirmation two days after 53, 60 is soybean oil as a main set up it no longer is. Whether orange juice
  would have alerted on 12-18 was not replayed (it needs that day's prices; its ticker has no usable price data).
- Tests: `tests/test_cot_two_reports_1220.py`, 17 cases, run against the old module (`d2ac563d`): 12 fail, 5 pass.
  The 5 that pass are the four one-report-a-week history cases (the old and new windows agree there, which is the
  point) and the known-from case, which pins a rule this change leaves alone. Of the 12 that fail, 10 fail on
  behaviour (both reports kept, read order, the two window cases, the pair's own index rows, a Monday report read
  under its own date, the duplicate alert, both first seen on one day, the exit comparison, and the first recompute
  case, which stops on the old keying before it reaches the function the old module lacks) and 2 only because the
  old module has no `recompute_report_index` (the refusal case and the script case).
  Each rule not built fails a pin of its own (each run once with that rule swapped in): bare dates — the holiday
  Monday cases (`test_cot_family.py` and the history case); weeks from the Tuesday — the two window cases; count
  reports — the every-week Monday + Wednesday case (7 reports in a 3-week window, not 4).
- Limit: ONE two-report week, and on it calendar weeks and "count reports" give the same 117. The data does not
  choose between them; **his ruling does** (he chose the rule that keeps each lookback's length in time, the rule in
  force since 2026-11-15). The exact handling of a Monday report at the window's edge is fixed by history (0 differ),
  not by this one week.

**Anticipated effect**: from the first run after deploy, each report's index holds every report of its L calendar
weeks (L + 2 reports for the report dated 12-21, about 2L + 1 once the window is all twice-weekly); the Friday
run compares with the Monday report, so a set up is called new once and a failure day is alerted once. Index cells
vs his heat map: about 117 of 120 on the first pair (was 99 on 12-16); later reports hold only if his workbook also
counts calendar weeks (Known limits). No change to any number before 2026-12-14. Two messages a week
(as already happened 12-16 and 12-18), each for its own report.

**Stored report 12-16 (not changed by the deploy)** (done 12-21; the script was removed 2026-12-31 after that one
use, so the commands below can no longer be run): its index rows were written 12-18 by the old code. The nets of
both reports are stored. The operator runs, after the market-agent deploy:
`docker exec apollo-market python -m scripts.cot_recompute_index 2026-12-16` (dry run: prints before → after), then
the same with `--write`. Expected: 12 of 40 markets change (Australian Dollar, Canadian Dollar, coffee, copper, cotton,
crude oil, Dow, heating oil, silver, soybean oil, S&P 500, unleaded gas), all by index points only except **soybean
oil: main long 99/3/4 → close long 99/3/6**. It rewrites those `mi_cot_index_weekly` rows and adds one
`cot_index_recompute` audit row; it does not touch `mi_cot_weeks`, the alert rows (52 and 58 stay), the news watch or
Telegram, makes no network request, and a second run changes nothing. Until it is run the daily job reads soybean oil
as a main set up; the next report replaces it either way. Report 12-14's stored rows are expected to be right
already, but that is a local rebuild (old code on data to 12-14 = new code for 12-14 with 12-16 held, every market),
NOT a check of prod's rows: run the dry run with `2026-12-14` first; it should print 0 changes.

**Decisions** (2 and 11 ruled 2026-12-20; the rest are left with the operator, each kept as it was except 13,
which is new with the two-a-week schedule; none changes a threshold):
1. *A week a market has no row for* (lumber, two weeks in 2023) is absent from its window and nothing older is
   pulled in, as before. With calendar weeks this needs no choice; it was one only under "count reports".
2. ✅ **RULED 2026-12-20: "Calendar weeks"** (over "Count reports"). The lookback is L calendar weeks back from the
   report's real date, both reports kept; every lookback keeps the same length in time as before. Built as stated
   under What changed.
3. *Friday-confirmation window.* Still starts the Wednesday of the report's week. A Monday report (released
   Wednesday) is checked on that Wednesday alone; a Wednesday report (released Friday) on Wednesday to Friday, which
   includes its own as-of day. The other reading — from the day after the as-of date — would change which days count.
4. *"Friday confirmation" now also runs on Wednesdays.* A set up that turns main in the Monday report gets the check
   on its Wednesday release (entry "the next open"), as on 12-16. Keep it on both reports, or on the Friday one only?
5. *Exit trail.* "Within 26 weeks" stays 26 calendar weeks (every report in them), not 26 reports.
6. *Message wording.* One message per report; "none this week" and "completed this week" are unchanged.
7. *Day-count clocks unchanged*: the Friday check's 10-day age limit and the first run's 7-day rule still count from
   the Tuesday of the report's week; a new install still back-dates the previous report to the Friday of its week.
   The 17-day carry counts from the report's own date, as it always did: a Monday report is used one day less far
   into the calendar than a Tuesday one, a Wednesday report one day further.
8. *Which report a day uses.* Unchanged rule (known before the day): Thursday and Friday use the Monday report;
   Monday to Wednesday use the Wednesday report.
9. *Alert ids 58, 59 and 60* (the three Friday rows of the 12-18 run; the new code writes none of them) are left in
   the table; removing or marking them is his call. The recompute does not touch them. **Alert 60 (soybean oil, "new
   main set up, enter at the Sunday open", sent 12-18) gets no LEFT line for that call**: with both reports kept soybean
   oil was main 11-10 to 12-01 and on the close list in reports 12-08, 12-14 and 12-16, so from the 12-23 message on
   it shows on the close list only. This holds with or without the recompute (each run rebuilds the trail from the
   nets). A "back to neutral" line can still come, measured from the 12-01 set up. Anyone who acted on alert 60 gets no
   exit line from the system; whether to send a one-off correction is his call.
10. *The Monday report's message can be lost* (behaviour kept from one report a week, where it needed a CFTC outage
    of days). The Wednesday release has two tries, `cot_daily` Wednesday and Thursday 17:15 (a held recovery run
    skips it); Friday's `cot_weekly` then moves on to the Wednesday report. Two cases:
    - the CFTC read failed both days: Friday stores the Monday report with no message, as a backlog report always was;
    - the read worked but the Telegram send failed both days: the Monday report is stored unsent, and any Friday
      alert rows it stored stay unsent for good (only the newest report is retried).
    Either way Friday's message compares with the Monday report, so whatever turned main, LEFT main or reached
    neutral IN the Monday report is never announced, and a set up that turned main there gets no confirmation check.
    Not rare any more: two failed evenings are enough. The alternative is to message every unsent report in order.
11. ✅ **RULED 2026-12-20: keep.** *The stale-data page* also goes on a Friday when the newest report is dated
    Monday (What changed; `_first_stale_weekday`). The reading not taken was Mondays only, which leaves that
    Friday's alerts off with no page.
12. *The exported snapshot* (`scripts/export_cot_snapshot.sql`, display only, not changed): it ranks the stored
    reports by date, so its 13-row history is now 13 reports (about 6.5 weeks) and its "the week before" is the
    previous report (`docs/architecture/cot_snapshot.md` says so; the page's own labels are in portfolio-app2).
13. ⚠ **OPEN, not ruled: a report dated TUESDAY under the two-a-week schedule.** His ruling as worded ("L calendar
    weeks back from the report's real date") is a plain date count. The built rule (a Monday report counts as its
    Tuesday, `_window_date`) equals that count for every report dated Monday or Wednesday, and is REQUIRED before
    2026-12-14 (it is what keeps history identical). For a FUTURE Tuesday-dated report it is the builder's choice:
    where a Monday report exists exactly 7L + 1 days back, the window takes it too, one report more than the plain
    count. A Tuesday date can come back in a holiday week (a Monday federal holiday if the CFTC then dates that
    report Tuesday, or a Wednesday holiday; how it will be dated is not known). When it can bite, from the real
    report dates and each market's L (a Monday report every week from 2026-12-14 assumed): a report dated 2027-01-19
    (MLK week) differs in NO market, because 7L + 1 days back is before 12-14 for every L (the shortest is 8); the
    first is 2027-02-16 (Presidents' Day week: coffee and orange juice, L = 8); each market joins L weeks after
    12-14 (gold, L = 24, from June 2027; the longest, L = 223, in 2031). The fork, for a report dated Tuesday on or after 2026-12-14 (the report being
    scored, not the old one at the far end): (a) keep the Monday rule (as built: one rule, history and future
    alike), or (b) use the plain date count for it. Only a cell whose min or max sits on that one extra report
    differs. (a) is what runs until he rules; a mismatch vs his heat map in such a week is this known choice before
    it is data drift.

**Reversion-flag**: NEW for the report key (first change to it). The window rule is NOT changed in kind: the
2026-11-15 design chose a calendar-week window on Tuesday-normalised dates so that a holiday week's Monday report
counted as its week, and both halves are kept (calendar weeks; a Monday report counts as its Tuesday). The
release-count window was built earlier the same day (`2ea7650a` .. `f471caf0`, never deployed) and is replaced
here on his ruling, before any live run used it; nothing live is reversed. To revert the stale-page timing alone:
drop the `_first_stale_weekday` clause in `_daily_body` (the `elif res["stale"] and ...` line; `run_daily` only
calls it), which leaves Mondays only.

**Status**: shipped, awaiting field validation — deployed Mon 2026-12-21 12:12 ET (prod `ced67d20`, scope
both because the `.env.example` template tripped the market-only scope guard; no orchestrator code changed). Deploy scope: market-agent (no file of this change runs on the execution service).
Awaiting field validation, by the saved CFTC schedule (December releases 23 and 30; January 04*, 06, 08):
- Wed 12-23 (report as of Mon 12-21, the only release that week; `cot_daily` pick-up): shows the window holds both
  12-14 and 12-16 (index vs his numbers at about 117 of 120, not 99) and that the previous report is 12-16. It is
  also the first report whose calendar-week window (L + 2 reports) differs from the last L + 1 reports, by the one
  oldest report: score his column under both rules and count only the cells where the two differ (Known limits). It
  cannot show the same-week comparison.
- Wed 12-30 and Mon 01-04 (reports as of Mon 12-28 and Wed 12-30, the Friday release delayed by the holiday; both via
  `cot_daily`): the first pair in one week — the 01-04 message must compare with the 12-28 report (no set up main in
  both tagged "new", no second Friday alert for one failure day).
- Wed 01-06 and Fri 01-08: the first ordinary Wednesday + Friday pair, the Friday one through `cot_weekly`.
- Would fail if: two reports of one week show one `mi_cot_index_weekly` date, or the second message tags "new" a
  market the first already listed as main.

### 2026-12-14 — the OPEC+ monthly meeting ended; the table guard keys off when opec.org was last read

- **What changed:** OPEC's 29 November 2026 releases ended the seven-country monthly meeting (the seven now consult
  through the JMMC, every two months, next date not given) and set the 43rd ministerial meeting for 6 June 2027.
  That date is added (a Sunday: Monday 2027-06-07's session). The staleness guard measured days since the newest
  past meeting, so with no monthly meeting it would go red on 2026-12-21 with nothing to add; it now measures days
  since the newer of the last past meeting and `OPEC_CHECKED_ON` (2026-12-14), the day the releases were last read.
- **Type:** bug fix in a calendar guard (detection inputs only; no verdict, alert rule or money path changes).
- **Evidence:** opec.org refuses scripted reads; read via news wires and search snippets of the opec.org releases
  628 / 623 of 29 November 2026 (CNBC, Zawya). Single source event, flagged as such.
- **Known limit:** a JMMC meeting date published between re-reads is missed until the next re-read (at most 21 days).
- **Reversal note:** on 2026-12-13 the June date was deliberately left out because adding it would have muted the
  old guard (newest-meeting age) until June. That was the only reason, and the re-key removes it: a future date no
  longer silences the guard. The date counts as one OPEC day for the three oil markets like every announced meeting.


### 2026-12-13 — the OPEC and IEA monthly oil reports are watched news days for the three oil markets
- **Trigger**: the 2026-12-13 newsletter issue named the OPEC monthly report (Mon 12-14) as news to watch for crude oil, which sits on the close list LONG (Commercials 99 / Large 0 / Small 7). The calendar had no event type for it, so 12-14 would have been an ordinary day for crude. Operator 12-13: *"that is the point of sharing CMR, to help refine our process"*; his standing 11-22 ruling: *"we should continually expand our news failure sources"*.
- **What**: two event types, `OPEC_MOMR` and `IEA_OMR`, mapped to crude oil, heating oil and unleaded gas (`EVENT_MARKETS`), sign +1 for a report that reads bullish for oil (`news_sign`, `OIL_REPORT_TYPES`), no forecast (`NO_FORECAST_TYPES`). Two dated tables written by the Monday refresh, each under its own source string (`OPEC_MOMR_DATES` = 2026-12-14; `IEA_OMR_DATES` = 2027-01-20, 02-12, 03-16, 04-14, 05-13, 06-15), a staleness test and the same check at run time (`OIL_REPORT_STALE_DAYS` = 21). IEA rows carry 10:00 Paris converted for the day; OPEC rows carry no release time. Words: `RELEASE_NAMES`, `_NEWS_WORDS`, `WHY_FAMILY` "oil_report", `WHY_CAUSE`, `WHY[("oil_report", "oil")]`, mirrored in `scripts/export_cot_snapshot.sql` (`newsdef`, `whydef`). A row with no read of the report says "no clear read for Crude Oil (the report was not read)".
- **Sources**: Known limits, "The monthly oil reports are hand-kept tables". Neither agency page could be read directly; the dates are each agency's page as returned by a web search of it on 2026-12-13. Left out because no primary source gave them: every OPEC report date in 2027, the IEA dates for July-December 2027, a standing OPEC release minute (wire advisories put past reports anywhere from 11:20 to 13:14 GMT).
- **Evidence**: none from the research — these reports were not N1 triggers there. Single-case, flagged as such: one newsletter mention (12-13). `tests/test_cot_oil_reports.py` runs Monday 12-14 end to end (crude on the close list long, the row written by that run's own refresh, judged the same run).
- **Anticipated effect** (BASELINE: no oil-report row exists; a crude close against the crowd on a report day alerts only if another event or a peer divergence is there): about one more watched day a month per report for the three oil markets while they are set up or close to it; a close against the crowd on such a day alerts (the live rule: any event + a close against). No order, no sizing.
- **Reversion-flag**: NEW.
- **The read** (second commit, same branch): "The oil report read" above — `cot_oil_read.py` (Google News RSS headlines of the day, one model call, verdict first, a fourth answer UNCLEAR, role `COT_OIL_REPORT_READ_MODEL`, ceiling `cot_oil_read`), the Fed read's own path generalised (`READ_TYPES`, `OIL_STANCE_Z`, `_fed_read` branches on the type, `Io.oil_headlines` / `Io.oil_classify`), stored in the existing `fed_read` column with `kind = "oil_report"` (no schema change). Evidence for the read (`scripts/probes/_oil_read_1213/replay.py` + `replay_1213.out`; expectations written before the calls; the shipped prompt and parser, the role's model through the Claude CLI): the shipped fetch run live 12-13 through `Io.oil_headlines` answered 200 for both searches. Round 1 (a prompt with no confirm line): IEA 2026-12-11 (32 headlines) BULLISH 3 of 3 as expected; OPEC 2026-11-11 (10 headlines, output figures only) UNCLEAR 3 of 3 as expected; a live three-headline IEA set of 12-13 (expected BULLISH) opened **"VERDICT: BEARISH" and then reasoned bullish on 2 of 3 runs**. Fix: the confirm line and the floor raised from 3 to 5 headlines. Round 2 (the shipped prompt): 9 of 9 as expected, the thin set included. Single-case sized (three sets), flagged.
- **Status**: built on branch `cot-oil-reports-1213`, not deployed. Deploy scope: the first commit (calendar) is **market-agent** only (`cot_family.py` is not on the execution module list; the export SQL needs the server `git pull`); with the read it is **both && execution** (`shared/llm_models.py`, `shared/output_ceilings.py`, `shared/llm_call_sites.py` are copied into all three images). No schema change.
- **2026-12-20 status (supersedes "not deployed" above)**: ✅ MERGED 12-13 (`8746de40`) and DEPLOYED market-agent 12-14 00:01 ET (#727 part 7, `58b00e01`); the first OPEC day was read live: 12-14 crude row `OPEC_MOMR` read BEARISH from 6 headlines (`f79286d3`). Both are in the prod checkout `da919e84`.
- **Expect** (first live day: OPEC report Mon 2026-12-14, if deployed before the 17:15 run; then IEA Wed 2027-01-20; BASELINE: no such row exists). *Calendar only (first commit deployed alone):* the 17:15 run's calendar refresh writes the `OPEC_MOMR` row for 12-14 (no release time) and the six `IEA_OMR` rows; every oil market that is a set up or close to one (crude oil long on the 12-08 report) gets one judged `mi_cot_news_watch` row for (12-14, OPEC_MOMR), `news_class` UNKNOWN, `fed_read` null, first minute "no release time" (so an OPEC day can reach `failure`, never `failure_full`). *With the read:* the same rows carry `fed_read.kind = "oil_report"`; with the read OK: `status = "ok"`, one stance shared by the day's oil rows, `news_class` WITH / AGAINST / INLINE by it, `headlines` listing what was read, one `cot_oil_read` row in the spend table, `news_watch.fed_read = {"OPEC_MOMR": <stance>}` in the audit row. On an OPEC day `status = "not read"` with "the headlines do not say how the report's forecasts changed" is an EXPECTED outcome (Known limits), and reads UNKNOWN. Unintended, watched together: no page; the alert message still sends; no other market gains a row.
- **Would fail if**: no (12-14, OPEC_MOMR) row exists for crude oil after the Monday run (the calendar did not write it) — the one check that applies to a calendar-only deploy. With the read deployed, also: a row has `fed_read` null (the read was never attempted); or `status = "not read"` with an HTTP code or "only N headline(s)" (the server cannot reach the feed, or the filter is too tight — the read is dead, not unlucky); or `news_class` is INLINE while `fed_read.status` is not ok; or two oil rows of the day carry different stances; or more than one `cot_oil_read` call for the run.
- **Done when**: one OPEC day and one IEA day have each stored a row whose `fed_read` came from a model answer (a stance, or UNCLEAR — not an HTTP or count error), and one stance has been compared once with his own read of that report.

### 2026-12-13 — the Fed decision and the Fed minutes are READ: hawkish / dovish / neutral is the news class (#727 part 6)
- **Ruling** (operator 2026-12-09, `docs/methodology/operator_shared_notes.md` 12-09 entry): *"no, we need actual news to go with the price action. We need to interpret Fed action in this case"*; his ask the same day: *"So it will read Fed minutes and fomc q&a?"*
- **Trigger**: FOMC Wed 12-09. The newsletter took the Australian Dollar long on a news failure (the Fed judged hawkish; AUD and the metals fell first, then closed up). Our rows read the rate only (4.25% vs 4.25% forecast = in line), so all six FOMC rows said "news unread" and could not call it.
- **Why the old read was wrong (not just incomplete)**: a fully priced rate decision is not the news of a Fed day; the news is what the statement and the projections change. Reading "in line" off the rate called a hawkish decision "no read either way". The 12-06 entry named this and left the fix as his call (a paid model call); he made it 12-09.
- **What**: "The Fed read" section above — `cot_fed_read.py` (the federalreserve.gov documents, the statement diff, the projections medians vs the previous ones, the minutes; one model call, verdict first, no forced tool choice; role `COT_FED_READ_MODEL`), `cot_family.fed_news_class` (stance → class through `news_sign`; hawkish = the positive FOMC sign), `news_sign` gives FED_MINUTES the Fed decision's sign, the read applied AFTER the frozen rate read in `judged_watch_row` (so a priced-in decision no longer reads INLINE over it) and in the alert label (`_label`), one call per run shared by both (`_fed_read`), a stored OK read reused. New column `mi_cot_news_watch.fed_read` (JSONB, `ADD COLUMN IF NOT EXISTS` at schema init); the export ships it. Words: the release is "US Fed decision" (the 12-06 "rate only, statement not read" name is gone; a failed read says "Fed statement not read (…)" in the line), `WHY_CAUSE` "a more hawkish / dovish Fed than expected", the minutes get their own words and chain; mirrored in `scripts/export_cot_snapshot.sql` (`newsdef`). Calendar: `FOMC_MEETINGS` = the eight 2027 decision days from the Fed's page (01-27, 03-17, 04-28, 06-09, 07-28, 09-15, 10-27, 11-17), written by the Monday refresh; the table held no 2027 FOMC row before.
- **Press conference**: not read — no dependable same-day text (the transcript PDF landed 8, 13 and 1 days after the last three meetings). Every FOMC row says so.
- **Evidence** (single labelled case, flagged as such): `scripts/probes/_fed_read_1213/replay.py`, outputs in `~/cmr_lab/fed_read_1213/` (expectations written before the calls). Replaying 2026-12-09 on the public documents reads **HAWKISH on 3 of 3 runs** (the 2027 rate median 4.1 → 4.6 leads every reason); pushed through the row with 12-09's tape (first minute 0.34 of a range the crowd's way, a close up) the Australian Dollar row reads `failure_full` (rate-only: `against_unread`) — `tests/test_cot_fed_read.py`. The six FOMC rows prod stored for 12-09 (`scripts/probes/_verify_1209/v727b.out`, `_basis_1212/watch.out`), re-judged with the hawkish read: the five long set ups that closed up (Australian Dollar, copper, gold, platinum, silver) turn from `against_unread` into a news failure, and the short Swiss Franc row from `no_failure` into `shrugged` (the news went against the crowd and it closed the crowd's way anyway) — 6 of 6 rows change. Fed-minutes check: no alert was stored for 2026-11-18, so the hawkish minutes read creates no news failure there to contradict. Days in the Discord file with a stated Fed direction: 1; agreement 1 of 1. Public controls, expectations written first: 2025-09-17 (a cut, employment risks up) reads DOVISH, 2026-09-16 (a hike, medians up) HAWKISH; 2026-10-28 (a hold with two dissents for a hike) and the 2026-11-18 minutes read HAWKISH with no label to score. ⚠ The replay sent the shipped prompt to the role's model through the Claude CLI (no API key on the build machine): the documents, prompt, model id and parser are the shipped ones, the client wrapper was not exercised — the first call through it is the first live Fed day.
- **Anticipated effect** (BASELINE: every FOMC row reads the rate only — INLINE on a priced decision, so a close against the crowd is "news unread"; Fed-minutes rows read UNKNOWN with no sentence): FOMC and Fed-minutes items read bullish / bearish / neutral from the Fed's own words on about 16 days a year; on those days a close against the crowd after news that favoured it now headlines NEWS FAILURE and `strict` can be true; a close against the crowd after news that went against it reads "followed the news". The alert set is unchanged. One model call and 3-5 federalreserve.gov requests per Fed day; the run is 10-20 s longer on those days.
- **Reversion-flag**: REFINEMENT of 2026-12-06 ("the FOMC read says rate only", which left the statement read as his call). To revert: make `_fed_read` return None (the rows then keep the rate-only class and carry no read) and restore the 12-06 name in `RELEASE_NAMES` / `newsdef`; the column and the 2027 dates can stay.
- **Status**: built on branch `cot-fed-read-1213`, not deployed. Deploy scope **both && execution** (`shared/llm_models.py`, `shared/output_ceilings.py`, `shared/llm_call_sites.py` are copied into all three images; `db.py` is on the execution list; the column is added at market-agent boot), plus the server `git pull` for the export SQL. The portfolio-app2 card prints `fed_read.text` only once that repo reads the field.
- **Expect** (first live day: FOMC Wed 2027-01-27; baseline above): all FOMC rows of the day's set-up markets carry `fed_read.status = "ok"` with one stance and the same `read_at`, `documents.statement = "read"`, `documents.projections = "none published for this meeting"` (January has none), `press_conference` not read; `news_class` is WITH / AGAINST / INLINE by each market's sign, never the rate-only INLINE beside a hawkish or dovish read; the run's audit row has `news_watch.fed_read = {"FOMC": <stance>}` and one `cot_fed_read` row in the spend table. Unintended, watched together: no `label_errors` / news-watch error naming "fed read"; no page; the alert message still sends on a failed read. **Would fail if** a row of that day has `fed_read` null, or `status = "not read"`, or a `news_class` of INLINE while `fed_read.stance` is hawkish or dovish, or two rows of the day carry different stances, or the spend table shows more than one `cot_fed_read` call for the run.
- **Done when**: the 2027-01-27 rows carry an OK statement read in prod (DoD 6), the first Fed-minutes day after it (about three weeks later) carries an OK minutes read, and his read of the 01-27 decision is compared once with ours.
- **Limits**: the Known limits entries "The Fed read" and "FOMC days are a hand-kept table" above. Every 2026 document set replayed read hawkish (a hiking year, and the model has no market pricing): whether "hawkish against the previous statement" is the right bar when the market expected it is his call, not settled here.

### 2026-12-12 — every market's close is read 5 pm to 5 pm; next-day audit against the settlement (#727, operator "5pm")
- **Ruling** (operator 2026-12-12, `docs/methodology/operator_shared_notes.md` 12-12 entry): *"5pm"*, then *"we should audit with settlement to see if we're off"*.
- **Why the old read was wrong (not just incomplete)**: the move compared today's 5 pm trade with Yahoo's previous bar, which Yahoo rewrites to the SETTLEMENT overnight — two different clocks — and during a Yahoo roll lag a different contract (wheat 12-03: +1.80 read, −0.38 on one contract). Measured 12-12 (`scripts/probes/_basis_1212/results.md`, N = 792 market-days in 40 markets, 73 judged news rows): 14% of days disagree in direction, 5 of 73 stored verdicts flip; the model reproduces every stored close_z exactly.
- **What**: `close_feat(daily, minutes, day, market)` — the day's close AND the previous session's close from their last 1-minute bar starting 12:30–16:59 ET (the notes keep their 16:45 window, `notes_close_feat`); high / low widen to hold the close; ATR stays the daily one. Used by the daily alerts (N1 and C1, peers too), the news watch, its re-judge and the weekly Friday confirmation. The daily job pulls minutes for every market it reads (`_minutes_for`, 1 s apart, cached for the first-minute label); a failed pull keeps the daily close (`minute_errors`, `close_sources` in the audit row; `closes[m].source`). The Friday check's stop-out test still reads daily closes.
- **Audit (his second ask)**: the next run checks each judged news-watch row of the past 7 days ONCE against its day's settlement-to-settlement move (`mi_cot_news_watch.settle_check` = {settle_close, settle_prev, settle_z, close_z, agrees, contract_mix, checked_at}); `news_watch.settle_audit.disagree` names each disagreement. `contract_mix` = the 5 pm close and the settlement are more than a day's range apart (Yahoo's daily series is another contract): a disagreement there is the roll, not the read. Record only — nothing reads it back.
- **Trigger**: the 12-10 notes "flat" read (one contract's 5 pm vs another's settlement), then the 12-12 family-wide measurement.
- **Evidence (replay of the SHIPPED code)**: `scripts/probes/_basis_1212/replay_shipped.py` → `replay_shipped.json`: `close_feat` on the prod minute archive + Yahoo daily bars, all 73 stored judged news rows since 11-13: every one read on the 5 pm minute basis, and exactly the 5 rows the measurement named flip (russell 12-03 ×2 at −0.04 → +0.01, wheat 12-03 +1.80 → −0.38, copper 12-04 +0.43 → −0.20, swiss franc 12-04 −0.14 → +0.05); none other. Three of the five are near-flat either way.
- **Reversion-flag**: REFINEMENT of 2026-12-11 (the notes' 5 pm-to-5 pm read, extended to every market). To revert: `close_feat` → `features_at` at its call sites (the daily path, `friday_confirmation`, the re-judge); `settle_check` is record-only and can stay.
- **Status**: shipped, awaiting field validation.
- **Limit**: Yahoo's minute series holds ~5 sessions, so the Friday check reads 5 pm closes only that far back (enough for Wednesday–Friday); a market with no minutes (dollar index) stays on the daily bar.
- **Expect** (baseline: every market on the old mixed read; 5 of 73 stored verdicts would flip): the next 17:15 run's audit row has `close_sources["5 pm minute"]` holding nearly every set-up market and its peers, with `minute_errors` empty or a few; its summary line carries "daily-bar closes N" only when the minute read failed somewhere. From the 12-15 run on, `settle_audit` checks every judged row of the day before. Expect disagreement with the settlement on about 1 row in 9: of 792 archived market-days, 5 pm-to-5 pm and settlement-to-settlement disagree in direction on 89 (11%). Of those 89, 60 are near-flat (|z| < 0.2) and 25 are contract mixes; only 13 (1.6%) are clean and not flat. Unintended: the run is ~1 s longer per market read, with no rise in "could not be read" pages. **Would fail if** a set-up market's stored `closes[m].close` / `prev_close` differ from that day's and the previous session's last minute closes at or before 16:59 ET in the prod minute archive (`logs/cot_minutes`); or if `settle_check` stays null on a row judged the day before; or if clean, non-flat disagreements run well above ~2% of rows.
- **Done when**: one week of runs (to 12-18) with the minute read standing and the audit written; the disagreements reviewed once with him (in range or not).

### 2026-12-11 — the 10-year notes' close is read 5 pm to 5 pm from 16:59 ET minute bars (#727 (7), display only)
- **Ruling** (operator 2026-12-10, "5 pm close (Recommended)", `docs/methodology/operator_shared_notes.md` 12-10 entry): verdicts stay on the 5 pm last trade; the one fix is the notes' stored close.
- **Cause (corrected 12-11; the 12-10 "stale daily bar" diagnosis was wrong)**: the stored 12-10 close (106.546875) WAS the 16:59 last trade. Yahoo's ZN=F daily series was still the December contract (ZNZ26) through 12-10 while its 1-minute series was already March (ZNH27); the 12-09 daily close 106.546875 is the December settle (Yahoo rewrites a finished day to its settlement overnight). So 12-10 compared March's 5 pm trade with December's settle and read "flat"; on one contract (March 16:59 to 16:59) the notes rose 106.296875 -> 106.546875. The 12-11 daily bar reads March's price tonight; which contract's settle it becomes is re-checked 12-12. **Re-checked 12-12**: it became the DECEMBER settle (ZN=F 12-11 = ZNZ26.CBT 106.84375; March ZNH27.CBT 106.734375) — Yahoo's daily series is still December through 12-11, so the roll lag is ongoing and the 16:59 minute read is the only one-contract read until it rolls. A defect fix (display only), single-case (12-10).
- **What**: `notes_close_feat` takes BOTH the day's close and the previous session's close from the last 1-minute bar starting 16:45–16:59 ET (the 16:59 bar when present); the ATR stays the daily bars'. Either minute missing, or a failed minute pull (`news_watch.errors["bond minutes"]`), keeps the daily read. `bond_close.close_source` = "16:59 minute" or "daily bar". Nothing reads `bond_close` back; no alert, verdict or Telegram text changes. Replayed on Yahoo 12-11: 12-09 up 0.74, 12-10 up 0.44, 12-11 up 0.19 of a day's range.
- **Known limit**: the minute series rolls too — on its own roll day the two minute closes are different contracts (once a quarter; display only).
- **Open for the family — RULED 12-12 ("5pm", see the 2026-12-12 entry above)**: every market's `close_z` compares today's 5 pm trade (the 17:15 daily bar) with the previous day's SETTLEMENT, every day (12-09 gold read +0.52, settled +0.04), and during a Yahoo roll lag with another contract. Measured 12-12 (`scripts/probes/_basis_1212/results.md`): of 73 stored judged news rows since 11-13, 5 flip against / not against on a 5 pm-to-5 pm basis (one a contract mix, wheat 12-03: +1.80 vs -0.38); across all 792 market-days 14% disagree in direction, most from Yahoo roll lag (15 markets). His call: read every market 5 pm-to-5 pm (rec) or keep.
- **Expect** (baseline 12-10: "flat" from mixed contracts): on the next CPI / PCE / ISM prices / FOMC day `close_source` is "16:59 minute" and close / prev_close equal that day's and the previous session's 16:59 minute closes. **Would fail if** a stored read is "flat" (close = prev_close) on a day the 16:59 closes differ.
- **Reversion**: drop the `notes_close_feat` call (one line) to return to the daily bar.

### 2026-12-06 — heating oil's place on his close list recorded as his discretion (Known limits only, nothing built)

**Trigger**: the 12-06 scoring (`~/cmr_lab/docs/score_week_2026-12-06.md`, gap G3): heating oil is missing from our close
list for the third week. The blind check ran the live close rule on HIS published numbers: it flags 4 of his 5 close
markets and misses only heating oil (Large Specs above the band).

**What**: a Known-limits line. No criterion, band or market changes.

**Evidence**: his own published figures fail the rule (Large Specs past the ≤ 15 band on all three reports, the
latest above the 11-16 study's plateau end of 40). Adding it would be a fit to his discretion, not a rule.

**Anticipated effect**: none (documentation).

**Reversion-flag**: NEW (documentation).

**Status**: built on branch `cot-gaps-1206` (doc only); nothing to deploy.

### 2026-12-06 — the USDA monthly fats and oils report is a watched soybean oil day (11-22 standing word: "we should continually expand our news failure sources")

**Trigger**: his 12-06 issue: a long soybean oil trade at the 12-02 close on a bearish USDA inventory report released
after the grains closed on Tue 12-01 (gap down on the reopen, closed up). We had no row and no alert (the 12-06
news-gap check, gap G5). A single-case trigger, flagged as such.

**What**: type `USDA_FATS_OILS` = the NASS monthly "Fats and Oils: Oilseed Crushings, Production, Consumption and
Stocks" report, soybean oil only, no forecast (kind C: no bullish / bearish read, like export sales and WASDE). Label
"US USDA monthly fats and oils stocks report" (mirrored in `newsdef`). Dates = a rule: the first weekday of the month
that is not a federal holiday; time 15:00 ET by convention; the row's SESSION is the next weekday (after the 14:20 ET
grains close and before the 17:00 bar cut). That keying is set in this type's own builder
(`calendar_rows_from_usda_fats_oils`); `session_date()` and every other type are untouched. Written by the Monday
full refresh (and the Friday check's past reader).

**Evidence**: which report — OUR INFERENCE, medium-high confidence: ESMIS lists a NASS Fats and Oils release dated
2026-12-01 (it carries end-of-month soybean oil stocks); no other USDA soybean-oil stocks release is dated that day
that we know of (NOPA's crush is mid-month). Dates — the rule reproduces 38 of the 40 releases ESMIS lists for
2023-08 .. 2026-12 (`scripts/probes/_cot_gaps_1206/nass_fats_oils_releases.json`); the misses are the 2025 shutdown
(no October release; 11-21 and 12-10). Time — 15:00 ET is NASS's usual slot for it, NOT stated on the pages read:
medium confidence (only the session keying depends on it: anything from 14:20 to 17:00 gives the same session).
Keying: the stored US / Australian answers of 11-17 plus the export-sales, OPEC and WASDE rules give main's 294 rows
exactly, and prod's stored calendar 11-28..12-12 re-keys identically (`tests/test_cot_gaps_1206.py`).

**Anticipated effect**: about one more soybean oil news day a month: a set-up soybean oil market that closes against
the crowd on the session after the report now alerts, labelled "the news had no clear read (a failure by the live rule
only)" — rank 2, under "No failure" in the Daily message — because there is no consensus read (first minute "no bar"),
and the Friday confirmation sees the day. Next one: release Mon 2027-01-04 → session Tue 01-05. No orders, no sizing.

**Reversion-flag**: NEW (additive).

**Status**: deployed 2026-12-06 (b528a3fe, market-agent && execution; verify Wed 12-09 FOMC / Thu 12-10 CPI per PLAN #727); deploy scope market-agent plus a server `git pull` for the
SQL. Rows arrive with the next Monday full refresh after deploy.

### 2026-12-06 — the 10-year notes' close is recorded on inflation / Fed news days (record + display only)

**Trigger**: the 12-06 news-gap check (gap G9): his narrowed reading of a metals / Australian Dollar failure needs
bonds selling off on the inflation news; we recorded no bond reaction at all. Whether to make that a CONDITION of the
failure rule (G6) is his call and is NOT built here.

**What**: on a day with a CPI, PCE, ISM prices paid or FOMC release for any set-up market, the news watch records how
the 10-Year Note (ZN=F) closed that session — `bond_close` {status, move up / down / flat, z in day-ranges, close,
prev_close, text "10-year notes closed down 0.45 of a day's range (yields up)"} — on each judged row of those four
types (new nullable column `mi_cot_news_watch.bond_close`; `ADD COLUMN IF NOT EXISTS` at schema init), and the export
ships it on the news-watch entry. Source (5 pm to 5 pm from 16:59 ET minute bars since 2026-12-11, see that entry): the same `fetch_daily_bars` the family reads for every market; the alert
path's bars are reused when notes are a set-up or a peer that day, else ONE more Yahoo daily read, inside the news
watch (after the alerts are stored and sent). A failed read is recorded (`news_watch.errors.bond`, card "not read"),
never paged. A re-judged pending row keeps the stored value.

**Evidence**: none needed — nothing reads it. `tests/test_cot_gaps_1206.py` flips the notes' close (down vs up) on a CPI
alert day and asserts the alerts, the Telegram text, every news-watch field but `bond_close` and the audit outcome are
identical; a growth day (jobs) carries none and reads no notes.

**Anticipated effect** (BASELINE: no bond field anywhere): judged CPI / PCE / ISM prices / FOMC rows carry the notes'
close; one more Yahoo request on about 4 days a month. Telegram is unchanged. The page shows it only once
portfolio-app2 prints the field (`cot_view.watch_lines`, not in this repo). No orders, no sizing.

**Reversion-flag**: NEW (additive).

**Status**: deployed 2026-12-06 (b528a3fe, market-agent && execution; verify Wed 12-09 FOMC / Thu 12-10 CPI per PLAN #727); deploy scope market-agent AND execution (`db.py` is in
`scripts/exec_loaded_modules.txt`; the column is added at market-agent boot), plus a server `git pull` for the SQL.

### 2026-12-06 — the FOMC read says "rate only — statement not read" (display only)

*(Superseded 2026-12-13: the statement and projections are read; the name is "US Fed decision". Kept as history.)*

**Trigger**: the 12-06 news-gap check (gap G8): for FOMC Wed 12-09 a 25 bp hike is priced in and the statement is what
matters on his reading; our FOMC rows read the rate vs forecast only, so an in-line decision reads "in line" and a
reader could take that as the whole verdict on the day.

**What**: the mechanism was checked first — no existing input reads the statement, the projections or the press
conference (the FOMC type is one series, `Fed Interest Rate Decision`; `cot_family.py` makes no model call). No paid
model call is added. The release name becomes "US Fed rate decision — rate only, statement not read"
(`RELEASE_NAMES`; mirrored in `newsdef` in `scripts/export_cot_snapshot.sql`), so the Telegram item line, the alert
headline, the news-watch sentence, the Friday confirmation's release list and the page's card head all say it. Words
only: the class, z, verdict and the alert rule are unchanged.

**Evidence**: none needed (words). `tests/test_cot_gaps_1206.py`: the release labels of main differ in FOMC only; each
surface carries the words; the classes are main's.

**Anticipated effect** (BASELINE: "US Fed rate decision: the Fed rate 4.25% vs 4.25% forecast → in line with forecast:
no read either way for Gold"): the same line reads "US Fed rate decision — rate only, statement not read: …". Stored
alerts keep the name they were stored with (the export prefers a stored `release`); none were stored for FOMC. No orders, no sizing.

**Reversion-flag**: NEW (words).

**Status**: deployed 2026-12-06 (b528a3fe, market-agent && execution; verify Wed 12-09 FOMC / Thu 12-10 CPI per PLAN #727); deploy scope market-agent plus a server `git pull` for the
SQL. The stored 12-09 watch sentences are rewritten by the next `cot_daily` run.

### 2026-12-06 — copper and platinum read like gold / silver on US inflation news and the Fed rate (single-case reasoning)

**Trigger**: the 12-06 news-gap check (`~/cmr_lab/docs/news_gap_2026-12-06.md`, gap G2, open since 11-30): copper and
platinum are close-list longs this week, both named for FOMC Wed 12-09 and CPI Thu 12-10, and our cards read "no clear
read" for all four rows. His 11-30 and 12-06 issues group the metals (gold, silver, copper, platinum) as one
rates-sensitive long block: rates up on inflation news = bearish metals.

**What**: `news_sign` for copper and platinum on the inflation types (CPI, PPI, PCE, ISM prices paid) and FOMC = −1,
gold / silver's sign (was 0). The why chain is gold's ("lifts US interest rates and the dollar; Copper pays no interest
and is priced in dollars"); platinum gets its own `WHY_GROUP` (its growth sign stays 0, so it cannot share gold's
group). Mirror: `whygrp` / `whydef` in `scripts/export_cot_snapshot.sql`. Not changed: growth data (copper +1 demand,
platinum 0), palladium (0 everywhere), the alert rule, every threshold, the set-up and close-list rules.

**Why they had none**: the research's direction table (`~/cmr_lab/docs/step5e.md` E3, mirrored in
`surprise_rules.py` `mapping`) set copper and platinum to 0 on inflation and the Fed **a priori** ("economics, fixed
now") — no measurement behind it, and step 5e's only platinum control (11-06 payrolls) was AMBIG "only because the
mapping has no view on platinum".

**Evidence**: single-case reasoning, flagged as such — his grouping in two issues plus the economic chain gold already
uses; no backtest. Replay on every stored prod answer (`scripts/probes/_cot_gaps_1206/replay_1204.json`: 39 alerts, 72
watch rows; `tests/test_cot_gaps_1206.py`): every item outside the 10 changed (type, market) pairs re-derives
identically. Contradiction check against his calls: the week he said held **no metals news failure** (12-01..12-04)
gains no failure — 12-03 copper and platinum prices-paid rows move from "no clear read" to "followed the news" (cooler
prices, metals up), 12-01 reads in line. The one day that gains failure headlines is 11-25 (hotter core PCE, z 0.31):
copper and platinum alerts read WITH, as gold and silver already did that day; he named no failure that day — the
same open question as gold / silver (his narrowed bond-reaction rule, G6, his call), not a sign contradiction.

**Anticipated effect** (BASELINE: copper / platinum rows on CPI, PPI, PCE, ISM prices paid and FOMC read
`ambiguous`, no watch sentence, item "no clear read"): those rows read `mapped` with a sentence ("hotter … → bearish
Copper. A failure: that news, a first move down, then a close UP."); the alert SET is unchanged (any event + a close
against still alerts), but the headline (`alert_verdict`) and `strict` change for these pairs — a hot-inflation day
with copper / platinum closing up now reads NEWS FAILURE instead of "no clear read". About 4–5 such release days a
month. No orders, no sizing.

**Reversion-flag**: REFINEMENT of the 2026-11-15 sign table (the research's a-priori 0 for these two markets).

**Status**: deployed 2026-12-06 (b528a3fe, market-agent && execution; verify Wed 12-09 FOMC / Thu 12-10 CPI per PLAN #727); deploy scope market-agent (`cot_family.py` is not in
`scripts/exec_loaded_modules.txt`) plus a server `git pull` for the SQL.

### 2026-12-02 — daily alert reads verdict first (operator: "really hard to pick up what the news failure is")

**What**: display only. The daily message now opens with a summary — `✅ NEWS FAILURE: <markets>`, `✅ CORRELATION
FAILURE: <markets>`, `➖ No failure: <markets>` — and each market block leads with its verdict and the release that made
it ("NEWS FAILURE: bearish news (US ISM PMI), first move down, closed UP"), failures sorted first. The verdict is the
existing `watch_verdict` / `verdict_words` read (`alert_verdict`); no alert rule, threshold or market changed. Below
the headline: close, first minute, buy, stop, the per-release lines, the crowd, then the alert kinds. The "a day's
range" note and the stop rule moved to one footer line.

**Anticipated effect**: same alerts on the same days; a news-day close that only followed the news (Copper 12-01)
now says "No failure" instead of reading like one.

### 2026-12-02 — the missed Australian Dollar alert: Australian page read every day, Australian GDP read bullish / bearish

**Trigger**: Shapiro entered the Australian Dollar long at the 12-02 close on the Australian GDP news failure (Q3 GDP
0.3% vs 0.5% forecast, released 19:30 ET Tue 12-01 = Wednesday's session; it fell, then closed UP). We sent no alert.
Four causes, each verified: (1) the Australian page was read only in the Monday refresh, and the `AU_GDP` type went
live 12-02 12:25 ET, so the stored calendar held no row for the day; (2) Australian figures were never scored against
forecast; (3) a scored figure was keyed to its ET release date (12-01), while the label looks up the session day
(12-02); (4) the Australian and US pages both name their monthly CPI "Inflation Rate MoM", so merging the pages
would have put an Australian number into US CPI. A single-case trigger, flagged as such.

**What**: (a) this week's page of every country that lists a data release (today: Australia) is read every day and
stored under the same source label as the Monday refresh; a failed read is one problem line and never blocks the US
read or the alerts; nothing is asked again after a refusal; an answer listing no event at all keeps the stored rows and
is recorded, not paged. (b) A figure counts only for the types of its own country.
(c) Surprises are keyed by session day (a release at or after 17:00 ET = the next weekday); US releases keep their own
date (checked on the stored US answer: every scored day unchanged). (d) `AU_GDP` gets a consensus read: typical
surprise 0.159326 = sqrt(mean((actual − forecast)²)) over the 13 releases 2023-09-06 .. 2026-09-02
(`scripts/probes/_aud_gdp_1202/au_gdp_history.json`; a test recomputes it), and a sign: stronger Australian growth is
bullish the Australian Dollar, no read for any other market. The words and their mirror in
`scripts/export_cot_snapshot.sql` follow. This replaces the sentence in the entry below that `AU_GDP` carries no
actual-vs-consensus read; Australian CPI, jobs and wages still carry none. No threshold, set-up rule or other market's
mapping changed.

**Evidence**: the day replayed as a test (close-list long: large specs 0, small 17, commercials 100; the real source
row) now alerts "News failure: bearish news (Australia GDP), closed UP"; the same test fails on the old code. The sign
is economic reasoning plus this one case, not a research finding.

**Anticipated effect**: Australian release days are read daily (one more FXEmpire request a weekday); Australian GDP
days (about four a year) are labelled bullish / bearish instead of "no clear read". No orders, no sizing.

### 2026-12-02 — Australian GDP watched for the Australian Dollar (11-22 standing word: "we should continually expand our news failure sources")

**Trigger**: Shapiro in his Discord 2026-12-02, after Australia's Q3 GDP disappointed and AUD reversed up: "up close
today on AUD is a news failure". AUD is a close-long set-up this week; the calendar read Australian jobs, wages, CPI and
the RBA, but no Australian GDP, so this news day was invisible to us. Screenshot kept in `~/cmr_lab` (private).

**What**: type `AU_GDP` = `GDP Growth Rate QoQ` on the australia page only (impact 3; the YoY, chain-price and
component rows are not read), Australian Dollar only, 11:30 Sydney by convention, label "Australia GDP"; the same row
in `scripts/export_cot_snapshot.sql`. Evidence: the stored 2026-11-17 answer has one release (2026-09-02); the US page
never yields AU_GDP. Like AU_CPI it carries no actual-vs-consensus read, so its news label reads "unknown".

**Anticipated effect**: about four more Australian Dollar news days a year (quarterly). No orders, no sizing. A
single-case trigger (one Discord call), flagged as such; the type only adds a watched day, it changes no criterion.

### 2026-12-01 — ISM watched: headline PMI (growth) and prices paid (inflation), manufacturing and services (operator "let's add ism now")

**Trigger**: his 11-30 issue named ISM prices paid as the news-failure check for nine set-up markets (Gold, Silver,
Platinum, 10-Year Notes, Australian Dollar, Copper, Russell, Japanese Yen, Swiss Franc); the calendar had no ISM
type (the 12-01 news-gap check: the biggest gap). His word 12-01: "let's add ism now", under the 11-22 standing word
("we should continually expand our news failure sources").

**What**: two event types on every ISM release day, both for the US macro markets (the same list as CPI), 10:00 ET:
- `ISM` = `ISM Manufacturing PMI` / `ISM Services PMI`, read as GROWTH (signed like jobs / retail sales / GDP).
- `ISM_PRICES` = `ISM Manufacturing Prices` / `ISM Services Prices`, read as INFLATION (signed like CPI / PCE).
- Two types, not one, so a strong headline and cool prices are never averaged into one number. Manufacturing (1st
  business day) and Services (3rd) map to the same two types; each day's number comes from its own series only, and a
  card lists only that day's series (`own_day_series`, scoped to these two types; every other card is unchanged).
- Words: "US ISM PMI" / "US ISM prices paid", the four series labels, the reason chain (`WHY_CAUSE`) and the same
  rows in `scripts/export_cot_snapshot.sql`.

**Evidence**: no detection threshold changes; a calendar addition.
- Names and time: the stored FXEmpire answer of 2026-11-17 (`scripts/probes/_cot_events_1117/united-states.json`)
  holds 4 manufacturing + 4 services releases (2026-08-03 → 2026-11-04), all 10:00 ET; the research cache holds 40
  releases of each of the four series (2023-08-01 → 2026-11-04), all 10:00 ET, every one with a forecast. No new fetch.
- Typical surprise (root mean square of actual − forecast, 40 releases each): headline manufacturing 1.19363 and
  services 1.63684 — already frozen in `~/cmr_lab/data/event_surprises_components.csv` (types `ISM_MFG` /
  `ISM_SERV`), recomputed equal. Prices paid manufacturing 3.98861 and services 3.12654 — **computed on 2026-12-01**
  from the same cached answers with the same formula (`~/cmr_lab/data/ism_prices_surprises_components.csv`).
  ⚠ That is a departure from STANDING STEP item 3 ("never fit a new number for the label inside this step"), made on
  the design given with his 12-01 word; it is one fixed number per series, not tuned against any outcome.
- Mapping: the research's `surprise_rules.py` GROW set holds the ISM headline; prices paid is in neither of its sets.
- A test recomputes all four numbers from the cache where the lab is present, and pins them everywhere else.

**Anticipated effect** (alerts only; no orders, no sizing). The alert rule itself is untouched, but like PCE this is
not display-only in effect:
- **About two more news days a month for every US macro market** (stock indices, bonds, currencies, metals, crypto):
  a set-up market that closes against the crowd on an ISM day now alerts as a news failure, and the Friday
  confirmation sees the same days. Both types sit on the same day, so it is two days a month, not four.
- Each such alert and watch card carries two ISM news items (headline and prices paid), each with its own read.
- Existing event types are unchanged. Two existing tests changed on purpose: `test_market_table_is_whole` now expects
  `ISM` / `ISM_PRICES` (the research's `ISM_MFG` / `ISM_SERV` names stay absent), and
  `test_calendar_rows_take_exact_names_only` used `ISM Manufacturing PMI` as a "not read" example — now
  `ISM Manufacturing New Orders`.

**Known limits**: see the ISM entry under Known limits (prices paid has no clear read for Copper and Platinum; the
prices-paid number and mapping are new, not the research's).

**Reversion-flag**: NEW (additive; the existing events are untouched).

**Status**: deployed (live on prod by 2026-12-06, b528a3fe); deploy scope market-agent. ISM comes with the daily read of
the US page (no full refresh needed). Services for November is Thu 2026-12-03 10:00 ET.

### 2026-11-27 — news lines say whose release, the figures and why (operator: "what GDP, US GDP or Australia GDP, why is it bearish ... compare to what")

**Trigger**: his 11-27 screenshot of the 11-25 SILVER and NEW ZEALAND DOLLAR tiles reading "GDP bearish Silver" with no
country, figure or reason. His 11-25 ruling stands: state the fact, read it bullish / bearish for the asset, the crowd named once.

**Evidence**: none needed — words only. `news_sign`, `SURPRISE_COMPONENTS`, `news_class`, `detect()`, the alert rule and
every threshold are unchanged; the chain is derived from the same sign. Checked on the 11-25 FXEmpire rows
(`scripts/probes/_cot_newswatch_design_1125/nw_fx_1123_1206.json`): GDP 4.3% vs 3.5% gives z 2.954, the stored value; PCE
z 0.312 comes from core PCE y/y 3.3% vs 3.2% alone (the other three on forecast), which the line now shows.

**Anticipated effect** (BASELINE: "GDP: growth stronger than forecast (GDP Growth Rate QoQ 2nd Est 4.3% vs 3.5%) = bearish
Silver" in Telegram; "GDP bearish Silver" on the page): Telegram, `detail.news[]`, the news-watch sentence and the page
print the release with its period, the figures and the chain. Old alerts (the 14 in the 11-26 snapshot) get country,
release and why from the nightly export, and NO figures: the job never stored them (except the nine 11-25 alerts, see the review fixes below) (`detail.news[]` held only event / z /
class / first minute and no news-watch row exists for 11-25). One more FXEmpire read per run only on a day a set-up market
alerts on a non-US release, and the news watch reuses it (no new request on those days in total).

**Review fixes (same day)**: US GDP prints as "GDP q/q annualized" (FXEmpire's US quarterly rate is the annual pace: 4.3%
is not 4.3% in one quarter). "Previous" is the source's `revised` figure when it lists one (11-25 PCE y/y: previous 3.7%,
revised 3.6% → 3.6%), on the alert and on the news-watch card (a revision arriving with the release replaces the stored
previous). A figure's own word is not repeated before a chain that opens with it ("4.3% vs 3.5% forecast → stronger US
growth ...", not ": stronger → stronger ..."); when the figures came out different ways (CPI m/m hotter, y/y cooler) each
keeps its word and the chain reads "on balance hotter US inflation ...". The nine 11-25 alerts CAN get their figures (built, not yet run on prod): the raw
11-25 rows survive in the probe file above and reproduce every stored class and z (16 of 16 items), so
`cot_family.fill_news_item_from_fx` rebuilds country / release / series from them (refusing any item they do not
reproduce) and `scripts/probes/_cot_newsfacts_backfill_1127/backfill_1125.sql` writes them (stored keys win; `why` stays
the export's; aborts unless 9 alerts / 16 items change; dry-run on a local Postgres 16: 9 / 16, a rerun changes nothing,
a tampered z aborts).

**Reversion-flag**: NEW (additive words). **Status**: deployed (live on prod by 2026-12-06, b528a3fe); scope `market-agent` only (`cot_family.py` is
not in `scripts/exec_loaded_modules.txt`; `db.py` untouched) plus a server `git pull` for the SQL, then a portfolio-app2 push.

### 2026-11-25 — news watch: each set-up card lists the news to watch for and its verdict (operator "Ok", display only)

**Trigger**: his 11-25 ask quoted under "News watch" above, plus his "Ok" to testing the design doc's stricter
news-failure rule (news favours the crowd, first reaction the crowd's way, close against) against the live looser one.

**Evidence**: none needed — display and labels only; no detection criterion, threshold or alert rule changes, so no
backtest. The forecast figures come from the same FXEmpire rows the job already read and threw away (read 2026-11-25:
NFP Fri 12-04 lists 82.0K / 4.2% nine days ahead; EIA stock figures were blank a week ahead).

**Anticipated effect** (BASELINE: no `news_watch` key in the snapshot, set-up cards do not expand, a news day with no
alert stores nothing, forecasts are never stored): cards of markets with an event in the window expand to the forecast and
the sentence; judged rows exist for no-alert days too; `detect()`, `_alert_row`, the messages and every threshold are
byte-identical; the added requests are listed under "Extra reads". EXPECT / DONE-WHEN / WOULD-FAIL-IF: design doc §5.

**Reversion-flag**: NEW (additive). Not deployed at the time of writing; scope `market-agent` AND `execution` (`db.py` is in
`scripts/exec_loaded_modules.txt`, so a market-agent-only deploy leaves the execution service on the old `db.py`; the table is
created by `initialize_schema()` at market-agent boot), then a portfolio-app2 push.
**2026-12-20 status (supersedes "Not deployed at the time of writing" above)**: ✅ DEPLOYED 2026-11-25 21:15 ET window on his "Go, all of it" (#735, market-agent + execution; `4477014e`, `7cd8c9d6` in the prod checkout `da919e84`); the 12-04 jobs-report day was judged on the card (`docs/task_closes.md` #735).

### 2026-11-22 — four more watched news events: PCE, Australian CPI, OPEC+ meetings, USDA weekly export sales (operator "yes, we should continually expand our news failure sources")

**Trigger**: his 11-22 issue named four events our calendar did not carry — US PCE (11-25), Australian CPI (11-24
evening ET), the OPEC+ meeting (11-29) and USDA weekly export sales for Soybean Oil (11-27). His ruling the same day:
keep expanding the sources (the STANDING STEP under "Sources" above).

**Evidence**: no detection threshold changes; these are calendar additions.
- PCE: `PCE Price Index MoM` on the FXEmpire US page — 4 rows = 4 releases in the stored answer of 2026-11-17
  (`scripts/probes/_cot_events_1117/united-states.json`, 2026-07-20 to 2026-11-20), all 8:30 ET. One fresh read of
  the US week of 11-23 (2026-11-22) lists it for Wed 11-25 at 8:30 ET, forecast 0.3%, and lists no export sales or
  OPEC row. The Australian page was not re-read. Consensus read: the research already holds a frozen typical surprise for the four PCE price series
  (`~/cmr_lab/data/event_surprises_components.csv`, 39 releases 2023-08-31 → 2026-10-29: 0.0531085 / 0.0599145 /
  0.0767948 / 0.0800641) and maps PCE with CPI and PPI (`surprise_rules.py` INFL), so PCE is read like CPI.
  ⚠ The research did NOT count PCE as a news-failure trigger (it scored PCE days only as extra events); this adds it
  on his issue, not on that study.
- Australian CPI: `Inflation Rate MoM` on the Australian page (same stored answer: 4 releases, 11:30 Sydney; the
  quarterly rows come out the same day). No frozen typical surprise exists: unknown.
- OPEC+: opec.org answered 403 to a script. One announced date, 2026-11-29, from the opec.org press release of
  1 November 2026 ("The next meeting will be held on 29 November 2026",
  https://www.opec.org/pr-detail/620-1-november-2026.html). A Sunday meeting is Monday's session (11-30).
- USDA weekly export sales: www.fas.usda.gov answered 403 to a script; a rule (see Known limits for what is stated,
  what is inferred and what is our own guess). His issue named it for Soybean Oil only; Soybeans, Soybean Meal, Corn
  and Wheat are added because the same report covers them.

**Anticipated effect** (alerts only; no orders, no sizing):
- **Every Thursday (Friday in a holiday week) becomes a news day for five grain markets** — the largest change: a
  set-up grain market that closes against the crowd on that day now alerts as a news failure (before: only on
  WASDE days, about one a month, or through its peers).
- PCE: about one more news day a month for every US macro market (stock indices, bonds, currencies, metals, crypto).
- Australian CPI: about one more Australian Dollar news day a month. OPEC+: about one more a month for crude oil,
  heating oil and gasoline, on the dates in the table.
- The Friday confirmation sees the same extra news days.
- Existing event types are unchanged. Four existing tests changed on purpose: (1) `test_market_table_is_whole` no
  longer forbids a PCE type (ISM still forbidden); (2) `test_calendar_rows_take_exact_names_only` used
  `PCE Price Index MoM` as its "not read" example — now `PCE Prices QoQ Adv`; (3) the first-run Friday check names
  Thu 11-05 as "WASDE, USDA EXPORTS"; (4) a WASDE-blind first run still finds that Thursday through the export
  sales rule (one Friday alert where there was none).

**Reversion-flag**: NEW (additive; the existing events are untouched).

**Status**: deployed (live on prod by 2026-12-06, b528a3fe); deploy scope market-agent. The OPEC+, export sales and
Australian CPI rows are written by the next full calendar refresh (Monday's 17:15 run, before that day's alerts are
judged); PCE comes with the daily read. So this week's Australian CPI (session Wed 11-25) and export sales (Fri 11-27)
are watched only if it is deployed before Mon 11-23 17:15 ET; PCE needs it before Wed 11-25 17:15 ET.

### 2026-11-17 — four more watched news events: Fed minutes, RBA minutes, Australian jobs, Australian wages (operator "go")

**Trigger**: his 11-16 issue named RBA minutes, Australian wages, Fed minutes and Australian employment as
news-failure triggers for AUD; our calendar watched rate decisions only.

**Evidence**: names read from the live FXEmpire answers 2026-11-17 (`scripts/probes/_cot_events_1117/`, 2026-07-20 to
2026-11-20): `FOMC Minutes` (US page, 3 releases, 14:00 ET), `RBA Meeting Minutes` (3), `Employment Change` (5, one
row per release; the Full Time / Part Time / Unemployment / Participation rows are not read) and `Wage Price Index
QoQ` (2; the YoY row is not read), all on the australia page already read for the RBA decision. Types FED_MINUTES
(same markets as the other US macro types), RBA_MINUTES / AU_JOBS / AU_WAGES (Australian Dollar). Release times by
convention: 14:00 New York, 11:30 Sydney. The country map is now name -> type per country; existing types unchanged.

**Anticipated effect**: news alerts on Australian Dollar rise on the roughly 3 AU release days a month beyond the RBA
decision, and the Fed-minutes day (~8 a year) is a news day for every US macro market. These types carry no
actual-vs-consensus read, so their news label reads "unknown". No orders, no sizing.

**Reversion-flag**: NEW (additive; the existing events are untouched).

**Status**: built; deploy scope market-agent.

### 2026-11-16 — close-to-a-set-up rule rebuilt from his own definition (operator "ok")

**Trigger**: he asked why Natural Gas was not a close set up (Shapiro on Discord 11-16: "close set up"); the alert
listed 0 of his 9 close set ups for the 11-10 report. He then shared the heat-map footnote and ruled "specs shouldn't
be opposite of max".

**Evidence**: `~/cmr_lab/docs/close_rule_study.md` (pre-registered time split, frozen before scoring: fit 2024-03 →
2025-12, 73 issues; holdout 2026, 42 issues; 135 candidates; blind re-computation matched). On the prod (pre-algo)
index, 2026 holdout: old rule catches 20% of his close list (84% of flags on his lists, 2.0 a week); new rule 78% /
92% / 6.8 a week. Large Specs cutoff is a plateau from 15 to 40. Counting 4 off-schedule issues that can never be
scored lowers recall a few points for every rule. The 11-10 week on prod: main list identical to his (5 of 5); close
7 of his 9 (misses Euro, Commercials 94; Heating Oil, Large Specs 19), 1 extra (Platinum).

**Anticipated effect**: the weekly message's close list grows from ~2 to ~7 markets a week and matches his; the daily
job watches those markets too, so news / correlation-failure alerts on close-list markets rise in proportion. No
orders, no sizing. Unintended: more daily bar reads (a dead ticker on a newly listed market pages).

**Reversion-flag**: NEW (replaces the research-approximate "both speculators ≤ 15 / ≥ 85" close rule).

**Status**: built; deploy scope market-agent.

### 2026-11-15 — review fixes: empty calendar answers, the first-run Friday check, a dead price ticker

**Trigger**: verified review findings 2026-11-15 (before the first live Monday run).

**Evidence**: BUG FIXES, not criteria changes — the index window, rounding, lookbacks, contract codes and the feed A
thresholds are untouched. (1) A 200 answer with an empty or renamed body was read as "no events" and deleted the
stored future US rows. (2) On the first run the Friday check could not see last week's news days (the 11-10 report
lands Mon 11-16: its window is Wed 11-11 → Mon 11-16 and the table starts 11-16). (3) OJ=F serves one bar, so a set
up in ORANGE JUICE would have paged every day. Each has a test that fails on the old code
(`tests/test_cot_family.py`, "review fixes 2026-11-15").

**Anticipated effect**: no change on a normal day. A broken calendar answer now pages instead of silently blinding
the news alerts; Monday 11-16's weekly message either carries last week's news failure days or says which days it
could not read; ORANGE JUICE is named in the weekly message and never pages.

**Reversion-flag**: NEW.

**Status**: deployed 2026-11-15 `3af0b701` (market-agent then execution); live since the 11-16 catch-up run.

### 2026-11-15 — live alerts added, no orders (operator "Go")

**Trigger**: his ruling 2026-11-15 — live alerts for the family so the weekly newsletter can score them forward; no orders.

**Evidence**: the live index code reproduces all 120 cells (40 markets x 3 groups) of the 2026-11-03 report from CFTC
data fetched live; feed A, the Friday rule and the two label rules are the research's, unchanged (see Findings). Not a
criteria change — nothing trades. A dry run on real data for 2026-11-09..13 gave 2 alerts (Nasdaq and Wheat on
the 11-10 CPI / WASDE day).

**Review fixes, same day (before any deploy)**: stale COT data pages; any unread set-up market pages after the
others alert; a backlog report is known from the day it lands (back-dating only on the first run); the Friday check
reads the calendar itself and says when it could not; a Friday row stores no entry price and keeps one row across
a retry; broken bars are flagged; the audit row carries the closes that measure the last-trade-vs-settlement gap
(left open, see Known limits).

**Anticipated effect**: one message every Friday evening; about 12 daily alert rows a month if live matches the
research rate (it was measured on the official index, so expect a difference); nothing in the main chat.

**Reversion-flag**: NEW.

**Status**: deployed 2026-11-15 `3af0b701`; first live run 11-16 (`cot_daily` catch-up, 40 markets stored). To revert: remove the two `add_job` blocks in `scheduler.py`; the tables are inert.

### 2026-11-15 — family created (operator)
- Trigger: his words above. Evidence: the research in `~/cmr_lab/docs/` (method.md, index_rebuild.md, step5*.md).
- Nothing runs; no detector, no alerts, no orders.

## Data — 1-minute archive
- What: once a week, one gzip CSV of free 1-minute futures bars (extended hours included; columns market,ticker,ts_et,o,h,l,c,v; timestamps in ET) for every COT market. The ticker list is DERIVED from the family's own market table (`cot_family.MARKETS`), and the pull and the ET conversion are `cot_family`'s (`fetch_minute_frame`, `et_index`) — no second copy. Since 2026-11-15 that means: the dollar index is IN (DX-Y.NYB does serve 1-minute bars — 8,003 rows over 8 days that day; the earlier "no 1-minute history" note was wrong), and OATS (ZO=F) is OUT (the CFTC no longer reports it, so it has no index and no alert to test; 1-minute history not saved cannot be recovered later — say so if oats is wanted back). OPEN: the alerts' first-minute label still skips the dollar index (`NO_MINUTE_BARS`), on the same wrong note; left as is until ruled.
- Where: `/app/logs/cot_minutes/<run_date_ET>.csv.gz` (bind-mounted host dir, survives deploys). Code: `agents/market_intelligence/cot_minutes_archive.py`. Each run fetches the last 8 days, so files overlap; dedupe on (market, ts_et) at read time.
- Schedule: Saturdays 10:00 ET, intelligence-owned, one audit row per run (`cot_minutes_archive`); a run where every ticker fails pages.
- Why: yfinance keeps only ~30 days of 1-minute history; the first-tick news-failure rule needs a true 1-minute test later. Read-only data; no detector, no alerts, no orders.
- Stock / ETF bars (e.g. 1-minute ETF proxies) for this research: `fetch_bars` in `agents/market_intelligence/research_data.py`, run from the market container — it reads Alpaca through apollo-execution's read-only `POST /data/bars` (`docs/architecture/dual_account.md` §Research market data).

### 2026-11-15 — 1-minute archive job added (operator "Go")
- Weekly save of 1-minute futures bars so the first-tick test can run later. Nothing trades off it.
