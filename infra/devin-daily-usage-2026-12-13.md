# Devin daily usage — 2026-12-13

Generated 2026-12-13T13:10:15.764465+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 36
- Prompt tokens: 128,967,974
- Cached tokens: 114,432,000
- Output tokens: 792,018
- Models: SWE-2 Flash High, SWE-2 Flash Medium

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261212-203157-goal-ensure-the-live-probe-fai | SWE-2 Flash Medium | 1,400,918 | 1,287,040 | 40 |
| 20261212-203302-job-run-regression-audit-edge- | SWE-2 Flash Medium | 13,731,079 | 12,525,568 | 143 |
| 20261212-210719-finding-from-docs-reports-nest | SWE-2 Flash Medium | 8,239,225 | 7,624,704 | 86 |
| 20261212-210803-goal-ensure-the-live-probe-fai | SWE-2 Flash Medium | 181,154 | 119,296 | 15 |
| 20261212-210850-goal-maintain-the-ssot-vs-code | SWE-2 Flash Medium | 2,272,949 | 2,090,112 | 44 |
| 20261212-213317-strategy-v1-draft-tony-can-vet | SWE-2 Flash Medium | 1,295,732 | 1,120,000 | 37 |
| 20261212-213421-done-when-1-the-three-ha-mcp-t | SWE-2 Flash Medium | 16,366,358 | 14,413,568 | 168 |
| 20261212-213513-evaluate-open-video-generation | SWE-2 Flash Medium | 7,822,491 | 6,764,416 | 91 |
| 20261213-090817-two-fixes-one-card-fix-1-dead- | SWE-2 Flash High | 5,636,456 | 5,418,240 | 74 |
| 20261213-103854-verify-first-read-only-then-fi | SWE-2 Flash High | 3,747,636 | 3,529,472 | 58 |
| 20261213-130344-evidence-ssh-tony-omen-lsof-l1 | SWE-2 Flash High | 1,832,251 | 1,598,848 | 38 |
| 20261213-131347-verify-journalctl-user-u-ada-a | SWE-2 Flash Medium | 4,623,447 | 4,363,520 | 78 |
| 20261213-133042-evidence-2026-12-13-11023-ada- | SWE-2 Flash Medium | 216,362 | 178,176 | 16 |
| 20261213-133124-goal-verify-the-dev-kanban-rep | SWE-2 Flash Medium | 956,457 | 856,704 | 34 |
| 20261213-133208-goal-rebuild-v-cast-hand-gestu | SWE-2 Flash Medium | 588,410 | 530,688 | 22 |
| 20261213-141022-research-card-no-build-yet-sco | SWE-2 Flash High | 4,123,477 | 3,441,536 | 67 |
| 20261213-141105-phase-0-this-card-s-children-a | SWE-2 Flash High | 5,553,830 | 5,227,136 | 65 |
| 20261213-141202-deferred-improvement-do-not-di | SWE-2 Flash Medium | 3,658,009 | 3,012,352 | 50 |
| 20261213-150329-close-the-quarterly-cadence-is | SWE-2 Flash High | 4,597,873 | 4,000,384 | 65 |
| 20261213-160921-in-experiments-gold-thb-usd-ca | SWE-2 Flash High | 7,559,895 | 6,226,688 | 78 |
| 20261213-164052-gap-observed-2026-12-13-market | SWE-2 Flash Medium | 5,487,565 | 4,589,440 | 75 |
| 20261213-164132-follow-up-to-ops-2291-news-sen | SWE-2 Flash High | 5,049,873 | 4,337,792 | 61 |
| 20261213-164224-today-verified-2026-12-13-scri | SWE-2 Flash High | 3,866,586 | 3,445,120 | 56 |
| 20261213-171217-goal-finance-news-gets-a-durab | SWE-2 Flash Medium | 10,425,465 | 9,638,528 | 103 |
| 20261213-171546-investigate-the-failure-of-the | SWE-2 Flash Medium | 1,236,913 | 889,088 | 35 |

## Interactive local CLI sessions

- Sessions created: 56
- Sum of per-message num_tokens: 2,194,622 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Assemble SET50 Fundamentals and Valuation Panel  | swe-2-flash-high | 302,890 |
| Verify and Clean Up Duplicate News Timers and Re | swe-2-flash-high | 192,384 |
| Add Thai Google News coverage and directional le | swe-2-flash-high | 129,176 |
| Generate Daily Gold Jump Hazard CSVs and Update  | swe-2-flash-high | 119,820 |
| Rotate and Scrub Home Assistant MCP Secrets Acro | swe-2-flash-medium | 115,816 |
| Audit and fix audit-edge-upstreams job regressio | swe-2-flash-medium | 106,970 |
| Honor expected_alert_exit in timer-sentinel to p | swe-2-flash-high | 95,630 |
| Define server-side write-door policy for MDDB-mu | swe-2-flash-medium | 90,600 |
| Add a Curated Finance News Digest and Public Wik | swe-2-flash-medium | 87,426 |
| Evaluate Tela MiniMax-H3 Video Generation on Col | swe-2-flash-medium | 78,366 |

## Local model audit

Free-model window ends 2026-12-04 18:00 UTC; after that these models bill at documented rates.

| Host | agent.model | Verdict |
|---|---|---|
| idc02 | swe-2-flash-high | free-now |
| tony-omen | swe-2-flash-high | free-now |
| tony-dell | swe-2-flash-high | free-now |
| tony-macbook | swe-2-flash-high | free-now |
| con01 | swe-2-flash-high | free-now |

## Cloud handoffs

| Card | Session | Status | ACU | PRs | On-demand |
|---|---|---|---:|---|---|

## Cost per useful task

No meter reading supplied; per-task quota cost cannot be derived here.

No new sessions were launched by this report.
