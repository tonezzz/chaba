# Devin spend control runbook — 2026-11-27

## Situation

- Console reading (2026-11-27 08:46 ICT): daily 29% used, weekly 18%, **on-demand $6.97 used / $3.55 remaining**.
- Usage-history dump: "All products, Current cycle (Nov 16 – Dec 16, 2026) — **$6.97 Desktop, Cumulative**".
- Therefore the spend came from the Desktop/CLI product, not the two cloud handoffs (their `on_demand_usage` was null).
- Local audit found paid-model sessions on tony-omen (`gpt-6-luna-medium` ×3, `adaptive` ×2) and tony-dell (`gpt-6-luna-medium` ×5, `gpt-5-6-luna-medium` ×2, `adaptive` ×1); six GPT-6 sessions fall inside the current cycle (Nov 16–19). `swe-2-*` and `swe-2-flash-*` are still on free promos and are not the cause.
- The cloud runner has an on-demand balance floor (`--min-on-demand-balance`, default $5) in `scripts/devnest/devin_cloud_runner.py` (`--live` refuses to launch below it, or without a supplied balance) — **on master now** (verified 2026-12-18 by `git grep`; commit 19c7ebcf610 is an ancestor of master).

## A. Console caps — Tony, in browser

Page: `https://app.devin.ai/org/your-organization-d57d938b/settings/usage`

1. **Message usage limit** — find "Maximum on-demand usage that Devin can use per message you send" and set a small value (suggest **$0.50**). This caps the damage of a single long agent turn.
2. **Configure auto-reload settings** — turn auto-reload **off**, or set a low threshold. Do not let the $3.55 balance silently top up while we investigate.
3. **Manage billing** — add a billing alert / spend notification on the account (or in the payment portal reached from here).
4. Optional: on the `?tab=history` view, confirm breakdown stays "Desktop" and watch the cumulative number stop rising.
5. Re-capture with the AI Hub sidepanel (Usage / Usage history buttons) and hand me the dump to verify.

## B. Desktop model policy — hosts

Free windows from the model list/pricing docs:

| Model family | Free until | Action |
|---|---|---|
| swe-2 (Medium/High/Max) | 2026-11-30 (Pacific) | allowed now, switch away Dec 1 |
| swe-2-flash (Medium/High/Max) | 2026-12-04 18:00 UTC | **preferred now** |
| swe-2.1 (all) | 2026-12-08 (Pacific) | switch to Medium on Dec 5 |
| gpt-*, adaptive, claude, *-lightning | never | **do not use in agent sessions** |

Rules:

1. Keep `~/.config/devin/config.json` → `agent.model = swe-2-flash-high` on every host (already pinned on idc02, tony-omen, tony-dell, macbook, con01).
2. Do not pass `--model gpt-* / adaptive / *-lightning` to `devin`, and do not switch a running session to those with `/model`.
3. Audit any time: `python3 /home/tony/tony-projects/infra/audit_devin_models.py`. Exit 1 means a paid model appeared in the last 30 days — inspect the named sessions before continuing.
4. On Dec 5, change the pinned model to `swe-2-1-medium` on all hosts; verify with the audit script.

## C. Cloud automation

1. Land `6f6a881b26` (on-demand balance guard) into master via PR or cherry-pick; until then the guard only exists on the feature branch.
2. Runner invocation must supply both manual readings:
   `--remaining-pct <from Console> --on-demand-balance <from Console>`
   With $3.55 left, `--live` correctly refuses to launch (verified).
3. Do not queue ADA-1458-style cloud work until the balance is healthy again and a billing alert exists.

## D. Verify / roll back

- After applying caps: re-read the Console usage page; cumulative on-demand must stop increasing.
- `chaba_usage.daily_quota` already has the 2026-11-27 row (12%→29%, weekly 18%, $6.97 / $3.55) — add follow-up rows after each new reading.
- If spend continues: set message on-demand cap to $0 if allowed, pause Desktop agents on the host showing paid models, and leave the cloud runner held.

No host, board, or cloud state was changed by writing this runbook; the audit command is read-only.
