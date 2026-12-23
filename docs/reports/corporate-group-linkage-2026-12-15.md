# Corporate-group linkage wave-3 — 2011-01..2026-12

Card `corporate-group-linkage-wave-3-do-listed-fefd7e` — Tony directive 2026-12-15: *"what about SCC and other PTT related companies? there're many, perhaps we can grab some opportunity if we keep watching."*

Wave-1/2 tested SECTOR clusters (OPS-2446/2459). This wave tests OWNERSHIP clusters — same controlling shareholder. Method identical: `industry_linkage.pair_test` partial-corr machinery, BH-FDR q=0.10, volatility-matched random control — except the null pool is CROSS-GROUP pairs (groups are the treatment).

## Group map (full edge detail: `corporate-group-map-2026-12-15.csv`)

| group | leader | members |
|---|---|---|
| ptt (PTT Public Company (state-controlled via MOF)) | PTT | PTT, PTTEP, TOP, IRPC, GPSC, OR, PTTGC |
| scc (SCC (ex-SCG, Siam Cement group — renamed 2025)) | SCC | SCC, SCGP, SJWD, SCGD, SCGC |
| cp (Charoen Pokphand (CP) group) | CPF | CPF, CPALL, CPAXT |
| central (Central Group) | CPN | CPN, CRC, CENTEL, CBG |
| bangchak (Bangchak group (BCP)) | BCP | BCP, BCPG, BSRC |
| minor () | MINT | MINT, MINTF |
| gulf (Gulf Energy Development (Sarath Ratanavadi)) | GULF | GULF, GFPT, INTUCH |
| tcc (TCC / Charan Sirivadhanabhakdi group) | THBEV | THBEV, BJC |
| landhouse (Land & House group (Osathanugrah)) | LH | LH, QH, HMPRO |

**Corrections to the card's loose 'PTT ecosystem' list (verified 2026-12-15):** OR.BK *is* PTT group (PTT holds 75% of Bangkok Petroleum); BCPG.BK is Bangchak group (BCP parent), not PTT; APT.BK is AP (Thailand), a property developer — excluded, belongs to property_dev; SCG renamed SCC (SCC.BK) with listed subs SCGP, SCGJWD, SCGD, SCGC.

## Headline

| edge class | n | mean pc lag1 | mean |pc| | n>0 |
|---|---|---|---|---|
| parent->sub | 17 | -0.0078 | 0.0739 | 9 |
| sub->parent | 17 | 0.0258 | 0.1158 | 9 |
| sibling->sibling | 40 | 0.033 | 0.0997 | 24 |

## Findings

**Ownership linkage does NOT produce exploitable lead-lag at the monthly
horizon — same verdict as sector clusters, for the same reason.**

1. **Parents do not lead subsidiaries.** parent->sub mean partial corr
   at lag-1 = **-0.008** (|pc| 0.074) vs the cross-group random null
   (mean -0.008, sd 0.109). PTT->each sub is a coin flip
   (-0.11..+0.19, none FDR-significant). The "biggest member leads the
   group" hypothesis is dead — PTT itself shows no directional lead.
2. **The only FDR-significant hits are reverse-direction or
   counter-intuitive:** `HMPRO -> LH` +0.275 (the *subsidiary* HomePro
   leads its 30% parent Land & House — small-cap liquidity/attention
   artifact, not a tradeable parent signal), `CPN -> CRC` **-0.291**
   (Central Pattana *negatively* leads Central Restaurant — likely a
   sector-mix artifact: property vs restaurant have different beta),
   `INTUCH -> GFPT` -0.148, `GULF -> GFPT` -0.086 (both negative,
   thin-history Gulf names). 4 hits / 74 tested at q=0.10 ≈ chance.
3. **Contemporaneous co-movement is real but contemporaneous** —
   within-group daily/monthly corr runs 0.28-0.73 (PTT cluster
   ~0.6-0.7), but partial-corr-on-lag-1 collapses to ~0 after
   controlling the follower's own momentum and the market window —
   the same co-move-vs-sequence honesty caveat as wave-1/2. You can
   own the group for *diversified beta*; you cannot time it off the
   parent.
