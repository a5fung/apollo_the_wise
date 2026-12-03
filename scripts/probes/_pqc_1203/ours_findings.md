# Ours: how Apollo's theme engine would (not) produce a Post-Quantum-Cryptography sub-theme (2026-12-03)

## Bottom line
- PQC is missed for TWO independent reasons: (a) its names never enter our RS universe (price/dollar-volume floors), (b) even if they did, discovery is a top-40 RS-leader + 0.85-correlation + LLM-naming funnel with no "narrow cross-ecosystem sub-theme" lane, and E-CYBR/E-QUANTUM have no PQC child.
- Our existing quantum theme is built on names with RS 1-8 (bottom of the universe), i.e. it is not RS-led at all; our cyber theme is one 16-name blob.

## (1) How a theme is born; granularity rules
- Lane 1 (price action): top-40 RS leaders with RS >= 50 are the DISCOVERY pool (`theme_engine.py:284` THEME_RS_MIN=50; pool built `:7969-7985` `_build_theme_pools`; leaders fetched `:10861`). Assignment pool = RS >= 70 within top 600 (`:309-310`).
- Statistical pre-pass: `correlation_engine.py:33-34,244` beta-adjusted-to-SPY residual corr >= 0.85, connected components >= 4 members, mean pairwise >= 0.80. Universe (SSoT 666-): close >= $5, CS/ADRC, ADV >= $20M, 20 daily returns. Name comes from an LLM (Sonnet) shown clusters + leaders; "minimum 3 members" in the tool schema (`:5516`).
- Lane 2: narrative co-gap needs 2+ same-day EP alerts; RS-slope synthesis `_MIN_MEMBERS=3` (SSoT 100-232). Judge-inferred themes are 1-member shadow rows, never auto-promoted (SSoT 190-216).
- Promotion floor `_PROMOTE_MIN_MEMBERS = 3` (`:2387`); sub-theme newborn floor `SUBTHEME_MIN_MEMBERS = 3` (`:351`); containment >= 0.8 to a parent decides "sub-theme" (`:345`, ADR 0032 arm, toggle default OFF).
- Birth gate (`theme_birth_gate.py:55,108`, mode currently `dedup_only` per SSoT 464): a cohort overlapping >= 50% (intersection/smaller) with a live theme is a JOIN, not a birth. A 12-name PQC cohort largely inside our 16-name cyber theme would be suppressed as "already on the board" (carve-out skips this check only when members are already covered AND it is a refinement proposal routed to the split machinery).
- Caps that fight narrow sub-themes: MAX_THEMES_PER_STOCK = 2 (`:339`); sector-keyword caps (`:7925-7950`, "optical", "satellite" etc. = 2 each; no cyber or quantum group listed, so no cap there); rule-B fold of 2-3 member themes that fail the random-basket test (SSoT 1318-1359); a themed stock can only sit in 2 themes (primary + sub).
- Net: nothing hard-bans PQC-size themes (3+ members is enough), but the funnel needs the names to be RS leaders AND tightly correlated, and the overlap rule folds a cohort inside cyber.

## (2) RS universe filters; why LAES / ARQQ / BTQ / WKEY are absent from mi_stock_scores; why the RS-leaders export has LAES
- Scoring universe (`rs_engine.py:280-318`): security type CS/ADRC (`db.py:23`, `:15198`), ticker length <= 5 (`rs_engine.py:62`), close >= $5 (`:54`, check `:312`), adv_20*close >= $10M/day (`:60`, check `:317-318`). No exchange, ADR/foreign or market-cap filter.
- Read side adds more: `get_rs_leaders` min_price=$10, min_adv=$10M (`db.py:9339-9343`), deal-pin exclusion.
- LAES (SEALSQ): close $3.01 on 12-02 and 20-day median dollar volume $6.1M (from ~/portfolio-app2 apollo_rs_leaders_snapshot.json, as_of 2026-12-02). It fails BOTH the $5 price floor and the $10M dollar-volume floor in `rs_engine.py`. That is the proven cause for LAES.
- ARQQ, BTQ, WKEY: not in mi_stock_scores (b_scores.out has none) and not in any top-50 of the export. Cause NOT verified (no prod access); most likely the same price/dollar-volume floors (BTQ may also be a non-CS type or foreign-listed). Needs one query on mi_security_types + mi_daily_closes to confirm.
- Counter-example showing the floor bites at the edge: QUBT entered scores only on 11-30 (3 rows, close $5.07-5.55).
- Why the export includes LAES: `scripts/export_rs_leaders_snapshot.sql` (run by `scripts/auto_export_snapshots.sh:123-125`, SSoT `docs/architecture/rs_leaders_snapshot.md`) is a SEPARATE pipeline off `mi_daily_closes` + `mi_security_types`, not `mi_stock_scores`: universe CS/ADRC with close >= $1.00 (SQL `universe` CTE), liquidity floor median dollar volume >= $5M on >= 15 of 20 sessions. LAES ($3.01, $6.1M) passes that; its `themes` is [] because the export reads `mi_themes` members and no theme holds LAES.
- Consequence: the dashboard shows the strongest 1-week mover in the market while the theme engine cannot see it; the two systems use different universe floors ($1/$5M vs $5-$10/$10M).

