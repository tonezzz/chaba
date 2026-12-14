# Devin daily usage — 2026-12-12

Generated 2026-12-12T13:10:22.800426+00:00. Source: local task transcripts + Devin v3 session API + operator meter reading.

## Quota

- Daily remaining: not supplied (read app.devin.ai/settings/usage)
- Daily used at start: not supplied
- Allowance remaining is **not machine-readable on Pro** — consumption API is Enterprise-only, `devin` has no usage subcommand. The percentage above is the one manual input.

## Local dispatch burn

- Sessions: 5
- Prompt tokens: 18,249,964
- Cached tokens: 15,339,904
- Output tokens: 126,234
- Models: SWE-2 Flash High, SWE-2 Flash Medium

| Task | Model | Prompt | Cached | Steps |
|---|---|---:|---:|---:|
| 20261212-171445-gap-found-2026-12-02-during-ge | SWE-2 Flash High | 1,125,782 | 960,768 | 33 |
| 20261212-172915-2026-12-12-sweep-findings-on-i | SWE-2 Flash High | 3,367,699 | 2,858,112 | 52 |
| 20261212-195720-job-run-regression-ada-tg-webh | SWE-2 Flash Medium | 3,227,451 | 2,512,640 | 64 |
| 20261212-195820-job-run-regression-ansible-aud | SWE-2 Flash Medium | 5,790,639 | 4,897,664 | 81 |
| 20261212-195915-job-run-regression-ansible-con | SWE-2 Flash Medium | 4,738,393 | 4,110,720 | 51 |

## Interactive local CLI sessions

- Sessions created: 5
- Sum of per-message num_tokens: 252,468 (approximate — no prompt/cache/output split in sessions.db)
- SWE-2 Flash is free in CLI/Desktop until 2026-12-04 18:00 UTC; after that these tokens bill at documented rates.

| Session | Model | num_tokens |
|---|---|---:|
| Investigate and fix ansible-converge-check timeo | swe-2-flash-medium | 74,172 |
| Investigate and Fix ansible-audit-board Regressi | swe-2-flash-medium | 65,820 |
| Investigate idc03 Resource Pressure and Deliver  | swe-2-flash-high | 52,110 |
| Investigate and fix ada-tg-webhook-watch failure | swe-2-flash-medium | 38,814 |
| Add vault-backed support for secrets stored in s | swe-2-flash-high | 21,552 |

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
