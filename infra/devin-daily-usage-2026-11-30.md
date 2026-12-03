# Devin daily usage — 2026-11-30

Generated 2026-11-30T13:14:14.522084+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 4
- Prompt tokens: 25,122,658
- Cached tokens: 21,492,736
- Output tokens: 158,936
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261130-104356-recurring-lesson-polish-pass-q | SWE-2 Flash High | 5,494,864 | 4,584,448 | 74 |
| 20261130-163300-read-only-root-cause-investiga | SWE-2 Flash High | 12,972,085 | 11,198,720 | 142 |
| 20261130-173254-implement-fix-3-from-the-kk-me | SWE-2 Flash High | 2,674,542 | 2,266,240 | 43 |
| 20261130-184245-implement-fix-4-from-the-kk-me | SWE-2 Flash High | 3,981,167 | 3,443,328 | 46 |

## Interactive local CLI sessions

- Sessions created: 5
- Sum of per-message num_tokens: 598,105 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Investigate Intermittent KK Memory Retrieval Fai | swe-2-flash-high | 180,791 |
| Restore KK lane attribution for memory-retrieval | swe-2-flash-high | 161,798 |
| Implement Veo Video Extension for the Existing K | ? | 99,448 |
| Recurring Lesson-Polish Pass | swe-2-flash-high | 95,094 |
| Fix lane-retention source ID parsing and verify  | swe-2-flash-high | 60,974 |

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