## (3) Ecosystem taxonomy
- `theme_ecosystems.yaml` (21 buckets, operator-signed 2026-07-14, ADR 0032). Relevant: `E-CYBR` Cybersecurity (line 28; stems security, cyber, zero-trust, endpoint, firewall, sase, identity, vulnerability, exposure, threat, cyber-resilience; exemplars CRWD PANW FTNT TENB OKTA ZS S NET CYBR QLYS RPD VRNS) and `E-QUANTUM` Quantum computing (line 136; stems quantum, qubit; exemplars IONQ RGTI QBTS QUBT).
- Mapping: Haiku at theme birth, else substring keyword_stems fallback, else E-UNASSIGNED (`theme_ecosystems.py:458-504`). "Post-Quantum Cryptography" would hit BOTH stems (quantum, and none of the cyber stems unless "security"/"crypt" appears; "crypt" is not a stem, "cryptography" does not contain "crypto" -> E-CRYPTO is also not matched). It would land in E-QUANTUM or wherever Haiku puts it; there is no cross-ecosystem child concept.
- Ecosystem is a flat primary axis; there is no sub-theme taxonomy in the YAML (sub-themes are runtime parent/child links, ADR 0032 Phase 2, toggle `theme_subtheme_arm` default OFF).
- No PQC / crypto-agility / hardware-secure-element lane exists. Hardware security and OT security names have no home other than the cyber blob.

## (4) Our cyber and quantum themes, 11-10 .. 12-02 (a_themes.out; no 12-03 rows yet)
- Network Security & Zero-Trust Edge: 120 days old, 14-16 members the whole period: RBRK CHKP OKTA ATEN PANW RDWR CRWD TENB QLYS SAIL S NET RPD NTSK ZS VRNS (ATEN/PANW joined 11-12/11-20). Stage Mainstream, Fading 11-11..11-17, Accelerating 11-24 (RS 72.7), Mainstream to 12-01 (score ~78, RS ~96), Nascent label on 12-02 (score 77.8). It is exactly the "one big cyber blob" and has no sub-structure.
- Cybersecurity & Digital Identity Small-Cap Software Leaders: OSPN FROG RPD, 3 names, Mainstream 11-13 onward, score ~79 (RS ~98).
- Digital Identity, Bill Payment & Mobile Software Small-Cap Leaders: OSPN PAY BSP, Accelerating from 11-27 (RS 96-98).
- Data Backup & Cyber Resiliency Software: AVPT CVLT, retired 11-12 (parent Network Security & Zero-Trust Edge).
- Security & Public Safety Systems: ALRM MSI CDRE ALLE, Mainstream all period (physical security, not cyber).
- Quantum Computing Hardware Pure-Plays: born 12-02 only, Nascent score 30, members INFQ RGTI IONQ QBTS. Members' RS composite on 12-02: RGTI 8.0, QBTS 1.7 (from b_scores.out; RGTI/QBTS were at RS 1-2 all of 11-20..12-01, 1m return -30% / 3m -40..-55%). So the only quantum theme is a beaten-down cohort with RS near the floor, not an RS-led one.
- No PQC, crypto-agility, hardware security or edge-security sub-themes in the window. LAES/ARQQ/BTQ/WKEY appear in no theme.

## What Marios' tool does differently (hypothesis, from his screenshots; verify with the other card)
- Sub-themes are a fixed second level under 8 cyber parents (each with 12-20 names) and each is scored as a basket return, so a 12-name PQC basket's +33.8% shows up regardless of individual RS rank or price. Ours needs names to be top-40 RS leaders above $5/$10M and then survive an overlap-join against a parent.

## Candidate improvements (suggestions, nothing changed; operator decides)
- Align universe floors: let the theme engine read the same CS/ADRC, $1-$2 price, $5M dollar-volume universe as the RS-leaders export (or at least a discovery-only widening), then re-check what LAES/ARQQ/BTQ/WKEY do. Needs backtest (CHANGE_PROCESS).
- Basket-return sub-theme lane: parent-first (E-CYBR child list) with equal-weight basket RS, so a sub-theme is born from basket return not member-by-member top-40 RS.
- Make the birth-gate join carve-out explicit for "child of a live parent" cohorts so a PQC cohort inside the cyber blob is split, not suppressed.
- Add a PQC/crypto-agility/hardware-security keyword set to E-CYBR (stems) and exemplars, $0 and reversible.