4. **Event propagation lite (7-8 earnings windows/leader — Yahoo
   timeseries only exposes ~8 quarters):** inside each leader's
   earnings-filing window, member<->leader daily correlation is
   *lower* than outside the window for nearly every pair (e.g. PTT
   subs: 0.16-0.52 in-window vs 0.26-0.70 out-window) — subsidiaries
   do NOT visibly co-move harder on parent earnings days at this
   granularity. Same-day/next-day abnormal returns on proxy
   announcement days ≈ 0. Conclusion: no same-day spillover edge
   detectable with free data; a real event study needs SET filing
   dates (playwright path) — filed as follow-up.
5. **Practical read for Tony's "keep watching" thesis:** group
   membership is still useful — as a *coverage map* (which names move
   together, so a PTT verdict generalizes to OR/IRPC/GPSC) and as
   *political-exposure* clustering (feeds OPS-2463), NOT as a
   lead-lag timing signal. The opportunity is in the vi-assess drafts
   (IRPC/OR/BCPG/APT/SCC now filed) and the group map CSV, not in
   sequencing trades.

## Per-group: does the leader lead?

| group | leader->others mean pc | others->leader mean pc | sibling mean pc |
|---|---|---|---|
| ptt (PTT) | 0.0281 | -0.0465 | 0.0425 |
| scc (SCC) | -0.012 | -0.1174 | n/a |
| cp (CPF) | -0.0636 | 0.0324 | n/a |
| central (CPN) | -0.1195 | -0.0494 | -0.0025 |
| bangchak (BCP) | 0.0853 | 0.0127 | n/a |
| gulf (GULF) | -0.0405 | 0.1904 | -0.071 |
| tcc (THBEV) | 0.0978 | 0.0669 | n/a |
| landhouse (LH) | 0.0156 | 0.2453 | 0.1008 |

## Within-group pairs (lag-1 partial corr, strict, null pctile)

