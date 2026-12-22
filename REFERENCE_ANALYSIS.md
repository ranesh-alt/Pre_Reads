# What the reference pre-reads taught us (27 hand-written rows, Nov-Dec 2026)

| Column | Pattern in the references | What the generator now does |
|---|---|---|
| Funding | 21 of 21 funded rows use **US$** (`Total Funding Amount: $12.4M`, `Latest Funding Amount`, `Latest Funding Date: DD/MM/YY`); 5 say `Unfunded`, 1 `-` | Leads with US$; for Indian companies the checked ₹ figure stays in brackets (`~$54.7M (₹481 Cr)`); `Unfunded` / `-` used as in the sheet |
| Revenue | 25 of 27 are `-`; the one figure is `ARR: $10M (Sep 2025, per …)` | `-` unless a sourced figure exists; metric + period + source |
| Team pedigree | `Yes - Employees from IIT Delhi (2), IIT Madras (1)…` or `No - None of the N employees … are from Tier-1 institutes` | Schools ordered by count; explicit `No - …` sentence |
| Rapport points | 3-7 points (mostly 4-5): institute, transitions, sectors, relocations, career breaks, certifications | 4-7 points, in that order of preference |
| BSL | Cohort 3 + Cohort 4 in 26 of 27 rows; `C4 -> None (no <sector> companies in C4 BSL)` | Same; the final pre-read names only cohorts with companies |
| Relevant students | Always 3; newer rows use the paragraph form `(N-M YOE) was most recently …` | Unchanged (already the newer form) |
| Why is this relevant? | Name + LinkedIn + ~YOE + role + company one-liner + funding + **founders with ex-companies / lineage** | Template now includes the founders sentence |
| Examples | Writer saw 3 examples (F&B, AI, health) | 5 examples: + a fintech product PoC and a US SaaS company |

QA changes: the $/₹ check now compares a figure only with its bracketed conversion, so a ₹ total next to a $ valuation is no longer flagged, while `$70.6M (₹481 Cr)` still is (23% apart).
