# Post-quantum cryptography: why Marios had it and we did not (synthesis, 2026-12-03)

**Answer: we were not blind to it. Our own dashboard had SEALSQ (LAES) as a top weekly mover from 11-27 and #2 on 11-30, within a session of his screenshots, but the theme engine never reads that list, so nothing was built from it. Recommended fix: feed the dashboard's unthemed weekly leaders into theme discovery (proposal 1).**

Nothing was changed. Sources: `his_findings.md`, `ours_findings.md`, `a_themes.out`, `b_scores.out`, and the ten daily copies of the dashboard leaders file (`~/portfolio-app2/apollo_rs_leaders_snapshot.json`, 11-18 to 12-02, read from that repo's git history).

## 1. How he got it

| Point | What we know | Confidence |
|---|---|---|
| The tool | Not identified. No vendor branding, no public description. | Unknown |
| Taxonomy | Two fixed levels: themes, then a few hundred narrow sub-themes of 3 to 23 stocks (Cybersecurity has 8). PQC is a standing 12-stock basket. | Read from his screenshots |
| Scoring | Each sub-theme is ranked by its basket's return over a short window, against the S&P. | Read from screenshots; window and weighting not stated |
| Members | No list is public. A 12-stock basket averaging +34% has to be mostly small caps. | Inference |
| Timing | His post says the pictures are "from 3 days ago, before the news", so about 11-29/11-30. | Read from `post.png`; the post date decides which. On the 11-27 close LAES was our #32 (+22%), on the 11-30 close our #2 (+81%). |

In plain words: he does not discover themes. The baskets already exist, and a short-window return ranking floats whichever one is moving to the top. No stock has to be a leader on its own, and there is no visible price floor.

## 2. Why we did not

| Layer | What happened | Evidence | Share of the miss |
|---|---|---|---|
| Parent theme | We had it. "Network Security & Zero-Trust Edge" (16 names) scored about 78 from 11-27. | `a_themes.out` | None |
| Two lists that do not talk | The dashboard leaders list (price over $1, $5M traded a day) saw LAES. The theme engine reads only the scored list (price over $5), where LAES does not exist. | Leaders file vs `rs_engine.py:54` | Largest |
| Time window | Theme discovery seeds on the long-window strength score. The signal was a one-week move. Before the news, LAES was #2 on the weekly list on 11-30 but only reached #24 on the monthly list on 12-01. (Rigetti and D-Wave show the same split, weekly top 50 against a long-window score of 2 to 8 out of 100, but only on 12-02, the news day.) | Leaders file, `b_scores.out` | Large |
| In-universe miss | Quantinuum (QNT, $44, $106M a day) was a weekly leader from 11-27 and was still in no theme on 12-02. Price is not the excuse there. | Leaders file | Cause not verified (QNT was not in the score pull) |
| Granularity | Cyber is one 16-name block with no children. The built sub-theme split is switched off, and a new group that overlaps a live theme by half is merged into it, not born. | SSoT line 52; `theme_birth_gate.py:55,108` | Secondary: only matters once the names are visible |
| Naming | No "crypt" keyword or PQC lane in the ecosystem file. | `theme_ecosystems.yaml` | Smallest: no theme existed to name |

Two corrections to the earlier findings:
- "The cause is the universe" is too strong. Only ONE post-quantum name (LAES) appears in any of our lists. Widening the universe alone would have shown one stock, not a theme.
- Only the $5 price floor is proven as the reason LAES is unscored. The $10M-a-day claim compared two different measures; treat it as unproven.

Not checkable from local data: whether Arqit (ARQQ), BTQ, WISeKey (WKEY) and Quantum eMotion (QNC) pass even the dashboard's $1 / $5M floor. They are in no top-50 on any of the ten days.

## 3. What our own dashboard showed (the counterfactual base)

Weekly-return rank in the dashboard leaders file. LAES, ASPI, QNT and Xanadu were in no theme on any of these days, 12-02 included; Infleqtion, D-Wave and Rigetti got their theme only on 12-02.

| Date | SEALSQ (LAES) | ASP Isotopes (ASPI) | Quantinuum (QNT) | Others |
|---|---|---|---|---|
| 11-25 | not in top 50 | not in top 50 | not in top 50 | |
| 11-27 | #32, +22%, $1.37 | #20, +26%, $1.43 | #34, +22%, $34 | |
| 11-30 | #2, +81%, $1.74 | #4, +56%, $1.72 | #27, +33%, $37 | |
| 12-01 | #3, +119%, $2.22 | #21, +36%, $1.60 | #32, +31%, $39 | Xanadu (XNDU) #40, $2.56 |
| 12-02 (news) | #1, +209%, $3.01 | #3, +123%, $2.43 | #12, +45%, $44 | Infleqtion #13, D-Wave #24, Rigetti #31, Xanadu #23, Syntec Optics #9 |

- So LAES and Quantinuum were both visible in our own data on 11-27, three sessions before the news. That is two names, below our 3-member floor.
- ASP Isotopes as a third is my hindsight, not data: the leaders file tags it Basic Materials. Nothing here shows a clustering step would have pulled these out of the roughly 30 unthemed leaders that day.
- Anything formed would have read as "quantum", not provably "post-quantum cryptography": LAES is the only crypto name in it.
- Generic measure a fix should move: the share of the weekly top 50 that sits in no theme went from 24 of 50 (11-18) to 40 of 50 (12-02). Counting only stocks over $5 it is still about half (21 to 24 of 50).

## 4. Proposals, ranked by impact on "subtle strength, early theme, before mainstream"

| # | What changes | What it would have shown 11-25 to 12-02 | Risk | Effort | Operator's call |
|---|---|---|---|---|---|
| **1** | **Feed the dashboard's unthemed weekly leaders into theme discovery as extra seeds.** Joins two things we already run; no new lane, and the scoring universe is untouched. It needs a second change to work for cheap stocks: the statistical grouping step only reads stocks over $5 trading $20M a day (SSoT lines 674-676), so LAES and ASPI are rejected there today. Seeds under $5 would have to go straight to the naming step and the 60-day co-movement membership test, which has no stated price floor (SSoT line 49). | LAES and Quantinuum offered to discovery on 11-27 and 11-30, versus our actual 12-02 birth of a 4-name theme scored 30. Without the second change above, only Quantinuum gets through. Whether a 3-name theme forms, and whether it would be NAMED post-quantum: not checkable (two names, one of them crypto). That is what the replay is for. | Junk. On 12-02, 16 of the 50 weekly leaders were under $5 (Akanda, Kodiak AI, Opendoor class). Over ten days 148 different unthemed names appeared; 43 lasted 3+ days. A "2+ days in the list and 3+ related names" rule cuts most of it, but that rule is untested. | Medium: one seed source, a route past the $5 grouping step, one guard, a replay over these ten days before it goes on | Whether stocks under $5 may sit in themes at all, and where such themes show |
| 2 | **Switch on the already-built sub-theme split** so the 16-name cyber block gets children, and stop a child group being merged back into its parent. | Among names we already score: possibly a zero-trust child (Zscaler, Netskope, Tenable were weekly leaders 11-23/11-24); which children it would cut is not checkable locally. Would NOT have produced post-quantum on its own, since no such name is scored. | Theme churn: more 3-name themes born and folded. | Low to switch on; medium to fix the merge rule | The switch is off by his earlier signed decision; turning it on is his |
| 3 | **Lower the $5 scoring floor** so one universe feeds both lists. | LAES gets a score. But discovery reads the long window, where LAES reached only #24 on 12-01, so it seeds on 12-01/12-02, as one stock. Late and thin. | Largest reach: the floor feeds every strength board, not only themes. Needs the setup change process and a backtest. | High | Fully his; it is a universe rule change |
| 4 | **Add post-quantum and hardware-security keywords and examples to the cyber ecosystem file.** | Nothing. No theme formed, so there was nothing to name. Helps labelling next time only. | Near zero, but it is a fix fitted to one case. | Trivial | The file is operator-signed |

Deliberately not proposed: copying his fixed catalogue of a few hundred hand-defined baskets. It is what works for him, but it is a new lane and a list to maintain. Revisit only if proposal 1's replay fails.

## 5. Recommendation

- **Build proposal 1, and run its ten-day replay first.** It is the only one that addresses both real causes (the unread list and the one-week window) and aims at the next unknown sub-theme, not only this one. The local data shows the names were visible early; it does not prove a theme would have formed.
- Proposal 2 is the natural follow-up once the names are visible; proposals 3 and 4 are not worth doing now.
- Two free, read-only checks to run before building:
  - Do ARQQ, BTQ, WKEY and QNC pass the dashboard's $1 / $5M floor? If none do, proposal 1 yields "quantum", never "post-quantum", and that should be stated up front.
  - Why was Quantinuum unthemed for four sessions despite passing every floor? If it is unscored for lack of price history (new listing), that is a separate, smaller gap.

## 6. Decisions for the operator

| Decision | Recommendation |
|---|---|
| May stocks under $5 be theme members? (The brief says themes carry no money; I did not trace every reader of theme membership.) | Yes, for discovery seeds only, behind the 2-day / 3-name guard |
| Turn on the sub-theme split? | Not yet; after proposal 1's replay |
| Change the $5 scoring floor? | No |

Action for him now: none, unless he wants proposal 1 started; the under-$5 question is the one call it needs.