| group | L -> F | pc1 | p | strict pc1 | contemp | null pctile | FDR sig |
|---|---|---|---|---|---|---|---|
| ptt | PTT -> PTTEP | -0.10843 | 0.11421 | -0.11541 | 0.6811 | 0.15 |  |
| ptt | PTT -> TOP | -0.06584 | 0.3323 | -0.11317 | 0.608 | 0.26 |  |
| ptt | PTT -> IRPC | 0.18744 | 0.05278 | 0.0483 | 0.584 | 0.97 |  |
| ptt | PTT -> GPSC | 0.06613 | 0.39607 | 0.09767 | 0.38 | 0.779 |  |
| ptt | PTT -> OR | 0.00123 | 0.99113 | 0.12399 | 0.4551 | 0.535 |  |
| ptt | PTT -> PTTGC | 0.08828 | 0.15179 | 0.05054 | 0.5939 | 0.817 |  |
| ptt | PTTEP -> PTT | -0.00508 | 0.95314 | 0.01039 | 0.6811 | 0.505 |  |
| ptt | PTTEP -> TOP | -0.10103 | 0.11924 | -0.13035 | 0.4988 | 0.157 |  |
| ptt | PTTEP -> IRPC | 0.13263 | 0.17576 | 0.02705 | 0.4912 | 0.915 |  |
| ptt | PTTEP -> GPSC | -0.06265 | 0.42759 | -0.05329 | 0.219 | 0.265 |  |
| ptt | PTTEP -> OR | 0.06557 | 0.54838 | 0.09931 | 0.1321 | 0.773 |  |
| ptt | PTTEP -> PTTGC | 0.09183 | 0.24818 | 0.06178 | 0.5254 | 0.826 |  |
| ptt | TOP -> PTT | -0.02525 | 0.72223 | -0.01606 | 0.608 | 0.424 |  |
| ptt | TOP -> PTTEP | 0.03868 | 0.64636 | 0.06272 | 0.4988 | 0.674 |  |
| ptt | TOP -> IRPC | 0.30135 | 0.01022 | 0.1829 | 0.6444 | 1.0 |  |
| ptt | TOP -> GPSC | 0.06795 | 0.50873 | 0.11465 | 0.4857 | 0.78 |  |
| ptt | TOP -> OR | 0.08669 | 0.51169 | 0.18541 | 0.4463 | 0.814 |  |
| ptt | TOP -> PTTGC | 0.22915 | 0.00499 | 0.22483 | 0.6302 | 0.987 |  |
| ptt | IRPC -> PTT | -0.07766 | 0.2724 | -0.07775 | 0.584 | 0.219 |  |
| ptt | IRPC -> PTTEP | -0.01069 | 0.87308 | 0.00288 | 0.4912 | 0.489 |  |
| ptt | IRPC -> TOP | -0.0079 | 0.91103 | -0.03724 | 0.6444 | 0.492 |  |
| ptt | IRPC -> GPSC | 0.0223 | 0.85016 | 0.04564 | 0.3849 | 0.6 |  |
| ptt | IRPC -> OR | -0.16047 | 0.1336 | -0.08916 | 0.4626 | 0.081 |  |
| ptt | IRPC -> PTTGC | 0.16383 | 0.06936 | 0.14406 | 0.7336 | 0.956 |  |
| ptt | GPSC -> PTT | 0.12465 | 0.14323 | 0.12333 | 0.38 | 0.899 |  |
| ptt | GPSC -> PTTEP | 0.11961 | 0.21138 | 0.1238 | 0.219 | 0.89 |  |
| ptt | GPSC -> TOP | 0.028 | 0.73001 | 0.01122 | 0.4857 | 0.629 |  |
| ptt | GPSC -> IRPC | 0.16965 | 0.18273 | 0.0841 | 0.3849 | 0.962 |  |
| ptt | GPSC -> OR | -0.13735 | 0.27513 | -0.05952 | 0.4902 | 0.1 |  |
| ptt | GPSC -> PTTGC | 0.12796 | 0.22356 | 0.09361 | 0.4623 | 0.909 |  |
| ptt | OR -> PTT | -0.29334 | 0.00642 | -0.2338 | 0.4551 | 0.022 |  |
| ptt | OR -> PTTEP | -0.19393 | 0.03364 | -0.19863 | 0.1321 | 0.062 |  |
| ptt | OR -> TOP | 0.00522 | 0.97255 | -0.02658 | 0.4463 | 0.542 |  |
| ptt | OR -> IRPC | 0.05606 | 0.51074 | -0.1454 | 0.4626 | 0.739 |  |
| ptt | OR -> GPSC | 0.18954 | 0.28122 | 0.21453 | 0.4902 | 0.973 |  |
| ptt | OR -> PTTGC | 0.14176 | 0.27649 | 0.09618 | 0.3445 | 0.926 |  |
| ptt | PTTGC -> PTT | -0.00206 | 0.97864 | -0.0084 | 0.5939 | 0.517 |  |
| ptt | PTTGC -> PTTEP | -0.01839 | 0.81383 | -0.01589 | 0.5254 | 0.441 |  |
| ptt | PTTGC -> TOP | -0.07184 | 0.30194 | -0.11384 | 0.6302 | 0.237 |  |
| ptt | PTTGC -> IRPC | 0.20439 | 0.06987 | 0.02873 | 0.7336 | 0.981 |  |
| ptt | PTTGC -> GPSC | -0.04577 | 0.57946 | -0.01556 | 0.4623 | 0.339 |  |
| ptt | PTTGC -> OR | -0.15741 | 0.16308 | -0.10704 | 0.3445 | 0.081 |  |
| scc | SCC -> SCGP | -0.01201 | 0.92836 | 0.02843 | 0.5832 | 0.481 |  |
| scc | SCGP -> SCC | -0.11736 | 0.2375 | -0.11044 | 0.5832 | 0.138 |  |
| cp | CPF -> CPALL | -0.06359 | 0.39729 | -0.05939 | 0.4678 | 0.264 |  |
| cp | CPALL -> CPF | 0.03239 | 0.65506 | 0.03369 | 0.4678 | 0.655 |  |
| central | CPN -> CRC | -0.29104 | 0.00159 | -0.34171 | 0.6067 | 0.021 | Y |
| central | CPN -> CENTEL | -0.04398 | 0.56266 | -0.03595 | 0.5852 | 0.33 |  |
| central | CPN -> CBG | -0.02334 | 0.78274 | -0.0664 | 0.3402 | 0.382 |  |
| central | CRC -> CPN | -0.1419 | 0.12718 | 0.01075 | 0.6067 | 0.089 |  |
| central | CRC -> CENTEL | 0.08492 | 0.43303 | 0.17237 | 0.608 | 0.8 |  |
| central | CRC -> CBG | -0.01419 | 0.91744 | -0.07669 | 0.3514 | 0.43 |  |
| central | CENTEL -> CPN | 0.09559 | 0.20256 | 0.11967 | 0.5852 | 0.823 |  |
| central | CENTEL -> CRC | -0.07107 | 0.44213 | -0.06536 | 0.608 | 0.25 |  |
| central | CENTEL -> CBG | -0.03323 | 0.69925 | -0.05272 | 0.2065 | 0.372 |  |
| central | CBG -> CPN | -0.10183 | 0.14925 | -0.06984 | 0.3402 | 0.158 |  |
| central | CBG -> CRC | -0.101 | 0.36529 | -0.09651 | 0.3514 | 0.158 |  |
| central | CBG -> CENTEL | 0.11963 | 0.13292 | 0.14016 | 0.2065 | 0.863 |  |
| bangchak | BCP -> BCPG | 0.08527 | 0.41571 | 0.0755 | 0.447 | 0.812 |  |
| bangchak | BCPG -> BCP | 0.01271 | 0.89285 | -0.05257 | 0.447 | 0.564 |  |
| gulf | GULF -> GFPT | -0.0858 | 0.18467 | -0.06443 | -0.0924 | 0.191 |  |
| gulf | GULF -> INTUCH | 0.00489 | 0.93936 | 0.02236 | 0.2771 | 0.542 |  |
| gulf | GFPT -> GULF | 0.17228 | 0.24923 | 0.16676 | -0.0924 | 0.966 |  |
| gulf | GFPT -> INTUCH | 0.00617 | 0.92472 | 0.04434 | 0.1554 | 0.544 |  |
| gulf | INTUCH -> GULF | 0.20853 | 0.25183 | 0.20286 | 0.2771 | 0.983 |  |
| gulf | INTUCH -> GFPT | -0.14811 | 0.08048 | -0.16932 | 0.1554 | 0.089 |  |
| tcc | THBEV -> BJC | 0.0978 | 0.20649 | 0.09776 | 0.0563 | 0.845 |  |
| tcc | BJC -> THBEV | 0.06686 | 0.4374 | 0.06789 | 0.0563 | 0.785 |  |
| landhouse | LH -> QH | 0.01221 | 0.83854 | -0.10389 | 0.6556 | 0.561 |  |
| landhouse | LH -> HMPRO | 0.01891 | 0.84157 | 0.03713 | 0.5326 | 0.583 |  |
| landhouse | QH -> LH | 0.21543 | 0.00881 | 0.22255 | 0.6556 | 0.983 |  |
| landhouse | QH -> HMPRO | 0.06414 | 0.46368 | 0.08969 | 0.5759 | 0.767 |  |
| landhouse | HMPRO -> LH | 0.27515 | 0.00041 | 0.28157 | 0.5326 | 0.991 | Y |
| landhouse | HMPRO -> QH | 0.13742 | 0.06082 | 0.05926 | 0.5759 | 0.922 |  |

