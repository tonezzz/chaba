# idc02 devin-task consumption — 2026-11-26

Source: `/home/tony/.local/share/devin-dispatch/tasks/*/transcript.json` (`agent.model_name`, `final_metrics`) + `journalctl --user -u <unit>`. Read-only audit.

## Completed Devin tasks (all exit=0, all SWE-2 Flash High)

| Task | Card | Steps | Prompt tokens | Output tokens | Cached tokens | CPU |
|---|---|---:|---:|---:|---:|---|
| 084311 macbook-15g-ram | tony-macbook-daytime-runner | 61 | 5,068,020 | 57,018 | 3,945,344 | 1m23s |
| 084458 lesson-polish-pass | lesson-polish-run | 93 | 6,479,049 | 36,424 | 5,056,000 | 33s |
| 124709 evidence-05-36 | health-monitor-config-playlived-postgres | 85 | 7,786,918 | 58,758 | 5,994,624 | 1m55s |
| 151547 video-queue | video-queue-audit-opencode-repair | 44 | 1,937,857 | 13,886 | 1,215,872 | 22s |
| 152413 read-only-video | video-queue-audit-opencode | 39 | 1,673,432 | 12,294 | 1,201,280 | 21s |
| 181728 gemini-38-bench | gemini-38-live-extended-thinking-bench | 20 | 1,966,441 | 7,155 | 1,519,744 | 2m06s |
| **Total (6)** | | **342** | **24,911,717** | **185,535** | **18,932,864** | ~6m40s |

## Non-consuming entries in the same window

- `153552 after-knb-0932…` — died on `Failed to open /run/user/1000/systemd/transient/...service`; no transcript, no tokens.
- `192633 problem-observed…` and `193158 jevnest-is-a-devnest-sub-nest…` — still running at audit time; no transcript yet.
- 4 × `ops-1025-remote-read-smoke-idc03-*` — **opencode profile runs, not Devin** (`lane-envelope.json` / `profile-result.json`, exit=2). Part of the OPS-1255 S1 canary, no Devin tokens.

## Cost interpretation

- No local cost/ACU field is populated: `sessions.metadata.total_credit_cost` and `total_acu_cost` are 0 for all 683 sessions, and `usage.json` has no token or cost data. Tokens above are the only local consumption signal; dollars must come from `app.devin.ai/settings/usage`.
- **Why the daily credit looks underused:** all six completed tasks ran on **SWE-2 Flash High**. Devin docs state SWE-2 Flash is free for self-serve Desktop/CLI until **2026-12-04 18:00 UTC**, and SWE-2 Flash is **not available in Devin cloud**. So this host load legitimately consumed no cloud quota/credit.
- After 2026-12-04 18:00 UTC the documented extra-usage rates are $0.10/1M input, $0.01/1M cache reads, $0.125/1M cache writes, $0.50/1M output. The local metrics do not split cache reads from writes, so a precise dollar figure cannot be derived here; order of magnitude is a few dollars for the same load.
- The SWE-2 self-serve promotion through 2026-11-30 explicitly **does not apply to Devin cloud sessions**, so the planned `devin_cloud` handoffs will consume quota/money even while host work stays free.
