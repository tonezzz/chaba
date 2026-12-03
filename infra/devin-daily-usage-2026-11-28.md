# Devin daily usage — 2026-11-28

Generated 2026-11-28T13:10:25.133605+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 3
- Prompt tokens: 17,046,250
- Cached tokens: 12,888,192
- Output tokens: 146,149
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261127-211808-choose-one-a-add-avoid-jev-to- | SWE-2 Flash High | 2,823,713 | 2,127,104 | 49 |
| 20261127-214836-implement-the-phase-1-fix-from | SWE-2 Flash High | 4,957,488 | 2,926,592 | 72 |
| 20261128-074220-recurring-lesson-polish-pass-q | SWE-2 Flash High | 9,265,049 | 7,834,496 | 99 |

## Interactive local CLI sessions

- Sessions created: 3
- Sum of per-message num_tokens: 292,301 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Recurring Lesson-Polish Pass and Audit Verificat | swe-2-flash-high | 123,558 |
| Implement bounded asynchronous vector reindex jo | swe-2-flash-high | 97,095 |
| Choose mitigation for jevos being killed by earl | swe-2-flash-high | 71,648 |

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
