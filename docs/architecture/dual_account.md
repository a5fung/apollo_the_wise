# Dual-Account Architecture (#66, 2026-05-10)

> SSoT for the two-Alpaca-account routing layer. Moved verbatim from CLAUDE.md
> 2026-07-16 (#417 doc-backfill) — update THIS file in the same commit as any
> code change (stale SSoT is worse than none). The 3 correctness invariants
> stay inline in CLAUDE.md; everything here is the full detail.

**One Apollo container, two Alpaca accounts** (paper + live), routed per-strategy via `mi_strategies.phase`:

| phase | live_real_enabled | account_mode | Submit destination |
|---|---|---|---|
| shadow | – | (n/a) | No submit; audit telemetry only |
| paper | – | paper | Alpaca paper account (real fills, fake $) |
| live | False | live | 🟡 STAGED-PAPER Telegram proposal; no auto-submit |
| live | True | live | Alpaca live account (real fills, real $) |

**Moving between phases.** Up is HUMAN: the Sunday review flags ✓-eligible from the row's
`promotion_thresholds` (`strategies/promotion.py`) and the operator runs `/strategy <id>
promote`; down is `/strategy <id> demote` (`constants.DEMOTE_TO`, live→paper→shadow — the one
rung map the ladder's Demote button steps by too). Both go through the ONE phase writer, `strategies/registry.update_strategy`, and write
a `strategy_phase_change` audit row — that row trail is the phase history today. `deprecated`
is terminal (#424) and is set only by the boot migration in `db._seed_strategies_registry`.
**Who can move one (his ruling 2026-11-07, verbatim "Close it"; built #312 round 3):** ONLY his
TYPED `/strategy <id> promote|demote|enable|disable` or his tokenized Demote button (§Demotion
below) — never the chat assistant. Mechanism: the typed path is a `CommandHandler`
(`channels/telegram.py::_dispatch_market_slash`, which bypasses the LLM) and stamps the request
`context.origin = "operator_command"` (`shared.models.ORIGIN_OPERATOR_COMMAND`); the
orchestrator's `call_market_agent` tool (`core/orchestrator.py::_call_sub_agent`) ALWAYS
overwrites the origin to `"chat_tool"` — the LLM writes `context` itself, so a value it supplies
(a forged operator marker included) is never trusted; and `strategies/telegram.py::
handle_strategy_action`, the only entry to the three writers (`_do_promote`, `_do_demote`,
`_do_enable_disable`), refuses every mutation whose origin is not the operator marker — a missing
marker is refused too (default deny): nothing moves, the answer is "strategy changes need your
typed /strategy command or the page button", and a `strategy_command_refused` audit row is written
(strategy, action, origin, user). The read-only `/strategy` and `/strategy <id>` views stay open
to the chat route, and so does the usage text — only a REAL action (`enable|disable|promote|demote`)
is refused; `strategy magna53 stats` gets the usage text and no refusal row (final review, finding 6).
So a plain "demote magna53" typed to the bot — which goes through the LLM —
is now refused; the same words as `/strategy magna53 demote` move it. Pinned by
`tests/test_312_strategy_command_origin.py` (the real `_dispatch_tool` → `execute_task` path,
every action the module knows, in all three text forms, a forged marker included; the typed
CommandHandler path still moving; the writers and their callers DERIVED by AST — EVERY
`update_strategy` call in the codebase is one of four: the typed promote / demote / enable-disable
and the button handler, `tests/test_312_ladder_act_step.py`).

**The three commands that touch live trade state (his ruling 2026-11-07, "Ok but let's put it for
tmr", to the rec; built #312 round 4):** `/resume` (lifts the real-money trading halt), `/partialnow
TICKER [CONFIRM]` (sells a third of a filled position on whichever account holds it, live included)
and `/timestop TICKER` (exits a 9M Day 2 position) act on his TYPED command only — the SAME origin
marker, checked inside each handler in `agents/market_intelligence/agent.py` by
`_refuse_unless_typed` once the request names an action (`/resume` and the bare word `resume` both
reach `_handle_pause_command`; a ticker names the exit). Through the chat route each answers
"Not done — this needs your typed /resume command. The chat assistant cannot lift the real-money
trading halt; nothing was changed." (its own verb per command), changes nothing — the halt is not
touched, no position is even read — and writes one `operator_command_refused` audit row (command,
task, origin, user). **`/pause` stays open to the chat route** — halting can only STOP real money
moving, the safe direction. A bare `/partialnow` or `/timestop` (no ticker) is not an action: the
usage text, no refusal row. Pinned by `tests/test_312_operator_command_origin.py` (the four texts
through the real `_dispatch_tool`, a forged marker included; the typed path still resuming /
selling / exiting; `/pause` and `pause` through chat still halting). Left as they were, outside the
ruling's words: `/syncnow` (a DB↔Alpaca position reconcile behind the #137 guard) and every
read-only command.

**Demotion — the ladder's downward direction (ADR 0022 §1 L2, #312: the nightly read built DARK
2026-10-15, HIS act step built 2026-11-07).** `agents/market_intelligence/ladder_watchdog.py`, job
`ladder_watchdog` 16:17 ET mon-fri. Every night, for each ENABLED strategy at `paper` or `live`, on
the book its phase resolves to, it computes the four signed M1f demotion triggers (6 consecutive
losses · trailing-20 expectancy < −0.3R · −10R drawdown from the cumulative-R peak · 1 harmful
auto-action — the last is "not measurable yet": nothing auto-executes) over its closed methodology
trades (R = `kill_scale_bands.risk_placed`; a trade tagged `pnl_attribution` is never one — since 2026-11-15 the
UPWARD ladder reads the same way: `strategies/adapters._adapter_live_trades` and the paired-R gate in
`strategies/promotion.py` filter `pnl_attribution IS NULL`, for every strategy they read, pinned by
`tests/test_pnl_attribution_methodology_reads.py`) and writes ONE `ladder_demotion_shadow` audit row with
each trigger's value, threshold and `would_demote`, plus the open positions and what it paged.
**The job cannot move a phase**: the module has no `update_strategy`, no UPDATE on `mi_strategies`,
no sizing/toggle/order path (`tests/test_ladder_watchdog.py` spies the DB layer). **The act step is
HIS press, never automatic** (ruled 2026-11-04): on a breach the job sends ONE Telegram page —
the strategy and its rung, each limit's value against its bar, closed trades, cumulative R, worst
drawdown, open positions (count + tickers) — with two buttons, **Demote to <the rung below>** and
**No action**. The press is the #651 button pattern: `channels/telegram.py` (`ladder:` callback,
behind the shared allowlist gate) forwards it as the market agent's internal `/ladder_press
<demote|noaction> <page id> <token>` → `agents/market_intelligence/ladder_press.py`. **The page's
own token (#312 review, 2026-11-07):** every page carries a random 32-char token
(`mi_ladder_pages.token`) that only its two buttons carry (`ladder:<action>:<page id>:<token>`); a
press whose token does not match in constant time is refused (`bad_token`), nothing marked, nothing
moved — so a `/ladder_press` reaching the market agent any other way (the orchestrator's LLM
`call_market_agent` tool forwards free text with HIS user id; a typed message) cannot move a phase,
and `/ladder_press` is kept off the Unknown-command "Available" list. **Demote** locks the page
row, checks the token, refuses a decided page, refuses a page whose breach EPISODE has ended
(`episode_ended` — the breach cleared, or the strategy moved by another path: "this breach ended on
X; use /strategy <id> demote"), compares the rung the page SHOWED with the registry's current
phase, and moves ONE rung down (`live→paper`, `paper→shadow`; shadow is the floor — never
evaluated, never paged, no button) through the one writer `strategies/registry.update_strategy(...,
expect_phase=<rung at page>, conn=<the same connection>)` — a compare-and-set, so the decision, the
phase write, the episode close and the `strategy_phase_change` row (`source: ladder_press`, page
id, who pressed, when) commit as ONE transaction. Every audit row inside that transaction is a
RAISING write (`log_audit_event(..., strict=True)`): the plain call swallows its own failure, which
leaves the transaction aborted and turns the COMMIT into a silent ROLLBACK — the press would have
said "Demoted" with the phase unchanged. The answer is built from a RE-READ of the committed phase
and page decision after the transaction ("Not done — the transaction did not commit" on a
mismatch, audited `not_committed`); No action is held to the same re-read. A second press, or a
press after the strategy moved by any other path, is refused with a plain reason and audited
(`ladder_press_refused`), moving nothing. **No action** writes `ladder_press_no_action` and moves
nothing. A user outside `TELEGRAM_ALLOWED_USER_IDS` is refused at the channel gate and again by
the market agent; the webhook route itself accepts only Telegram's own POSTs
(`channels/webhooks.py` checks `X-Telegram-Bot-Api-Secret-Token` against the `secret_token`
`set_webhook` registers, derived from `INTERNAL_API_SECRET` — before that a forged `callback_query`
from inside the compose network passed both allowlist gates). **Paging cadence (the default; his to
override):** one page per strategy per breach EPISODE — an episode opens on the first would-demote
night on a rung and closes on the first night with nothing breached (`ladder_breach_cleared`) or
when the rung changes; a second breach night sends nothing; after No action there is no re-page in
the same episode UNLESS a limit that was not breached at the last page newly breaches (one more
page, same episode, naming what is new). State: `mi_ladder_episodes` (strategy, opened_on, phase,
closed_on, closed_by ∈ cleared | demote | phase_moved) and `mi_ladder_pages` (one per strategy per
night; `sent_at` NULL = the send failed — after `1 + len(SEND_RETRY_DELAYS)` = 3 attempts inside
the run — and the episode is not paged, `ladder_page_send_error`, retried next night; a press on
such a page answers that it was never confirmed sent; `decision` ∈ demote | no_action | stale,
`decided_by` NULL = the nightly read marked it stale). A strategy that LEAVES the ladder (demoted
to shadow, or disabled) has its open episode closed (`phase_moved`) and its undecided pages marked
stale by the next nightly read (`ladder_watchdog.end_episodes_of_skipped`), so its return to paper
pages afresh — before the #312 review the old episode read "already paged" and a returning breach
sent nothing. The rung is re-read fresh (`registry.get_strategy_fresh`) right before a page is
inserted, so a press or typed command landing mid-run never produces a page for a rung the
strategy has left. A #672 recovery re-run never pages (a held Telegram reports success without
reaching him). The page carries the strategy's resolved
book tag, so a paper lane's breach lands in the paper chat (#699) and a live strategy's in the main
chat. **What a demote moves and what it does not:** it changes `mi_strategies.phase`, the row NEW
entries route by; open positions are untouched — every exit and stop path reads the trade row's
own `account_mode` (`order_manager.execute_full_exit`, `live_tracker.morning_stop_refresh` /
`update_open_positions_live`, `scan_profit_triggers`, `sync_positions` per mode; pinned in
`tests/test_312_ladder_act_step.py` §C), so a live position keeps its live-account management
after a live→paper demote. **New entries see the demote at once (#312 review, 2026-11-07):** the
registry cache is PER PROCESS — `update_strategy` invalidates the market agent's, and
apollo-execution's never learned of a press or a typed `/strategy <id> demote|disable` until its
next restart (a LIVE bracket could go in the morning after a live→paper demote; `enabled` and
`position_size_multiplier` were served equally stale). Every money-path read is now
`strategies/registry.get_strategy_fresh` — one primary-key SELECT of the committed row, never the
cache: `broker/entry_pipeline.submit_trade_entry` reads it ONCE before its first step (the dedup
book, the phase gate, the safeguards' account, the sizing knob and `live_real_enabled` all come
from that one row), and so do the two paper lanes (`lowcap_paper_entry`, `breakout_v1_entry`) and
`constants.resolve_strategy_mode_nonfatal` (the ORB batch's dedup book). The read is BOUNDED —
asyncpg's own 5 s `timeout=` on the acquire and the SELECT (`registry.FRESH_READ_TIMEOUT_S`, the
#621 path), so a hung database at 09:31 makes the entry skip, not hang; a fired bound is the same
read failure as any other. A read that FAILS skips fail-closed (`infra:strategy_unreadable`, an
immediate page; the small-cap lane refuses to order with an audit row per call and ONE page a day;
breakout v1 takes no action THAT MINUTE — `strategy_unreadable`: no new order, no re-price and no
cancel of a resting buy, the next minute re-reads, audited per minute and paged once a day — the
cancel of resting buys stays for a real disable or a phase other than paper; re-review 2026-11-07
findings 2, 4, 5) — never a
cached phase, never a process-mode guess of which account trades (before, that guess decided only
a label, because the phase gate re-read the row). An entry already past its read when the press
commits still submits on the old phase — inherent; the press's answer says so. The cached
`get_strategy` / `should_run` remain for the scan-side enable flags. Checking a night: `SELECT created_at, summary FROM mi_audit_log WHERE event_type =
'ladder_demotion_shadow' ORDER BY created_at DESC LIMIT 3;` — `detail` is JSON (`evaluated[]`,
`skipped{}`, `would_demote_count`, `paged[]`, `acted: false`); a page: `SELECT * FROM
mi_ladder_pages ORDER BY id DESC LIMIT 3;`. **A night is verified by the ROW, not the ledger:**
`mi_job_runs` `success` AND a `ladder_demotion_shadow` row whose `detail` `as_of` is that night —
`log_audit_event` never raises, so a failed audit write still leaves the run `success`. The job lets
a crash propagate (`audit_run` records it `failed` and pages once via `record_job_failure`), and a
re-run of a night that already has its row writes no second one and sends no second page (the
trade read is also bounded to trades entered and closed on or before that night).

**Strategies that can submit, and where (2026-10-10):**

| strategy_id | phase | account | order step | reads alerts from |
|---|---|---|---|---|
| `magna53` | live (`live_real_enabled`) | live | `live_tracker.process_new_alerts_live` (via `trigger_orb_entry`) | `mi_ep_alerts` |
| `magna53_smallcap` (#624 small-cap paper lane) | paper | paper — and ONLY paper | `broker/lowcap_paper_entry.process_lowcap_paper_alerts` (via `trigger_lowcap_paper_entry`) | `mi_lowcap_paper_lane_alerts` |
| `breakout_v1` (breakout v1 paper, built 2026-10-30) | paper | paper — and ONLY paper | `broker/breakout_v1_entry.run_breakout_v1_entry_tick` (execution-owned job `breakout_v1_entry`, every minute 09:35–15:55 ET) | `mi_breakout_v1_list` (last night's list) |

The order steps never read each other's table. **Breakout v1** (2026-10-30) mirrors the lane's four walls (its own
list table only; phase 'paper' resolving to 'paper' checked every tick; `submit_trade_entry(require_account_mode=
'paper')`; order ids `apollo_paper_breakout_v1_*`) and has NO slot cap of its own (`max_concurrent_positions` NULL —
his ruling F2, 2026-10-29: it shares the paper account's 5 with the lane). It shares the paper book's
(ticker, day) duplicate key with the lane: whichever strategy writes a paper row on a name first that day owns it.
Its resting buys are excluded from the 10:00 ET cleanup by signal type (`cancel_unfilled_entries(exclude_signal_types=
("breakout_v1",))`); the lane's are not. Its exit (the `pp` arm, part B) acts only on rows whose account_mode is 'paper' — a `breakout_pp` row on any other book is refused + paged by both exit jobs — and its next-open sale is always the PAPER DAY market order (#687 c). Owner doc: `docs/setups/consolidation_breakout.md`. The lane is bound to paper three ways: its
order step refuses any phase but 'paper'; it calls `submit_trade_entry(require_account_mode=
'paper')`, which blocks (step 1c, before safeguards, the trade row or any order — after steps
1 / 1b / 1a, which can write a skipped row into the book the phase resolves to) a strategy row that
resolves to any other mode; and its client order ids are `apollo_paper_magna53_smallcap_*`. Its own
slot cap is `max_concurrent_positions` on its row (5 — pending the operator's confirmation),
inside the paper account's 5. Live MAGNA53's "already traded today" check filters by MAGNA53's
own `account_mode` (2026-10-10) so a paper lane trade never makes it skip a name. The per-mode
exit/entry toggles (`profit_take_oco`, `profit_take_resting_limit`, `breakeven_at_broker`,
`entry_ask_aware`) have 'live' rows only — paper trades run the fallback mechanics until a
'paper' row is set (operator's call). Shadow rows (`magna53_lowcap`, `shadow_orb_5m`, …) never
submit.

**Key components:**
- `constants.resolve_account_mode_for_strategy(strategy)` — SSoT mode resolver. Pre-dual-account global `current_account_mode()` kept for non-trade contexts (`/status`, boot audit).
- `alpaca_client.get_trading_client(account_mode)` — per-mode TradingClient singletons, independent HTTP sessions (no shared pool). Every wrapper accepts optional `account_mode`.
- `alpaca_client.make_client_order_id(account_mode, strategy_id, ticker)` — strict mode-bound `apollo_{mode}_{strategy}_{ticker}_{ms_epoch}` format. **Required at every order submission site** to prevent cross-account COID collisions.
- `trade_stream.py` — two TradingStream instances (one per mode), each handler closure-bound to its account_mode. `_dispatch_trade_event` runs `_verify_event_account_mode` before any DB mutation; mismatches drop the event + emit `cross_account_event_rejected` audit (defense in depth even with mode-bound COIDs).
- `_check_safeguards(account_mode, signal_type)` — per-mode isolated (paper at-cap doesn't constrain live). Per-strategy `max_concurrent_positions` enforced WITHIN per-mode envelope. NULL = share global cap.
- `sync_positions()` iterates `['paper','live']` (or `['paper']` if `ENABLE_LIVE_MODE=false`) — runs `_sync_positions_for_mode(account_mode)` per mode. Each mode's mi_live_trades query carries `AND account_mode = $1`.
- `account_equity_snapshot_job` (16:12 ET) iterates both modes; drawdown breaker state per mode (`mi_safeguard_state` PK = `(safeguard, account_mode)`).

**Boot bootstrap** (`agent.py::_bootstrap_alpaca_credentials`):
- `ENABLE_LIVE_MODE=true` (default): hard-requires `ALPACA_PAPER_API_KEY/SECRET` AND `ALPACA_LIVE_API_KEY/SECRET`. Boot-blocks if either pair missing.
- `ENABLE_LIVE_MODE=false`: only `ALPACA_PAPER_*` required. Strategies at `phase='live'` blocked. Dev / single-account opt-out.
- Legacy `ALPACA_API_KEY`→paper remap still in code (`legacy_alpaca_creds_fallback` audit; was "one cycle only" from 5/10 — removable).
- Post-init `verify_dual_account_clients()` smoke-tests both accounts, emits `dual_account_boot_verified` (success) or `dual_account_boot_failed` (per-mode error detail).

**Per-strategy sizing/cap** (#65, two mi_strategies columns):
- `position_size_multiplier NUMERIC DEFAULT 1.0` — applied in entry_pipeline AFTER spec_builder so it covers every builder uniformly — `prepare_orb_order` and `prepare_prior_day_low_orb_order` (renamed from `prepare_9m_day2_orb_order` 2026-08-02, #515). Multiplies shares; recomputes position_size + risk_dollars.
- `max_concurrent_positions INT NULL` — per-strategy slot cap. NULL = share global `MAX_CONCURRENT_LIVE_POSITIONS`. Use case: a newly promoted strategy starts at multiplier=0.5 + cap=2. (The original worked example was 9M Day 2; that strategy was DELETED 2026-08-02, #515 — no strategy is currently promoting, and every live row sits at multiplier=1.0.)

**The 3 correctness invariants (the safety backbone — never relax any):**
1. Mode-bound client order IDs at every submission site.
2. Cross-account event rejection before any DB mutation.
3. `account_mode` filter on every trade query.

## Account-mode / phase literals & graduation (2026-08-11)

**The rot class:** a query hardcoding `account_mode = 'paper'` (or `'live'`, or a
`phase = '...'`) is correct the day it ships and silently stops matching reality the day
the strategy's `mi_strategies.phase` changes. Known case: `db.py::get_flag_universe`
path (c) pinned `'paper'` on 2026-05-17; MAGNA53 graduated to live 2026-06-22; the
mechanism ran dark ~7 weeks (17 live R3 rows invisible vs 1 paper) and nothing said so.
Fixed 2026-08-11 by dropping the filter (a ticker's chart doesn't care which book
recorded the stop-out). Same day, a latent sibling was found and fixed:
`live_tracker.process_new_alerts_live` inserted `check_filters` skip rows without
`account_mode`, defaulting to `current_account_mode()` = `'paper'` on prod (the legacy
`ALPACA_PAPER=true` env) — armed but never fired (zero `filter:*` rows in prod history).

**The rule:** never hardcode an account-mode or phase literal in production SQL without a
reviewed escape on the literal's line — `# mode-ok: <reason>` (Python side) or
`-- mode-ok: <reason>` (inside a SQL string). Prefer, in order: resolve the mode
dynamically (`resolve_account_mode_for_strategy`), drop the filter when the question is
mode-independent, and only then pin with an annotation.

**Enforcement, two halves (one scanner — `scripts/preflight_account_mode_literals.py`):**
1. **Deploy gate `[5o/7]`** — fails the deploy on any unannotated
   `account_mode|phase = '<paper|live|shadow|deprecated>'` literal in
   `agents/ core/ channels/ shared/` (docstrings/comments exempt; `backtester/`,
   `scripts/`, `tests/` out of scope). This keeps the pin INVENTORY complete.
2. **Nightly runtime sweep** — `health_checks.run_account_mode_graduation_sweep`
   (scheduler `_post_nightly_audit_job`). Silent on a healthy day. Announces:
   - **Phase transition** (the graduation itself): any diff in the `mi_strategies`
     phase map vs the audit-log snapshot (`strategy_phase_snapshot`) → one Telegram
     with the transition(s) + the full pinned-literal inventory as the review
     checklist. The snapshot advancing is the dedupe (once per transition).
   - **Dormant pinned book**: an `mi_live_trades` book with ≥30 lifetime rows, no new
     row in 21+ days while another book moves, AND ≥1 query still pinned to it → one
     audit row (no Telegram since 2027-01-01), once per (table, mode) EVER (`account_mode_book_dormant` audit rows are
     the dedupe — the dead-column sweep pattern).

**Known deliberate non-filters (do NOT "fix" these):**
- The five `mi_safeguard_state` runtime toggles keyed `(<name>, "paper")`
  (`_JUDGE_TOGGLE`, `_COMPOSITE_TOGGLE`, `_SUBTHEME_ARM_TOGGLE`, `_LANE2_V2_TOGGLE`,
  `_THEME_BIRTH_GATE_TOGGLE`, db.py) — `"paper"` there is a fixed NAMESPACE key in the
  `(safeguard, account_mode)` PK, always read and written through the same module
  constant. It never filters trade data; a graduation cannot rot it. Confusing, not
  broken. (`_MANUAL_HALT = ("manual_trading_halt", "live")` is the same shape and IS
  meaningfully live: `/pause` is the real-money halt; its read sites gate on
  `account_mode == "live"` explicitly.)
- `_seed_strategies_registry`'s `"phase": "paper"` seed default — `ON CONFLICT DO
  NOTHING`; a fresh DB deliberately starts paper (the 2026-05-13 lesson), prod rows
  untouched.
- `current_account_mode()` reads the legacy `ALPACA_PAPER` env (`true` on prod →
  `'paper'`). It is a LABEL/fallback resolver only; every trade-bound write/read must
  thread an explicit mode (#444). Any new writer defaulting through it will put rows in
  the dormant paper book — the graduation sweep's dormant-book check is the backstop.

## Research market data — `POST /data/bars` (read-only, 2026-11-15)

**Why.** The Alpaca keys live only in apollo-execution (the market-agent container has them blanked — creds
isolation), so a research script run with `docker exec apollo-market python ...` cannot read Alpaca market data.
This is the one sanctioned path: apollo-execution fetches historical bars and returns them. It reads market data
only — no account, order or position call anywhere in the path, and the creds stay where they are.

**Use it from a docker-exec script** (the helper pages, pauses and retries for you):

```bash
docker exec apollo-market python -c "
from agents.market_intelligence.research_data import fetch_bars
df = fetch_bars(['SPY', 'TLT', 'GLD'], '1Min', '2026-11-09T09:30:00-05:00', '2026-11-13T16:00:00-05:00')
print(len(df)); print(df.head())"
```

`fetch_bars(symbols, timeframe, start, end, feed=None, *, adjustment=None, as_frame=True)` → a pandas DataFrame
`[symbol, ts (UTC), o, h, l, c, v]` sorted by symbol then time (a list of dicts with `as_frame=False`). Any number
of symbols and any range: it splits them into calls the route allows. `start` inclusive, `end` exclusive; both must
carry a timezone. It raises (`ResearchBarsRequestError` / `ExecutionUnreachable`) rather than return part of a range.

**The route** (apollo-execution, `http://apollo-execution:8006/data/bars`, header `X-Apollo-Secret` — the same
internal secret as `/exec/*`; the port is not published outside the compose network):

| Field | Value |
|---|---|
| `symbols` | list of 1–50 stock / ETF tickers |
| `timeframe` | `1Min` · `5Min` · `15Min` · `1Hour` · `1Day` |
| `start`, `end` | ISO-8601 with a timezone (offset or `Z`); rows are `start <= ts < end` |
| `feed` (optional) | `iex` · `sip`; omitted = the configured `ALPACA_DATA_FEED` |
| `adjustment` (optional) | `raw` (default) · `split` · `dividend` · `all` |

- **200** → `{"bars": [{"symbol", "ts" (ISO UTC), "o", "h", "l", "c", "v"}, ...], "count", "symbols", "timeframe",
  "feed", "adjustment", "start", "end"}`, bars sorted by symbol then `ts`.
- **Caps per call:** 50 symbols · 50,000 rows (counted on what Alpaca returned) · range of 7 calendar days at `1Min` (five trading days), 31 at
  `5Min`, 93 at `15Min`, 366 at `1Hour`, 3,660 at `1Day`.
- **Errors** carry `{"detail": {"code", "message"}}`: **400** a request violation (`too_many_symbols`,
  `bad_symbols`, `bad_timeframe`, `bad_time`, `naive_time`, `bad_range`, `range_too_long`, `row_cap`, `bad_feed`,
  `bad_adjustment`, `unknown_field`, `bad_body`) · **401** wrong secret · **429** `busy` (one research fetch at a
  time) or `orb_window` (below) · **502** `upstream` (Alpaca refused, e.g. a feed the subscription lacks) · **504**
  `timeout` (120 s).
- **Refused 09:20–10:05 ET, Mon–Fri — 429 `orb_window`** (2026-11-15). The ORB entries share Alpaca's data rate
  limit, so research is kept off it for the entry window. It starts at 09:20, five minutes before the 09:25
  pre-open work, because one request may run up to 120 s. Holidays are not excluded. **The helper does not retry
  it:** `fetch_bars` raises on the FIRST `orb_window` refusal with a plain message (the window outlasts every
  backoff; retrying only sent more requests into the window and then discarded the pull). A pull that was part-way
  returns nothing — run the script again after 10:05 ET.

**Kept off the money path.** The fetch runs on its own one-thread executor — not the shared SDK pool that live
order calls use, and not the breakout v1 bars thread — and a second request while one is running is refused, so
research can occupy one thread and nothing else (the JSON answer is built on that thread too). It still shares Alpaca's request rate limit with the live data
reads; the helper pauses 0.4 s between pages for that reason.

**Code + guard.** Route: `execution_routes.py` → `execution_client._research_bars_inprocess` →
`broker/research_bars.py` (caps live in `execution_client`, the module both services load). Helper:
`agents/market_intelligence/research_data.py`. `tests/test_research_bars.py` pins the read-only guarantee by AST
(imports limited to `alpaca.data.*` and `_get_data_client`; every call name in the module pinned; the only method
called on the client is `get_stock_bars`). **Deploy:** market-agent, then execution (a `broker/` change).
