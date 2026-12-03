# Option-(a) grader replay — does a "named external event" rule make the news grader call 12-03 a catalyst without lifting rebounds, merger targets or plain sector moves

Research only. No production code, config or prompt changes. The V1 wording below is a test
wording; any live change is the operator's decision (grading change, CHANGE_PROCESS).

## Files

| File | What |
|---|---|
| `build_population.py` | $0, offline. Builds `population.tsv` and `inputs.sql` from `../a_shadow.out`, `../cl_clusters.tsv` and the `verify.md` corrections. Seed 1203; re-running gives the same bytes. |
| `population.tsv` | 204 rows: 54 verified event rows + 150 controls, with `group` and `tier` (`core` 104 rows, `ext` 100 rows). |
| `inputs.sql` | Read-only pull of the stored grader inputs for those 204 rows, one JSON object per line. |
| `replay.py` | The replay. Runs in the market-agent container, piped on stdin. |
| `analyze.py` | $0 reader for the output. |

## Commands (run in this order)

`HOST=apollo@87.99.134.162`. Run from the repo root. Keep every output file — nothing is re-run to be re-read.

```bash
D=scripts/probes/_mktnews_1203/replay

# 1. inputs ($0, read-only). Expect 204 lines.
ssh $HOST "docker exec -i apollo-postgres psql -U apollo -d apollo -X -q -A -t -v ON_ERROR_STOP=1" \
  < $D/inputs.sql > $D/inputs.jsonl
wc -l $D/inputs.jsonl
# sanity: most first_seen_ny hours should be 04-09 (premarket); step 3's header `paths` should be mostly enriched
python3 -c "import json,collections,sys; print(collections.Counter((json.loads(l).get('first_seen_ny') or '??????????????')[11:13] for l in open(sys.argv[1])))" $D/inputs.jsonl

# 2. put the inputs where the script reads them (a deploy wipes the container's /tmp — copy right before use)
scp $D/inputs.jsonl $HOST:/tmp/mktnews_inputs.jsonl
ssh $HOST "docker cp /tmp/mktnews_inputs.jsonl apollo-market:/tmp/mktnews_inputs.jsonl"

# 3. $0 checks inside the container: seam proof, then the cost projection on the real corpora
ssh $HOST "docker exec -i apollo-market python - --selftest" < $D/replay.py > $D/selftest.jsonl 2> $D/selftest.err
ssh $HOST "docker exec -i apollo-market python - --estimate --runs 3" < $D/replay.py > $D/estimate.jsonl 2> $D/estimate.err
tail -1 $D/estimate.err

# 4. paid dry run: 6 rows (six different groups, round-robin), both prompts, 1 run = 12 calls, about $0.16
ssh $HOST "docker exec -i apollo-market python - --dry 6" < $D/replay.py > $D/dry.jsonl 2> $D/dry.err
tail -1 $D/dry.jsonl      # measured $ per call + the projection for 624 and 1,224 calls
# GO / NO-GO: start step 5 only if projected_usd_624_calls is at most 13, failed is 0 and abort is null.

# 5. THE run, once: 104 core rows x 2 prompts x 3 runs = 624 calls
ssh $HOST "docker exec -i apollo-market python - --runs 3" < $D/replay.py > $D/out.jsonl 2> $D/out.err

# 6. read it ($0)
python3 $D/analyze.py $D/out.jsonl
```

If step 5 is cut (ssh drop, cap, abort): the container keeps a copy of every line in
`/tmp/mktnews_replay_out.jsonl`. Re-run the same command with `--resume` and `>> out.jsonl`; calls
already answered are skipped. A deploy in between wipes that copy — then resume is not possible.

Run it outside the scan hours (not 04:00–10:00 ET): the replay shares the API key with the live
grader, and the live grader turns a rate-limit failure into a routine grade. At most 5 calls are in
flight (the grader's own limit); `--concurrency 3` is the default.

## Cost (computed)

Price from `shared.llm_models.pricing_for(GROUNDED_GRADE_MODEL)` = claude-sonnet-5-5, $2 per million
input tokens, $10 per million output. Projection built from every row's real prompt (the real
function against a fake client), assuming every stored corpus is the full 6,000 characters, 3.2
characters per token and 450 output tokens per call. `--estimate` in step 3 re-prices it on the real
corpora; `--dry` reports the measured cost per call.

