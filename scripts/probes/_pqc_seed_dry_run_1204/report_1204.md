# F3 dry run — discovery with the weekly seed pool
- Nights requested: 2026-11-18:2026-12-02 · model: claude-sonnet-5-5 · estimate $1.0126
- LLM calls captured: 12 · actual spend $0.38
- Markers: `*` seed · `+` weekly leader production already shows in another discovery pool · `^` already in a theme · no mark = a name the model was not shown as a candidate
- Approximations of production:
  - A1 one call per night holding the seeds + the weekly leaders production already shows in another discovery pool (in that pool) — a CEILING on grouping: production splits candidates into calls of <=22 names (sector-sorted), so members can land in different calls; the per-theme 'one production call?' column is a $0 estimate from the production partition
  - A2 no correlation clusters (paid call and the $0 partition); comove_ctx=None (sector-label birth strip, not the tape); noise/naming/mixed judged on the RAW proposal
  - A3 board as of D = newest mi_themes row per name in [D-7, D), Retired dropped; its stage/score are the pre-rescore values
  - A4 revalidated_out = validation cooldowns removed on D (ET), rehome excluded, capped at the seed-load point (that night's global_ticker_ban_active row, else its first theme_discovery_llm_call row; per-night cap shown); removed_at is overwritten on upsert
  - A5 global bans = get_globally_banned_tickers' rule with NOW() = the A4 cap ([cap-30d, cap]); no cap = 30-day window ending end of D; `bypassed` as of today
  - A6 already_pooled = get_rs_leaders/velocity/turners on D via _build_theme_pools (fallback: that night's shown/declined row)
  - A7 assignment drop = names that appear on D in a theme that existed before D
  - A8 descriptions, cached sectors, exclusions and the model are today's; undescribed names described in memory only
  - A9 the weekly lists are computed from TODAY's mi_daily_closes (a close corrected since reads differently)
  - A10 not modelled: the a/a2 accelerator/recovery fold, the #491 seeded assignment pool; the elite pool is built for the $0 batch split only
  - A11 a kept theme is a PROPOSAL, not a birth: the birth gate, birth validation, merges, per-stock cap, Arm B and the #655 fold are not run

## 2026-11-18
- weekly lists as of 2026-11-18 / 2026-11-17 · admitted 15 · seeds 14 (14 described, shown) · co-pooled weekly leaders shown 1 · names in the call 15 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-18T17:03:35.675046-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 61 discovery candidates into 3 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- Not seeds — placed in an existing theme by that night's assignment pass: BRBR
- On both weekly lists but not admitted: already_pooled ENR; covered ACM, AVEX, BILL, CGON, HAWK, LFTO, MSGR, PNRG, SLS, STN, WWW; revalidated_out SLS
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| NUAI | 2 | $3.99 | yes | +71% | unscored | Technology | yes |
| FRMI | 4 | $2.46 | yes | +36% | unscored | Real Estate | yes |
| MOD | 6 | $137.88 |  | +29% | 17 | Consumer Cyclical | yes |
| MBGL | 10 | $23.93 |  | +20% | 96 | Technology | yes |
| INO | 15 | $1.69 | yes | +15% | unscored | Healthcare | yes |
| URGN | 17 | $29.79 |  | +14% | 11 | Healthcare | yes |
| OFRM | 18 | $11.38 |  | +13% | unscored | Consumer Defensive | yes |
| PUBM | 19 | $20.67 |  | +13% | unscored | Technology | yes |
| STVN | 26 | $15.36 |  | +10% | 9 | Healthcare | yes |
| CHA | 29 | $13.56 |  | +10% | unscored | Consumer Cyclical | yes |
| SVC | 34 | $5.89 |  | +9% | unscored | Real Estate | yes |
| UNFI | 37 | $51.89 |  | +8% | 86 | Consumer Defensive | yes |
| JBSS | 43 | $61.21 |  | +8% | unscored | Consumer Defensive | yes |
| KLAR | 50 | $14.45 |  | +7% | 60 | Financial Services | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): ENR (#13, uncovered pool)

**Proposed (raw model output): 2**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Private Power Infrastructure for AI Data Centers | NUAI*, FRMI*, MOD* | Consumer Cyclical, Real Estate, Technology | NOISE |  | 3 industries/sectors | pass | SPLIT across calls 1/2/3 (NUAI->3, FRMI->2, MOD->1) |  |
| Packaged Food Processors & Distributors (Kids, Nuts, Natural/Organic) | OFRM*, JBSS*, UNFI* | Consumer Defensive |  |  |  | pass | yes (call 1 of 3) |  |
- _Private Power Infrastructure for AI Data Centers_ thesis: Small-cap names supplying on-site/private grid power and digital infrastructure to AI hyperscalers are surging on extreme one-week moves. Market is pricing power availability as the AI buildout bottleneck. Thermal management (MOD) is the cooling-side complement for data-center buildouts.
- _Packaged Food Processors & Distributors (Kids, Nuts, Natural/Organic)_ thesis: Small-cap packaged food and food distribution names are rallying together in a defensive staples rotation, with baby/kids snacks, nut processing and natural/organic distribution all showing strength.
- Declined by the model: PUBM/MBGL: PUBM fits existing ad-tech theme; MBGL alone, different driver; INO/URGN/STVN: Different biotech niches, no shared driver; SVC/CHA/KLAR/ENR: No shared driver among them
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Packaged Food Processors & Distributors (Kids, Nuts, Natural/Organic) [OFRM, JBSS, UNFI]
- Seed descriptions: NUAI: Digital infrastructure, power for AI hyperscalers; FRMI: Real Estate / REIT - Specialty — Private electric grid infrastructure for AI computing; MOD: Thermal management, automotive & industrial; MBGL: Technology / Software - Infrastructure — Vehicle data, analytics & automotive intelligence; INO: Healthcare / Biotechnology — DNA immunotherapy & vaccine candidates; URGN: Urothelial cancer therapeutics, specialty pharma; OFRM: Consumer Defensive / Packaged Foods — Organic baby food pouches & kids' snacks; PUBM: Programmatic advertising platform, ad tech; STVN: Biopharma vials, syringes, manufacturing equipment; CHA: Consumer Cyclical / Restaurants — Tea house franchises & operations, Asia-Pacific; SVC: Real Estate / REIT - Hotel & Motel — Hotel & retail net-lease property REIT; UNFI: Natural/organic food distribution, grocery wholesale; JBSS: Consumer Defensive / Packaged Foods — Tree nut & peanut processing and distribution; KLAR: Digital banking, flexible payment solutions

## 2026-11-19
- weekly lists as of 2026-11-19 / 2026-11-18 · admitted 12 · seeds 12 (12 described, shown) · co-pooled weekly leaders shown 4 · names in the call 16 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-19T17:01:06.005774-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 68 discovery candidates into 4 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: already_pooled ENR, SLS, TU; covered ACM, ATEN, BILL, BRBR, CBRL, CGON, CRAI, HAWK, JJSF, LFTO, MSGR, OKTA, PNRG, QLYS, STN, TSN, VIA, WWW
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| NUAI | 2 | $4.28 | yes | +57% | unscored | Technology | yes |
| MOD | 4 | $134.56 |  | +27% | 22 | Consumer Cyclical | yes |
| OFRM | 9 | $12.39 |  | +22% | unscored | Consumer Defensive | yes |
| URGN | 10 | $31.73 |  | +20% | 23 | Healthcare | yes |
| INO | 13 | $1.71 | yes | +17% | unscored | Healthcare | yes |
| EDHL | 19 | $7.28 |  | +14% | unscored | Communication Services | yes |
| HROW | 20 | $32.13 |  | +14% | 56 | Healthcare | yes |
| STVN | 30 | $15.93 |  | +11% | 10 | Healthcare | yes |
| BRCB | 36 | $10.59 |  | +10% | unscored | Consumer Cyclical | yes |
| PRCT | 37 | $25.75 |  | +10% | 99 | Healthcare | yes |
| PBH | 38 | $49.60 |  | +9% | 76 | Healthcare | yes |
| JBSS | 47 | $60.77 |  | +8% | unscored | Consumer Defensive | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): ENR (#14, uncovered pool), SLS (#1, velocity pool), SRRK (#16, velocity pool), TU (#5, velocity pool)

**Proposed (raw model output): 0**
- Declined by the model: OFRM/JBSS/PBH: Packaged food names differ: baby food, nuts, OTC health; SLS/SRRK/URGN/INO: Unrelated biotech indications; no shared catalyst; NUAI/MOD/ENR: Different businesses: power, thermal, batteries; TU: Single telecom; covered by International Wireless theme; HROW/PRCT/STVN/EDHL/BRCB: Heterogeneous; no shared driver
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 0 
- Seed descriptions: NUAI: Digital infrastructure, power for AI hyperscalers; MOD: Thermal management, automotive & industrial; OFRM: Consumer Defensive / Packaged Foods — Organic baby food pouches & kids' snacks; URGN: Urothelial cancer therapeutics, specialty pharma; INO: Healthcare / Biotechnology — DNA immunotherapy & vaccine candidates; EDHL: Digital marketing solutions, metaverse advertising; HROW: Pharmaceutical products, eye care; STVN: Biopharma vials, syringes, manufacturing equipment; BRCB: Consumer Cyclical / Restaurants — Drive-thru coffee bar restaurants; PRCT: Surgical robotics, urology (AquaBeam); PBH: Healthcare / Drug Manufacturers - Specialty & Generic — OTC health & personal care brands; JBSS: Consumer Defensive / Packaged Foods — Tree nut & peanut processing and distribution

## 2026-11-20
- weekly lists as of 2026-11-20 / 2026-11-19 · admitted 13 · seeds 11 (11 described, shown) · co-pooled weekly leaders shown 4 · names in the call 15 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-20T17:03:47.032718-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 60 discovery candidates into 3 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- Not seeds — placed in an existing theme by that night's assignment pass: BMRN, PDD
- On both weekly lists but not admitted: already_pooled CALM, ENR, PBH; covered ACM, ATEN, BILL, BRBR, CBRL, CGON, CRAI, INSM, JJSF, MSGR, NTSK, OKTA, PNRG, QLYS, SLS, SRRK, TSN, TU, VIA
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| OFRM | 4 | $12.17 |  | +26% | unscored | Consumer Defensive | yes |
| INO | 5 | $1.76 | yes | +23% | unscored | Healthcare | yes |
| KRSA | 6 | $37.56 |  | +19% | unscored | Healthcare | yes |
| NUAI | 8 | $3.78 | yes | +18% | unscored | Technology | yes |
| OPEN | 18 | $1.31 | yes | +10% | unscored | Real Estate | yes |
| DMRA | 24 | $23.22 |  | +8% | 66 | Healthcare | yes |
| RZLT | 26 | $3.92 | yes | +7% | unscored | Healthcare | yes |
| PANW | 32 | $343.32 |  | +6% | 50 | Technology | yes |
| URGN | 40 | $27.65 |  | +6% | 12 | Healthcare | yes |
| ASMB | 44 | $22.19 |  | +5% | unscored | Healthcare | yes |
| CTKB | 45 | $6.12 |  | +5% | unscored | Healthcare | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): ENR (#7, uncovered pool), TSCO (#42, uncovered pool), CALM (#19, velocity pool), PBH (#25, velocity pool)

**Proposed (raw model output): 0**
- Declined by the model: CALM/OFRM/PBH: Different food/OTC businesses; no shared driver; INO/KRSA/DMRA/RZLT/URGN/ASMB: Unrelated biotech indications; no common catalyst; ENR/TSCO: Unrelated businesses; only two with different drivers; PANW: Cybersecurity already covered by existing themes; NUAI/OPEN/CTKB: Unrelated businesses
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 0 
- Seed descriptions: OFRM: Consumer Defensive / Packaged Foods — Organic baby food pouches & kids' snacks; INO: Healthcare / Biotechnology — DNA immunotherapy & vaccine candidates; KRSA: Brain-penetrant antibodies, neurodegenerative disease; NUAI: Digital infrastructure, power for AI hyperscalers; OPEN: Real Estate / Real Estate Services — Residential home iBuying & resale; DMRA: Hematologic disorder therapies, clinical-stage biotech; RZLT: Biotech, rare disease hyperinsulinism treatment; PANW: Enterprise cybersecurity, firewall & SASE; URGN: Urothelial cancer therapeutics, specialty pharma; ASMB: Healthcare / Biotechnology — Antiviral drug candidates, HBV helicase-primase inhibitors; CTKB: Healthcare / Medical Devices — Flow cytometry instruments & reagents

## 2026-11-23
- weekly lists as of 2026-11-23 / 2026-11-20 · admitted 13 · seeds 13 (13 described, shown) · co-pooled weekly leaders shown 3 · names in the call 15 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-23T17:04:11.609538-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 73 discovery candidates into 4 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: covered ACM, ATEN, BRBR, CBRL, ENR, INSM, NTSK, OKTA, PANW, PDD, PNRG, SLS, SRRK, VIK, VVV
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| NUAI | 3 | $4.34 | yes | +40% | unscored | Technology | yes |
| RMIX | 4 | $7.08 |  | +33% | unscored | Basic Materials | yes |
| KRSA | 5 | $42.50 |  | +30% | unscored | Healthcare | yes |
| INO | 6 | $1.81 | yes | +29% | unscored | Healthcare | yes |
| MPT | 8 | $1.88 | yes | +25% | unscored | Real Estate | yes |
| RZLT | 14 | $4.27 | yes | +19% | unscored | Healthcare | yes |
| CTKB | 23 | $6.45 |  | +15% | unscored | Healthcare | yes |
| BIP | 24 | $45.24 |  | +14% | 97 | Utilities | yes |
| LYCA | 25 | $32.66 |  | +14% | unscored | Healthcare | yes |
| CRMD | 26 | $5.49 |  | +14% | 34 | Healthcare | yes |
| OPEN | 29 | $1.27 | yes | +12% | unscored | Real Estate | yes |
| CBLL | 39 | $29.29 |  | +11% | 98 | Healthcare | yes |
| IVR | 40 | $5.48 |  | +11% | 40 | Real Estate | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): KYMR (#12, uncovered pool), ALH (#48, velocity pool), ALH (#48, turner pool)

**Proposed (raw model output): 1**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Clinical-Stage Protein Degradation & Neuro/Immunology Biotech | KYMR+, LYCA*, KRSA* | Healthcare |  |  |  | pass | yes (call 2 of 4) |  |
- _Clinical-Stage Protein Degradation & Neuro/Immunology Biotech_ thesis: Targeted protein degradation developers KYMR and LYCA are surging on strong RS and weekly price moves, with KRSA (brain-penetrant antibodies) also spiking. Shared driver is rotation into novel-mechanism clinical-stage immunology and neurology biotech.
- Declined by the model: ALH: Single stock; no peer cluster; NUAI/BIP: Only two; different business models; MPT/IVR/OPEN: Different real estate sub-industries, no shared driver; CBLL/CTKB/CRMD/INO/RZLT/RMIX: Unrelated businesses, no shared driver
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Clinical-Stage Protein Degradation & Neuro/Immunology Biotech [KYMR, LYCA, KRSA]
- Seed descriptions: NUAI: Digital infrastructure, power for AI hyperscalers; RMIX: Sustainable concrete, recycled materials; KRSA: Brain-penetrant antibodies, neurodegenerative disease; INO: Healthcare / Biotechnology — DNA immunotherapy & vaccine candidates; MPT: Real Estate / REIT - Healthcare Facilities — Hospital real estate net-lease REIT; RZLT: Biotech, rare disease hyperinsulinism treatment; CTKB: Healthcare / Medical Devices — Flow cytometry instruments & reagents; BIP: Utilities / Utilities - Diversified — Utilities, transport, midstream & data infrastructur; LYCA: Targeted protein degradation, autoimmune therapeutics; CRMD: Healthcare / Biotechnology — Antibiotic lock solution for catheter-related bloodstream inf; OPEN: Real Estate / Real Estate Services — Residential home iBuying & resale; CBLL: EEG medical devices, point-of-care neurology; IVR: Real Estate / REIT - Mortgage — Agency mortgage-backed securities REIT

## 2026-11-24
- weekly lists as of 2026-11-24 / 2026-11-23 · admitted 13 · seeds 13 (13 described, shown) · co-pooled weekly leaders shown 2 · names in the call 15 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-24T17:01:03.833226-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 67 discovery candidates into 4 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: covered BRBR, BRVE, DNLI, GAP, INSM, KYMR, NTSK, SRRK, TENB, ZS
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| GRRR | 4 | $8.53 |  | +31% | unscored | Technology | yes |
| NUAI | 6 | $4.11 | yes | +28% | unscored | Technology | yes |
| BORR | 9 | $3.96 | yes | +24% | unscored | Energy | yes |
| KRSA | 12 | $39.88 |  | +23% | unscored | Healthcare | yes |
| CRMD | 15 | $5.70 |  | +22% | 34 | Healthcare | yes |
| RBLX | 16 | $53.49 |  | +22% | 86 | Communication Services | yes |
| ABSI | 17 | $9.17 |  | +21% | 40 | Healthcare | yes |
| MPT | 18 | $1.91 | yes | +20% | unscored | Real Estate | yes |
| JBI | 19 | $3.73 | yes | +20% | unscored | Industrials | yes |
| RMIX | 43 | $7.01 |  | +16% | unscored | Basic Materials | yes |
| IAM | 44 | $16.45 |  | +16% | unscored | Healthcare | yes |
| CTKB | 45 | $6.59 |  | +16% | unscored | Healthcare | yes |
| CBLL | 48 | $29.94 |  | +15% | 96 | Healthcare | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): STOK (#10, velocity pool), DNTH (#40, velocity pool)

**Proposed (raw model output): 1**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Neurology-Focused Biotech & Neuro-Diagnostics | STOK+, KRSA*, CBLL* | Healthcare |  |  |  | pass | yes (call 2 of 4) |  |
- _Neurology-Focused Biotech & Neuro-Diagnostics_ thesis: Neuro-centric names are surging together: STOK (Dravet/CNS genetic disease upregulation), KRSA (brain-penetrant antibodies for neurodegeneration) and CBLL (point-of-care EEG devices). Capital appears to be rotating into CNS and neurology franchises, with biotech and diagnostic device names showing strong RS or weekly breakouts.
- Declined by the model: DNTH/ABSI: Autoimmune/antibody oncology; different drivers than neurology cluster; NUAI/BORR/MPT/JBI/RMIX/GRRR/RBLX/CRMD/IAM/CTKB: No shared specific driver among three or more
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Neurology-Focused Biotech & Neuro-Diagnostics [STOK, KRSA, CBLL]
- Seed descriptions: GRRR: Technology / Software - Infrastructure — Security, network, IoT software solutions; NUAI: Digital infrastructure, power for AI hyperscalers; BORR: Shallow-water offshore drilling, oil & gas contractor; KRSA: Brain-penetrant antibodies, neurodegenerative disease; CRMD: Healthcare / Biotechnology — Antibiotic lock solution for catheter-related bloodstream inf; RBLX: Communication Services / Electronic Gaming & Multimedia — User-generated gaming platform, ; ABSI: Clinical biotech, antibody therapeutic development; MPT: Real Estate / REIT - Healthcare Facilities — Hospital real estate net-lease REIT; JBI: Industrials / Building Products & Equipment — Self-storage & commercial building doors; RMIX: Sustainable concrete, recycled materials; IAM: Healthcare / Biotechnology — AI-driven small molecule drug discovery; CTKB: Healthcare / Medical Devices — Flow cytometry instruments & reagents; CBLL: EEG medical devices, point-of-care neurology

## 2026-11-25
- weekly lists as of 2026-11-25 / 2026-11-24 · admitted 13 · seeds 13 (13 described, shown) · co-pooled weekly leaders shown 2 · names in the call 14 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-25T17:03:35.352239-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 68 discovery candidates into 4 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: covered AMTM, ANF, ANRO, COGT, DNTH, GAP, GLOB, INSM, KYMR, MIRM, MLTX, NAMS, STOK, TGLS, VRDN, ZS
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| CCCC | 5 | $3.26 | yes | +32% | unscored | Healthcare | yes |
| EMBC | 6 | $7.92 |  | +30% | unscored | Healthcare | yes |
| CELC | 8 | $71.74 |  | +29% | 48 | Healthcare | yes |
| GRRR | 9 | $8.80 |  | +28% | unscored | Technology | yes |
| BRVE | 10 | $23.51 |  | +27% | 95 | Healthcare | yes |
| CRMD | 11 | $5.69 |  | +26% | 32 | Healthcare | yes |
| BORR | 12 | $4.08 | yes | +26% | unscored | Energy | yes |
| KRSA | 14 | $41.19 |  | +24% | unscored | Healthcare | yes |
| CYTK | 24 | $60.58 |  | +18% | 27 | Healthcare | yes |
| RBLX | 30 | $55.63 |  | +18% | 92 | Communication Services | yes |
| JBI | 34 | $3.78 | yes | +17% | unscored | Industrials | yes |
| FRHC | 39 | $175.58 |  | +16% | 57 | Financial Services | yes |
| AVBP | 43 | $12.61 |  | +16% | 12 | Healthcare | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): CAR (#38, velocity pool), CAR (#38, turner pool)

**Proposed (raw model output): 0**
- Declined by the model: CCCC/CELC/AVBP/KRSA/BRVE/CYTK: Different biotech modalities; no shared specific driver; CAR: Single stock; no peers in cluster; EMBC/CRMD/JBI/GRRR/BORR/RBLX/FRHC: Unrelated businesses; no common driver
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 0 
- Seed descriptions: CCCC: Healthcare / Biotechnology — Targeted protein degrader drug candidates; EMBC: Healthcare / Medical Instruments & Supplies — Diabetes injection devices, pen needles; CELC: Healthcare / Biotechnology — Targeted cancer therapy drug development; GRRR: Technology / Software - Infrastructure — Security, network, IoT software solutions; BRVE: Clinical-stage cardiology, hypertrophic cardiomyopathy drugs; CRMD: Healthcare / Biotechnology — Antibiotic lock solution for catheter-related bloodstream inf; BORR: Shallow-water offshore drilling, oil & gas contractor; KRSA: Brain-penetrant antibodies, neurodegenerative disease; CYTK: Muscle activators, cardiac/metabolic treatments; RBLX: Communication Services / Electronic Gaming & Multimedia — User-generated gaming platform, ; JBI: Industrials / Building Products & Equipment — Self-storage & commercial building doors; FRHC: Financial Services / Financial Conglomerates — Securities brokerage, banking, insurance se; AVBP: Clinical-stage biotech, cancer medicines

## 2026-11-27
- weekly lists as of 2026-11-27 / 2026-11-25 · admitted 14 · seeds 14 (14 described, shown) · co-pooled weekly leaders shown 3 · names in the call 17 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-27T17:03:50.853135-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 70 discovery candidates into 4 call(s) of <= 22 names
- LAES: in no production pool, QNT: in no production pool, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: already_pooled RBLX, VERA; covered ANF, BRVE, COGT, DNTH, GAP, GLOB, KYMR, NAMS, STOK, TGLS, VKTX, VRDN
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| CCCC | 3 | $3.54 | yes | +45% | unscored | Healthcare | yes |
| TROX | 4 | $2.35 | yes | +43% | unscored | Basic Materials | yes |
| GRRR | 5 | $8.72 |  | +39% | unscored | Technology | yes |
| FLNC | 7 | $5.19 |  | +36% | 11 | Utilities | yes |
| HELP | 8 | $9.13 |  | +35% | 52 | Healthcare | yes |
| EMBC | 10 | $8.15 |  | +32% | unscored | Healthcare | yes |
| KDK | 11 | $1.27 | yes | +31% | unscored | Technology | yes |
| BORR | 16 | $4.17 | yes | +28% | unscored | Energy | yes |
| CELC | 21 | $70.93 |  | +26% | 47 | Healthcare | yes |
| AVTX | 30 | $8.31 |  | +23% | 34 | Healthcare | yes |
| MLTX | 31 | $13.52 |  | +23% | 70 | Healthcare | yes |
| OBX | 40 | $14.68 |  | +21% | unscored | Healthcare | yes |
| AMLX | 43 | $31.56 |  | +20% | 91 | Healthcare | yes |
| MNPR | 48 | $83.77 |  | +19% | 58 | Healthcare | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): VERA (#15, velocity pool), PINS (#44, velocity pool), RBLX (#26, velocity pool)

**Proposed (raw model output): 1**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Clinical-Stage Immune-Mediated Inflammatory Disease Biotech (IgAN, IL-17, IL-1β) | VERA+, MLTX*, AVTX* | Healthcare |  |  |  | pass | yes (call 2 of 4) |  |
- _Clinical-Stage Immune-Mediated Inflammatory Disease Biotech (IgAN, IL-17, IL-1β)_ thesis: Clinical-stage immunology developers targeting specific immune pathways (IgA nephropathy B-cell/APRIL, IL-17 nanobody for skin and joint disease, IL-1β) are seeing sharp RS and weekly price breakouts. VERA has a large RS jump, and MLTX and AVTX are weekly leaders. The group looks like a pathway-specific rotation inside immunology.
- Declined by the model: CELC/CCCC/OBX/MNPR: Oncology modalities too heterogeneous; overlaps existing oncology theme; PINS/RBLX: Different business models; only superficial platform similarity; FLNC/BORR/TROX/GRRR/KDK/EMBC/HELP/AMLX: No shared specific driver among them
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Clinical-Stage Immune-Mediated Inflammatory Disease Biotech (IgAN, IL-17, IL-1β) [VERA, MLTX, AVTX]
- Seed descriptions: CCCC: Healthcare / Biotechnology — Targeted protein degrader drug candidates; TROX: Titanium dioxide pigment, vertical integration chemicals; GRRR: Technology / Software - Infrastructure — Security, network, IoT software solutions; FLNC: Utilities / Utilities - Renewable — Energy storage systems, battery optimization; HELP: Psychiatric & neurological disorder therapies, clinical-stage biotech; EMBC: Healthcare / Medical Instruments & Supplies — Diabetes injection devices, pen needles; KDK: Technology / Software - Infrastructure — Autonomous trucking driver software; BORR: Shallow-water offshore drilling, oil & gas contractor; CELC: Healthcare / Biotechnology — Targeted cancer therapy drug development; AVTX: Healthcare / Biotechnology — IL-1ß immunotherapy treatments, clinical stage; MLTX: Biotech, inflammatory skin & joint diseases; OBX: Engineered cell therapy, OBX-115 TIL oncology; AMLX: Pharma, neurodegenerative disease treatments; MNPR: Cancer immunotherapy, late-stage clinical programs

## 2026-11-30
- weekly lists as of 2026-11-30 / 2026-11-27 · admitted 17 · seeds 17 (17 described, shown) · co-pooled weekly leaders shown 3 · names in the call 20 · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-11-30T17:03:26.860498-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 74 discovery candidates into 4 call(s) of <= 22 names
- LAES: call 3, QNT: call 3, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: already_pooled VKTX; covered ANF, COGT, KYMR, NAMS, STOK, VERA, XP
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| LAES | 2 | $1.74 | yes | +81% | unscored | Technology | yes |
| KDK | 3 | $1.46 | yes | +71% | unscored | Technology | yes |
| ASPI | 4 | $1.72 | yes | +56% | unscored | Basic Materials | yes |
| TROX | 5 | $2.24 | yes | +54% | unscored | Basic Materials | yes |
| FLNC | 6 | $5.27 |  | +52% | 15 | Utilities | yes |
| HELP | 8 | $9.11 |  | +49% | 43 | Healthcare | yes |
| GRRR | 9 | $7.82 |  | +49% | unscored | Technology | yes |
| CCCC | 16 | $3.41 | yes | +38% | unscored | Healthcare | yes |
| CELC | 19 | $72.43 |  | +36% | 49 | Healthcare | yes |
| TMC | 20 | $2.06 | yes | +36% | unscored | Basic Materials | yes |
| OBX | 23 | $16.15 |  | +35% | unscored | Healthcare | yes |
| QNT | 27 | $36.95 |  | +33% | 9 | Technology | yes |
| INTR | 32 | $4.76 | yes | +32% | unscored | Financial Services | yes |
| EMBC | 34 | $7.95 |  | +32% | unscored | Healthcare | yes |
| PBLS | 40 | $35.73 |  | +30% | 92 | Healthcare | yes |
| BORR | 42 | $4.42 | yes | +30% | unscored | Energy | yes |
| BBD | 47 | $2.87 | yes | +29% | unscored | Financial Services | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): ATEX (#11, velocity pool), SMMT (#1, velocity pool), VKTX (#36, turner pool)

**Proposed (raw model output): 1**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Clinical-Stage Oncology Drug Developers (Targeted, Degrader, Cell & Bispecific Therapies) | CCCC*, CELC*, OBX*, SMMT+ | Healthcare |  |  |  | pass | yes (call 2 of 4) |  |
- _Clinical-Stage Oncology Drug Developers (Targeted, Degrader, Cell & Bispecific Therapies)_ thesis: Several clinical-stage cancer developers are breaking out together. They include CCCC (protein degraders), CELC (targeted therapy), OBX (TIL cell therapy) and SMMT (bispecific antibody). The price action points to capital rotating into oncology pipeline names on clinical data and catalyst expectations.
- Declined by the model: LAES/QNT/GRRR: Quantum/security drivers differ; weak evidence; INTR/BBD: Only two; Brazil theme already exists; VKTX/PBLS/EMBC: Obesity theme exists; EMBC is a device, not a peptide drug; ASPI/TMC/TROX: Different materials businesses, no shared driver; BORR/FLNC/KDK/HELP/ATEX: No peer cluster among these
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Clinical-Stage Oncology Drug Developers (Targeted, Degrader, Cell & Bispecific Therapies) [CCCC, CELC, OBX, SMMT]
- Seed descriptions: LAES: Technology / Semiconductors — Secure semiconductors, post-quantum cryptography chips; KDK: Technology / Software - Infrastructure — Autonomous trucking driver software; ASPI: Basic Materials / Specialty Chemicals — Stable isotope production & advanced materials; TROX: Titanium dioxide pigment, vertical integration chemicals; FLNC: Utilities / Utilities - Renewable — Energy storage systems, battery optimization; HELP: Psychiatric & neurological disorder therapies, clinical-stage biotech; GRRR: Technology / Software - Infrastructure — Security, network, IoT software solutions; CCCC: Healthcare / Biotechnology — Targeted protein degrader drug candidates; CELC: Healthcare / Biotechnology — Targeted cancer therapy drug development; TMC: Basic Materials / Other Industrial Metals & Mining — Deep-sea polymetallic nodule mining (; OBX: Engineered cell therapy, OBX-115 TIL oncology; QNT: Quantum computing hardware & software; INTR: Financial Services / Banks - Regional — Digital banking, payments, fintech services Brazil; EMBC: Healthcare / Medical Instruments & Supplies — Diabetes injection devices, pen needles; PBLS: Helical peptide therapeutics, clinical stage; BORR: Shallow-water offshore drilling, oil & gas contractor; BBD: Financial Services / Banks - Regional — Brazilian retail banking & insurance

## 2026-12-01
- weekly lists as of 2026-12-01 / 2026-11-30 · admitted 23 · seeds 23 (23 described, shown) · co-pooled weekly leaders shown 2 · names in the call 25 (⚠ over production's 22-name batch) · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-12-01T17:01:03.105929-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 77 discovery candidates into 4 call(s) of <= 22 names
- LAES: call 3, QNT: call 4, XNDU: in no production pool — they would NOT all share one production call
- On both weekly lists but not admitted: already_pooled ATEX, AVEX; covered ANF, BE, COGT, SMMT, STOK, VERA
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| LAES | 3 | $2.22 | yes | +119% | unscored | Technology | yes |
| KDK | 5 | $1.51 | yes | +56% | unscored | Technology | yes |
| FLNC | 6 | $5.84 |  | +54% | 38 | Utilities | yes |
| AGLT | 8 | $8.77 |  | +49% | 24 | Technology | yes |
| TMC | 10 | $2.36 | yes | +44% | unscored | Basic Materials | yes |
| HELP | 11 | $9.04 |  | +44% | 51 | Healthcare | yes |
| SANA | 14 | $2.50 | yes | +43% | unscored | Healthcare | yes |
| EMBC | 15 | $8.11 |  | +41% | unscored | Healthcare | yes |
| EOSE | 16 | $1.79 | yes | +41% | unscored | Industrials | yes |
| TROX | 17 | $2.30 | yes | +40% | unscored | Basic Materials | yes |
| OBX | 18 | $17.06 |  | +39% | 98 | Healthcare | yes |
| ASPI | 21 | $1.60 | yes | +36% | unscored | Basic Materials | yes |
| SHAZ | 25 | $25.99 |  | +34% | 33 | Technology | yes |
| AADX | 26 | $8.83 |  | +34% | 1 | Industrials | yes |
| RCAT | 27 | $2.52 | yes | +33% | unscored | Industrials | yes |
| VSTM | 29 | $8.79 |  | +32% | 86 | Healthcare | yes |
| NN | 30 | $11.19 |  | +32% | 50 | Technology | yes |
| QNT | 32 | $39.21 |  | +31% | 7 | Technology | yes |
| CELC | 35 | $74.43 |  | +30% | 64 | Healthcare | yes |
| HYMC | 36 | $16.94 |  | +29% | 9 | Basic Materials | yes |
| CCCC | 41 | $3.41 | yes | +27% | unscored | Healthcare | yes |
| INTR | 42 | $4.69 | yes | +27% | unscored | Financial Services | yes |
| IAM | 47 | $18.99 |  | +27% | unscored | Healthcare | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): ATEX (#12, velocity pool), AVEX (#45, velocity pool)

**Proposed (raw model output): 2**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Drone & Unmanned Systems Defense Technology | AVEX+, RCAT*, AADX* | Industrials |  |  |  | pass | yes (call 3 of 4) |  |
| Grid & Battery Energy Storage Systems | FLNC*, EOSE*, AGLT* | Industrials, Technology, Utilities | NOISE |  | 3 industries/sectors | pass | SPLIT across calls 3/4 (FLNC->4, EOSE->3, AGLT->3) |  |
- _Drone & Unmanned Systems Defense Technology_ thesis: Small-cap drone and unmanned aerial system makers are surging on defense-spending momentum and demand for autonomous military platforms. Velocity accelerator AVEX and weekly leaders RCAT and AADX are all moving together.
- _Grid & Battery Energy Storage Systems_ thesis: Energy storage system makers are rallying sharply on demand for grid-scale storage and for data-center power. Lithium-ion optimization and zinc-based battery players are moving together.
- Declined by the model: OBX/SANA/VSTM/CELC/CCCC/IAM/HELP: Diverse biotech modalities, no shared specific driver; LAES/QNT: Only two; quantum security vs computing differ; ATEX/NN: Different businesses, no shared driver; TMC/TROX/ASPI/HYMC: Unrelated materials businesses; INTR: Single stock; existing Brazil theme covers it; KDK/SHAZ/EMBC: Unrelated businesses
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Drone & Unmanned Systems Defense Technology [AVEX, RCAT, AADX]
- Seed descriptions: LAES: Technology / Semiconductors — Secure semiconductors, post-quantum cryptography chips; KDK: Technology / Software - Infrastructure — Autonomous trucking driver software; FLNC: Utilities / Utilities - Renewable — Energy storage systems, battery optimization; AGLT: Humanoid robots, warehouse automation; TMC: Basic Materials / Other Industrial Metals & Mining — Deep-sea polymetallic nodule mining (; HELP: Psychiatric & neurological disorder therapies, clinical-stage biotech; SANA: Healthcare / Biotechnology — Engineered cell therapy drug development; EMBC: Healthcare / Medical Instruments & Supplies — Diabetes injection devices, pen needles; EOSE: Industrials / Electrical Equipment & Parts — Zinc-based battery energy storage systems; TROX: Titanium dioxide pigment, vertical integration chemicals; OBX: Engineered cell therapy, OBX-115 TIL oncology; ASPI: Basic Materials / Specialty Chemicals — Stable isotope production & advanced materials; SHAZ: AI infrastructure, cloud GPU platforms; AADX: Aerospace & defense subsystems, space launch; RCAT: Industrials / Aerospace & Defense — Drone & robotic solutions, defense applications; VSTM: Cancer treatment drugs, development-stage biotech; NN: Positioning, navigation, timing infrastructure; QNT: Quantum computing hardware & software; CELC: Healthcare / Biotechnology — Targeted cancer therapy drug development; HYMC: Gold and silver mining, exploration; CCCC: Healthcare / Biotechnology — Targeted protein degrader drug candidates; INTR: Financial Services / Banks - Regional — Digital banking, payments, fintech services Brazil; IAM: Healthcare / Biotechnology — AI-driven small molecule drug discovery

## 2026-12-02
- weekly lists as of 2026-12-02 / 2026-12-01 · admitted 21 · seeds 21 (21 described, shown) · co-pooled weekly leaders shown 4 · names in the call 23 (⚠ over production's 22-name batch) · already_pooled source: date-keyed readers
- Validation removals (revalidated-out + bans) counted up to 2026-12-02T17:04:12.171324-05:00 (global_ticker_ban_active row, the seed-load point)
- Production would split this night's 78 discovery candidates into 4 call(s) of <= 22 names
- LAES: call 3, QNT: call 4, XNDU: call 4 — they would NOT all share one production call
- On both weekly lists but not admitted: already_pooled ATEX, AVEX; covered BE, NN, PSIX, SMMT; revalidated_out SMMT
- Model calls: discovery stop=tool_use

| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |
|---|---|---|---|---|---|---|---|
| LAES | 1 | $3.01 | yes | +209% | unscored | Technology | yes |
| ASPI | 3 | $2.43 | yes | +123% | unscored | Basic Materials | yes |
| BYND | 4 | $6.18 |  | +67% | unscored | Consumer Defensive | yes |
| SHAZ | 5 | $27.12 |  | +62% | 27 | Technology | yes |
| KDK | 6 | $1.71 | yes | +57% | unscored | Technology | yes |
| AGLT | 7 | $8.43 |  | +56% | 12 | Technology | yes |
| FCEL | 8 | $11.00 |  | +55% | 22 | Industrials | yes |
| QNT | 12 | $43.99 |  | +45% | 58 | Technology | yes |
| TMC | 18 | $2.35 | yes | +43% | unscored | Basic Materials | yes |
| FLNC | 19 | $5.86 |  | +43% | 40 | Utilities | yes |
| RCAT | 20 | $2.46 | yes | +43% | unscored | Industrials | yes |
| EOSE | 21 | $1.75 | yes | +41% | unscored | Industrials | yes |
| HUT | 22 | $67.99 |  | +41% | 44 | Financial Services | yes |
| XNDU | 23 | $2.78 | yes | +40% | unscored | Technology | yes |
| SANA | 26 | $2.75 | yes | +39% | unscored | Healthcare | yes |
| NRGV | 33 | $3.78 | yes | +36% | unscored | Utilities | yes |
| OBX | 35 | $18.10 |  | +34% | 99 | Healthcare | yes |
| ACDC | 36 | $3.70 | yes | +34% | unscored | Energy | yes |
| AADX | 39 | $8.58 |  | +33% | 4 | Industrials | yes |
| HYMC | 42 | $16.99 |  | +32% | 14 | Basic Materials | yes |
| AMPX | 46 | $7.50 |  | +31% | 9 | Industrials | yes |

Co-pooled weekly leaders (production shows them in another pool, not as seeds): ATEX (#10, uncovered pool), ATEX (#10, velocity pool), AVEX (#25, velocity pool), AVEX (#25, turner pool)

**Proposed (raw model output): 2**

| theme | members | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | one production call? (estimate, A1) | operator: noise? name fits? |
|---|---|---|---|---|---|---|---|---|
| Grid-Scale & Stationary Battery Energy Storage Systems | FLNC*, EOSE*, NRGV* | Industrials, Utilities |  |  | 2 industries/sectors | pass | SPLIT across calls 3/4 (FLNC->4, EOSE->3, NRGV->4) |  |
| Quantum Computing & Quantum-Security Technology | QNT*, XNDU*, LAES* | Technology |  |  | 2 industries/sectors | pass | SPLIT across calls 3/4 (QNT->4, XNDU->4, LAES->3) |  |
- _Grid-Scale & Stationary Battery Energy Storage Systems_ thesis: Battery storage system developers FLNC, EOSE and NRGV all surged together over the past week, suggesting a shared catalyst in grid and data-center storage demand. This is early price-action clustering in non-lithium and utility-scale storage.
- _Quantum Computing & Quantum-Security Technology_ thesis: Quantum hardware/software names (QNT, XNDU) and post-quantum cryptography chip maker LAES are spiking together, pointing to a renewed speculative quantum-computing bid. The shared driver is the quantum computing narrative on both the compute and security sides.
- Declined by the model: AVEX/RCAT/AADX: AADX not a drone business; weak fit; KDK/AGLT: Only two; autonomy vs humanoid robotics differ; SANA/OBX: Two weekly leaders only; need three; HUT/SHAZ: Different drivers, only two; ATEX: Single stock, no cluster; AMPX/FCEL: Weak RS; different technologies than storage systems
- Proposals left after discovery's own strips + the 3-name guard (NOT births, A11): 1 Quantum Computing & Quantum-Security Technology [QNT, XNDU, LAES] · dropped by the 3-name guard: Grid-Scale & Stationary Battery Energy Storage Systems
- Seed descriptions: LAES: Technology / Semiconductors — Secure semiconductors, post-quantum cryptography chips; ASPI: Basic Materials / Specialty Chemicals — Stable isotope production & advanced materials; BYND: Consumer Defensive / Packaged Foods — Plant-based meat products; SHAZ: AI infrastructure, cloud GPU platforms; KDK: Technology / Software - Infrastructure — Autonomous trucking driver software; AGLT: Humanoid robots, warehouse automation; FCEL: Fuel cells, clean power generation; QNT: Quantum computing hardware & software; TMC: Basic Materials / Other Industrial Metals & Mining — Deep-sea polymetallic nodule mining (; FLNC: Utilities / Utilities - Renewable — Energy storage systems, battery optimization; RCAT: Industrials / Aerospace & Defense — Drone & robotic solutions, defense applications; EOSE: Industrials / Electrical Equipment & Parts — Zinc-based battery energy storage systems; HUT: Financial Services / Capital Markets — Bitcoin mining & energy infrastructure; XNDU: Technology / Software - Infrastructure — Photonic quantum computing hardware & software; SANA: Healthcare / Biotechnology — Engineered cell therapy drug development; NRGV: Industrials / Electrical Equipment & Parts — Utility-scale battery energy storage systems; OBX: Engineered cell therapy, OBX-115 TIL oncology; ACDC: Oil services, hydraulic fracturing; AADX: Aerospace & defense subsystems, space launch; HYMC: Gold and silver mining, exploration; AMPX: Industrials / Electrical Equipment & Parts — Lithium-ion batteries, silicon anode

## Summary
- Nights run: 10 of 10
- Seeds a night: avg 15.1 (min 11, max 23)
- Themes proposed: 10 (10 holding a seed; 10 of those pass the 3-name guard)
- Mixed, seed + a name already in a theme: 0/10 = 0%
- Mixed, more than one industry or sector (a cross-industry catalyst group trips this too): 4/10 = 40%
- Mixed, seed + a name the model was not shown: 0/10 = 0%
- Mixed, any arm: 4/10 = 40%
- Noise (3+ sectors) among seed-holding themes: 2/10 = 20%
- Names flagged generic by the naming heuristic: 0 of 10
- themes whose members would be split across production calls: 4 of 10 (proposed themes on nights with a production batch split; the one-call grouping above is a ceiling)
- PQC-style names:
  - LAES: seed on 3 night(s) (2026-11-30, 2026-12-01, 2026-12-02); in a proposed theme: 2026-12-02: Quantum Computing & Quantum-Security Technology
  - QNT: seed on 3 night(s) (2026-11-30, 2026-12-01, 2026-12-02); in a proposed theme: 2026-12-02: Quantum Computing & Quantum-Security Technology
  - XNDU: seed on 1 night(s) (2026-12-02); in a proposed theme: 2026-12-02: Quantum Computing & Quantum-Security Technology
- LLM spend: $0.38 over 12 call(s)
