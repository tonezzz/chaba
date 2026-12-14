# Devin daily usage — 2026-12-05

Generated 2026-12-05T13:13:06.157134+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 6
- Prompt tokens: 34,051,088
- Cached tokens: 31,031,936
- Output tokens: 177,652
- Models: SWE-2 Flash High

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261204-202724-kanban-selftest-created-via-us | SWE-2 Flash High | 8,986,643 | 7,664,256 | 99 |
| 20261205-070657-bug-scripts-board-publication- | SWE-2 Flash High | 12,459,781 | 11,917,312 | 130 |
| 20261205-070748-tony-decision-2026-12-02-back- | SWE-2 Flash High | 1,663,610 | 1,529,472 | 45 |
| 20261205-070915-gap-found-2026-12-02-during-ge | SWE-2 Flash High | 2,072,693 | 1,927,168 | 38 |
| 20261205-081920-bug-scripts-board-publication- | SWE-2 Flash High | 4,655,953 | 4,160,640 | 76 |
| 20261205-082122-gap-found-2026-12-02-during-ge | SWE-2 Flash High | 4,212,408 | 3,833,088 | 70 |

## Interactive local CLI sessions

- Sessions created: 6
- Sum of per-message num_tokens: 598,413 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Fix silent lesson truncation from the publicatio | swe-2-flash-high | 214,404 |
| Vault secrets-slot support for subdirectory env  | swe-2-flash-high | 156,679 |
| Verify kanban self-test dispatch, heartbeat, and | swe-2-flash-high | 80,534 |
| Fix silent truncation of long lesson bodies and  | swe-2-flash-high | 58,944 |
| Vault-backed support for secrets in subdirectori | swe-2-flash-high | 49,914 |
| Verify and document Tony MacBook full-home Resti | swe-2-flash-high | 37,938 |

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
