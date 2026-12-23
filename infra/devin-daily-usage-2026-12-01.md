# Devin daily usage — 2026-12-01

Generated 2026-12-01T14:44:05.043754+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 2
- Prompt tokens: 12,892,370
- Cached tokens: 10,281,600
- Output tokens: 73,970
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261201-182718-tony-omen-codification-follow- | SWE-2 Flash High | 12,498,815 | 10,006,144 | 123 |
| 20261201-183503-kanban-selftest-created-via-us | SWE-2 Flash High | 393,555 | 275,456 | 20 |

## Interactive local CLI sessions

- Sessions created: 2
- Sum of per-message num_tokens: 151,178 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Codify overnight assessment schedule and secure  | swe-2-flash-high | 144,614 |
| Fix and verify kanban-selftest card after prior  | swe-2-flash-high | 6,564 |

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
