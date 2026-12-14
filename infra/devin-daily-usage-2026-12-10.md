# Devin daily usage — 2026-12-10

Generated 2026-12-10T13:10:25.903161+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 3
- Prompt tokens: 17,256,919
- Cached tokens: 15,171,584
- Output tokens: 105,842
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261210-100855-ansible-files-idc02-web-srv-ca | SWE-2 Flash High | 10,427,153 | 9,287,808 | 102 |
| 20261210-100943-durable-record-of-starboard-na | SWE-2 Flash High | 5,890,631 | 5,102,848 | 80 |
| 20261210-101141-found-2026-12-09-during-jobs-e | SWE-2 Flash High | 939,135 | 780,928 | 28 |

## Interactive local CLI sessions

- Sessions created: 3
- Sum of per-message num_tokens: 211,684 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Fix idc02 web Caddyfile generation claim and SSO | swe-2-flash-high | 124,680 |
| Document Starboard/Natural Corp Money Flows and  | swe-2-flash-high | 65,140 |
| Correct stale managed-coverage seed case from id | swe-2-flash-high | 21,864 |

## Local model audit

Free-model window ends 2026-12-04 18:00 UTC; after that these models bill at documented rates.

| Host | agent.model | Verdict |
|---|---|---|
| idc02 | swe-2-flash-high | free-now |
| tony-omen | none | unverified — no pinned model |
| tony-dell | swe-2-flash-high | free-now |
| tony-macbook | none | unverified — no pinned model |
| con01 | swe-2-flash-high | free-now |

## Cloud handoffs

| Card | Session | Status | ACU | PRs | On-demand |
|---|---|---|---:|---|---|

## Cost per useful task

No meter reading supplied; per-task quota cost cannot be derived here.

No new sessions were launched by this report.
