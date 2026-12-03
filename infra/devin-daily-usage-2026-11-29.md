# Devin daily usage — 2026-11-29

Generated 2026-11-29T13:10:42.419410+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 2
- Prompt tokens: 8,377,181
- Cached tokens: 6,485,760
- Output tokens: 64,416
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261128-215959-recurring-lesson-polish-pass-q | SWE-2 Flash High | 4,531,760 | 3,184,128 | 67 |
| 20261129-154842-disk-pressure-on-idc02-disk-au | SWE-2 Flash High | 3,845,421 | 3,301,632 | 73 |

## Interactive local CLI sessions

- Sessions created: 2
- Sum of per-message num_tokens: 257,621 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Review MDDB Fleet Growth, Retention, and Replica | swe-2-flash-high | 176,903 |
| Recurring Lesson-Polish Pass: Refresh Flags and  | swe-2-flash-high | 80,718 |

## Local model audit

Free-model window ends 2026-12-04 18:00 UTC; after that these models bill at documented rates.

| Host | agent.model | Verdict |
|---|---|---|
| idc02 | swe-2-flash-high | free-now |
| tony-omen | swe-2-flash-high | free-now |
| tony-dell | swe-2-flash-high | free-now |
| tony-macbook | none | unverified — no pinned model |
| con01 | swe-2-flash-high | free-now |

## Cloud handoffs

| Card | Session | Status | ACU | PRs | On-demand |
|---|---|---|---:|---|---|

## Cost per useful task

No meter reading supplied; per-task quota cost cannot be derived here.

No new sessions were launched by this report.