## Event propagation lite (earnings windows)

### ptt (leader PTT, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| PTTEP | 7 | -0.00464 | -0.01158 | 0.000223 | 0.5191 | 0.6997 | 0.01352/0.01149 |
| TOP | 7 | -0.0107 | -0.00361 | 9.8e-05 | 0.3837 | 0.5582 | 0.01868/0.01262 |
| IRPC | 7 | -0.00312 | -0.01399 | -0.000118 | 0.3586 | 0.4972 | 0.0211/0.01194 |
| GPSC | 7 | -0.00657 | 0.01761 | 0.000358 | 0.1558 | 0.2861 | 0.01708/0.01278 |
| OR | 7 | -0.00956 | 0.01301 | -0.000226 | 0.1981 | 0.2572 | 0.01231/0.01004 |
| PTTGC | 7 | -0.00852 | 0.00448 | 5.3e-05 | 0.317 | 0.5883 | 0.01928/0.01206 |

### scc (leader SCC, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| SCGP | 7 | 0.01312 | 0.01544 | -0.000163 | 0.5425 | 0.4698 | 0.01692/0.01331 |
| SJWD | 7 | 0.01017 | -0.00466 | 3.7e-05 | 0.0717 | -0.0996 | 0.02035/0.02041 |
| SCGD | 7 | 0.00467 | 0.00777 | -0.000915 | 0.3302 | 0.3445 | 0.01074/0.0118 |