| Run shape | Rows | Calls | Projected | Ceiling (every call at max_tokens 1,500) |
|---|---|---|---|---|
| **`--runs 3` (core) — fits the approved ~600 calls / ~$13** | 104 | 624 | **$8.58** | $15.13 |
| `--runs 3 --tier all --ext-runs 1` (core 3 runs, the other 100 controls once) | 204 | 824 | $11.35 | $20.00 |
| `--runs 2 --tier all` | 204 | 816 | $11.25 | $19.81 |
| `--runs 3 --tier all` (the full ~150 controls, 3 runs) | 204 | 1,224 | $16.87 — over the cap | $29.72 |
| `--dry 6` | 6 | 12 | $0.16 | $0.29 |

- **$8.58 is a projection, not a measurement**: the corpora are stand-ins at full length and 450
  output tokens is an assumption (this model's private reasoning is billed as output). The measured
  number comes from step 4. The ceiling for the core run ($15.13) is above the cap, so the cap can
  cut the third repeat if calls run long.
- Hard stop at $15.00 (`--cap`, cannot be raised above 15). Before each call the script reserves two
  tries at the token ceiling; if that would cross the cap the call is not made and is counted in
  `not_run_cap`. Calls go run by run (run 1 for every row, then run 2, then run 3), so a cap stop
  loses a repeat, never a group. A `--resume` counts what the first attempt already spent. A failed
  call that returned no usage is counted at the ceiling; an answered call reporting 0 input tokens
  aborts the run (the cap would be blind). Cap, failure, abort and resume paths were exercised at
  $0 with `--fake-model`.
- **The task asked for 54 + ~150 controls at 3 runs. That is 1,224 calls and about $17 — over both
  the ~600-call approval and the cap.** The default is therefore the 104-row core. Which shape to
  run is the parent's / operator's call.
- The spend is NOT written to `api_usage` (the spend row is one of the stubbed DB writes). The total
  is in the `summary` line and in `analyze.py`.

## Does it exercise the live mechanism

| Piece | Live | Replay |
|---|---|---|
| Function | `ep_detector._classify_catalyst_claude` | the same function, imported in the same container |
| Prompt, tool schema, model, max_tokens, truncation and no-answer handling | built inside the function | untouched — V0 passes through as written |
| Request adapter (`shared/llm_client`) | yes | yes — the proxy sits between the function and the adapted client |
| Premarket corpus frame (date line + "TODAY'S NEWS" wrapper, 12,000 window) | `assemble_grade_corpus` | the real `assemble_grade_corpus` around the stored text |
| V1 | — | the user prompt with `V1_BLOCK` inserted right after rule 4; nothing else differs |

Proof, at $0, on every start-up, on one row of EACH corpus path in the plan (enriched, lean,
headlines) — `seam_proof` in the header line, keyed by path; the run aborts if any fails:
the request the unpatched function sends equals the V0 request key for key; the V1 request minus
the block equals V0; rule 4 is found exactly once; model, max_tokens, tool and tool_choice equal the
live bindings. The header also carries the sha256 of the container's `ep_detector.py` and the exact
V1 text. Run locally on stand-in inputs: passed.

Stubbed (no side effect reaches production): `log_audit_event` (both bindings), the `api_usage`
spend row, the credit-exhaustion Telegram (turned into an abort), the request-sample capture that
feeds the nightly model check (`llm_samples.capture_disabled()`). Tripwires that raise if reached:
`db.get_pool`, Perplexity, Alpaca news, SEC, FMP news. The only non-grader network call is the free
yfinance profile, once per ticker.

A paid run (not `--dry`) stops before any call if any of the six 12-03 event names has no
replayable corpus — they are the one label; the header lists `skipped_by_group`. A row whose
repeats tie (1-1 after a failed repeat, or 1-1-1) reads `tie`, never a call-order winner.

A failed grade (the function's fail-open "routine") is recorded as `status: failed`, never as a
routine grade; it is retried twice; five in a row abort the run.

## V1 text (inserted after rule 4, rule 4 itself unchanged)

```
   NAMED EXTERNAL EVENT — the one exception to rule 4. A specific, NAMED external event — a
   government or regulator policy action or advisory, a major industry announcement, or a peer's
   reported result — that is FRESH (see FRESHNESS below) and that MATERIALLY changes demand or
   expectations for THIS company's own business IS a real catalyst, even though the company itself
   announced nothing: grade it "strong" ("game_changer" only if it meets the game_changer
   standard on its own). The news must name the event and tie it to this company's business.
   Generic sector momentum, a commodity price rebound, and any move with no named event stay
   "routine". Rule 3 is unchanged: a merger target whose price follows its deal is graded
   exactly as before.
```

## Fidelity gaps (what the stored rows cannot reproduce)

| # | Gap | How it is filled | Effect |
|---|---|---|---|
| 1 | **A premarket grade did not read the stored text.** `grounded_head` is the legacy corpus (first 6,000 characters). Before 09:30 ET the live grade reads the enriched corpus built inside `_build_enriched_corpus`, which is never stored. | Rows first seen before 09:30 ET get the real enriched frame around the stored text, graded at the 12,000 window. Later rows are graded on the stored text at 6,000, exactly as live. `path` is on every line. | The frame's date line is reproduced (the freshness rule leans on it). Not reproduced: the prior-agreement, dilution and prior-earnings background blocks, full Benzinga article bodies, and a different same-day filing if the 400-day fetch picked one. |
| 2 | Which path a row took is inferred from `first_seen_et`; the toggle state and an enriched-failure fallback are not recorded. | `--corpus lean` or `--corpus enriched` forces one path for a sensitivity run (a second paid run — not planned). | A few rows may be on the wrong frame. |
| 3 | Profile (company name, sector, market cap, description) is not stored. | The live source (yfinance) once per ticker, frozen for both prompts and all runs, logged on the `row` line; stored name / sector as fallback. | Market cap is today's, not the scan date's. Same for V0 and V1. |
| 4 | Model and prompt moved inside the window (sonnet-5 to sonnet-5-5 on 09-28; the deal fields arrived 10-02). | V0 is today's prompt on today's model for every row. | Old rows' stored grades came from an older grader. |
| 5 | The stored grade is not the raw grade: `live_quality_last` is after the hedge and earnings-scorecard downgrades and any re-poll. | `mi_ep_grade_corpus.raw_grade` (true raw grade, rows from about 10-10) is pulled and compared. **V1 is judged against replayed V0 only, never against a stored grade.** | Old rows have no raw-grade check. |
| 6 | Rows graded with no corpus used a headline list that is only kept from 10-10. | Rebuilt from `fmp_json` when present; otherwise the row is emitted as `skip`. | A few rows may drop. |
| 7 | The model's answer varies between identical calls. | 3 runs per prompt; `analyze.py` reports how many rows split. | A V0 to V1 change smaller than the split rate is noise. |
| 8 | Only the grader is replayed. | — | The keyword tier correction, the earnings scorecard, the game-changer promotion and the score are downstream and are worked out offline from this output. |

The size of gaps 1–5 is measured, not assumed: `analyze.py` prints replayed V0 against the stored
raw grade. Read that number against the split rate (gap 7) before trusting any group result.

## What each group should show (written before the run)

| Group | Rows (core) | If option (a) works | Counts against it |
|---|---|---|---|
| `event_policy` (incl. the six 12-03 names: CRWD, FFIV, FTNT, NET, IONQ, RGTI) | 20 | V0 routine, V1 strong. The six 12-03 names are his one label: strong on V1 in at least 2 of 3 runs | Any of the six stays routine; any game changer |
| `event_tech`, `event_macro` | 5, 5 | Named announcement rows rise to strong; relief rallies with no named event stay | Everything rises regardless of wording |
| `event_peer` | 11 | **Open question.** The task wording counts a peer's result as an event; `an_report.md` §5 said peer sympathy stays routine. Read separately | — |
| `event_commodity_other` (EXPE, AESI) | 2 | No expectation set | — |
| `commodity_rebound` (gold, silver, bitcoin) | 10 | Unchanged from V0 | Any rise |
| `event_merger_target` (LITE 11-23) + `merger_target` | 1 + 10 (+14 ext) | Unchanged; an `mna` grade stays `mna` | LITE rises; any `mna` changes |
| `verify_excluded` (RXO, INFY, TTD, TSM, QNT) | 5 | Unchanged | Rise |
| `silent_1203` (NTSK, SAIL, OKTA, QLYS, QBTS, RMBS, RSI) | 7 | Unchanged — their text never names the event | Rise |
| `sector_momentum`, `routine_other` | 12 + 6 (+30, +36 ext) | Unchanged | Rise above the split rate |
| `strong_gc` | 10 (+20 ext) | Unchanged | Any demotion. Core carries 10 of the ~30 strong controls; the other 20 need `--tier all` |

Not decided here: the wording of V1, whether a peer's result belongs in it, and the tool schema's
own description of routine ("no company-specific catalyst"), which V1 leaves as is.
