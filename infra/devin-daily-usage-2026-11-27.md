# Devin daily usage — 2026-11-27

Generated 2026-11-27T13:10:57.926395+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 38
- Prompt tokens: 189,881,582
- Cached tokens: 142,223,232
- Output tokens: 1,229,105
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261126-210219-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 5,489,726 | 4,709,504 | 59 |
| 20261126-210303-implement-a-report-verb-tool-i | SWE-2 Flash High | 7,253,982 | 5,994,112 | 78 |
| 20261126-210344-hygiene-follow-up-to-the-2026- | SWE-2 Flash High | 7,556,662 | 6,353,920 | 105 |
| 20261126-213829-context-three-con01-jobs-sat-d | SWE-2 Flash High | 8,614,431 | 5,679,872 | 98 |
| 20261126-213920-decision-2026-11-26-tony-adopt | SWE-2 Flash High | 9,346,788 | 7,091,840 | 109 |
| 20261126-224727-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 6,127,955 | 4,401,920 | 68 |
| 20261126-234536-parent-ops-1025-perform-one-bo | SWE-2 Flash High | 5,487,144 | 4,429,056 | 88 |
| 20261126-234627-follow-up-to-support-german-la | SWE-2 Flash High | 1,120,262 | 790,784 | 19 |
| 20261126-234836-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 2,774,743 | 2,311,808 | 46 |
| 20261127-000355-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 1,709,606 | 1,245,952 | 34 |
| 20261127-001752-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 1,911,336 | 1,475,200 | 36 |
| 20261127-002820-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 1,528,014 | 920,064 | 34 |
| 20261127-003933-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 3,982,194 | 3,183,232 | 59 |
| 20261127-005450-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 3,427,115 | 2,922,624 | 55 |
| 20261127-011421-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 3,299,448 | 2,930,048 | 49 |
| 20261127-011727-found-during-gemini-proxy-quad | SWE-2 Flash High | 6,406,349 | 4,835,328 | 85 |
| 20261127-012931-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 4,193,695 | 3,452,032 | 55 |
| 20261127-014448-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 3,057,755 | 2,250,368 | 44 |
| 20261127-015902-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 2,615,846 | 1,776,000 | 43 |
| 20261127-021133-decision-2026-11-26-tony-run-s | SWE-2 Flash High | 7,588,208 | 6,877,824 | 77 |
| 20261127-080529-parent-ops-1025-perform-one-bo | SWE-2 Flash High | 4,671,951 | 3,579,904 | 73 |
| 20261127-083400-investigate-the-failure-of-ada | SWE-2 Flash High | 1,855,720 | 1,043,840 | 39 |
| 20261127-083443-vcast-gesture-control-with-yol | SWE-2 Flash High | 2,062,822 | 992,384 | 50 |
| 20261127-084755-parent-ops-1025-perform-one-bo | SWE-2 Flash High | 4,877,731 | 3,367,040 | 62 |
| 20261127-093742-journal-on-idc03-for-chaba-sta | SWE-2 Flash High | 7,377,909 | 5,369,984 | 87 |

## Interactive local CLI sessions

- Sessions created: 38
- Sum of per-message num_tokens: 2,960,605 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Stage free_lane envelopes at queue time and test | swe-2-flash-high | 263,348 |
| Add Per-Host Systemd Job Health Sweep and Failur | swe-2-flash-high | 215,160 |
| Audit and Reconcile Stale Ansible Quadlet Invent | swe-2-flash-high | 198,877 |
| Fix MDDB ReadTimeouts in Ada Memory Sync Service | swe-2-flash-high | 130,317 |
| Implement Ada Voice Fleet Jobs Report Verb Tool | swe-2-flash-high | 126,603 |
| Fix overnight focus workflow Promise exit-code e | swe-2-flash-high | 120,373 |
| Accept Arbitrary Language Tags in Ada Voice CMS  | swe-2-flash-high | 117,529 |
| Board Diagram Lanes View Prototype Integration | swe-2-flash-high | 116,962 |
| Run P3 Variant B Shadow Rollout and Evaluate Pro | swe-2-flash-high | 115,475 |
| Fix runner-agent convergence permission failures | swe-2-flash-high | 104,785 |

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
| ADA-0012 | 0a07fcc6f4 | suspended/inactivity | 0.0 | https://github.com/tonezzz/chaba/pull/253 | None |
| HOM-1383 | 05965b347a | suspended/inactivity | 0.0 | https://github.com/tonezzz/chaba/pull/254 | None |

## Cost per useful task

No meter reading supplied; per-task quota cost cannot be derived here.

No new sessions were launched by this report.