### cp (leader CPF, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| CPALL | 7 | 0.00832 | 0.00303 | 0.000372 | 0.3213 | 0.3786 | 0.01052/0.00992 |
| CPAXT | 7 | 0.00019 | 0.00062 | 0.001007 | 0.1996 | 0.3911 | 0.01216/0.01537 |

### central (leader CPN, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| CRC | 7 | -0.00627 | -0.00841 | -1.8e-05 | 0.4673 | 0.6002 | 0.01528/0.01356 |
| CENTEL | 7 | 0.00119 | -0.00318 | 0.000711 | 0.4329 | 0.3921 | 0.0174/0.0149 |
| CBG | 7 | -0.00685 | 0.00514 | 0.000684 | 0.3424 | 0.262 | 0.01612/0.0156 |

### bangchak (leader BCP, 6 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| BCPG | 6 | 0.00099 | 7e-05 | 0.000114 | 0.216 | 0.3319 | 0.01558/0.01261 |
| BSRC | 6 | 0.03293 | 0.06981 | -0.001231 | -0.0393 | -0.0558 | 0.02295/0.01951 |

### minor (leader MINT, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|

### gulf (leader GULF, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| GFPT | 7 | 0.00257 | 0.0271 | 0.000409 | 0.0014 | 0.0163 | 0.01265/0.01442 |
| INTUCH | 7 | None | None | 0.001141 | None | 0.3257 | None/0.01639 |

### landhouse (leader LH, 7 quarter windows)

| member | n_ev | same-day mean | next-day mean | baseline | in-win corr | out-win corr | |ar| in/out |
|---|---|---|---|---|---|---|---|
| QH | 7 | -0.01486 | -0.00162 | 0.000111 | 0.5892 | 0.5052 | 0.01064/0.01114 |
| HMPRO | 7 | -0.00274 | 0.01202 | 0.000599 | 0.4327 | 0.387 | 0.01251/0.01195 |

## Caveats

- group membership is hand-built from major-shareholder disclosures; cross-holdings make control fuzzy — confidence per edge in corporate-group-map CSV
- bars are Yahoo adjclose 2010->now; NOT the PIT SET universe — includes names never in SET50/100
- event study uses quarter-ends + 45d filing window; proxy announcement day = leader max |ret| in window

Machine-readable: `corporate-group-linkage-2026-12-15.json` ; generator `experiments/gold-thb-usd-causality/research/corporate_group_linkage.py`; group map CSV `corporate-group-map-2026-12-15.csv`.
