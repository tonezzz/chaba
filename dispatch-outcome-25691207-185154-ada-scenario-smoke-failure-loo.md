# Dispatch outcome — ada-scenario-smoke-failure-loop-burning-fe82b2 (run 2)

## What happened

This was a **second dispatch on an already-fixed card**. The first run
(16:49–17:31) found the real root cause — ada-dev's whole LiteLLM text
chain dead (OR :free daily cap + OR paid $30/$30 hard cap + Gemini free
quota) — and committed `ac83c56` (provider-gate `--live-url` remote mode
+ REST canary → `upstream-dead` → skip-quota). Merge-sweep auto-merged
`ad2de05f` and closed the card verified at 17:35.

**But the fix was never activated.** The smoke quadlet's `ExecCondition`
reads a *staged* copy at `~/.local/share/ada-scenario-runner/
scenario-provider-gate.py`, refreshed only by a manual `install.sh` run.
The staged file was still the Nov-25 drifted copy (HTTP-reachability
probe only, no canary), so the 17:17 hourly fire ran the old gate,
opened sessions into the dead chain, and was mid-tier fail-looping
("fail (2 runs)" per scenario) when this session started at 18:51.

## What I did (live ops on idc03/omen, no repo code changes needed)

1. Verified the gap: staged gate mtime Nov 25, no `check_rest_canary`;
   `~/CascadeProjects/chaba` on idc03 already had `ac83c56`.
2. Backed up the old staged gate
   (`scenario-provider-gate.py.bak-20261207`) and installed the new
   `scenario-provider-gate.py` + `chaba_event.py` per install.sh's new
   staging steps. Full `install.sh` (image rebuild + timer re-arm) not
   needed for a script-only change.
3. Ran the new gate `--dry-run` on idc03 → `upstream-dead` (REST canary
   HTTP 429, `or-free-nemotron-nano` deployments in cooldown).
4. Stopped the doomed 17:17 `ada-scenario-smoke.service` run at 18:55
   (~1h38m of pure fails; per-scenario MDDB reports persist, suite is
   designed for SIGTERM truncation).
5. Let the timer re-fire at 18:55:29 — the **real ExecCondition** ran
   the new staged gate: `upstream-dead` → `recorded skip-quota on
   50/50 scenarios`, `Result=exec-condition`, zero sessions opened.
   Second hourly fire (19:00) is doing the same (slower — MDDB write
   timeouts while it digests the embed backlog, still exits skip).

## Verified end state

- omen ollama journal: `/api/chat` count = **0 since 18:56** (was
  ~10–19 failing req/min during the doomed run); hermes3 not loaded,
  only bge-m3 (664MB, 100% GPU) doing embed catch-up for the
  skip-quota report writes + TTL cleanup — legitimate indexing, drains
  on its own.
- idc02 `bench-edu-manage` (the runaway hermes3:8b bench the first run
  killed) has not restarted.
- idc03 `ada-scenario-smoke.timer` fires hourly; every fire now
  gate-skips while the LiteLLM chain is capped. When OR/Gemini quota
  recovers, the canary goes `ok` and the suite resumes normally.

## Commits

- `docs/ssot/jobs/ada/2026-12-07-ada-scenario-smoke-upstream-dead-canary.yml`
  — updated `deploy_note` (NOT deployed → DEPLOYED 18:53, rollback
  path), appended the staging-gap ops action, extended `verify` with the
  live ExecCondition evidence.

## Follow-up filed

- Card `ada-scenario-runner-staged-drift-auto-stage` (OPS-2067,
  backlog): auto-stage `~/.local/share/ada-scenario-runner/` files on
  repo-sync — install.sh staging is manual, which is exactly why this
  fix sat merged-but-inert for ~1.5h and why the staged copy drifted
  from master for 12 days in the first place.

## How to verify

- `ssh idc03 'journalctl --user -u ada-scenario-smoke.service --since today | grep -E "upstream-dead|skip-quota|exec-condition"'`
- `ssh tony-omen 'journalctl --user -u ollama --since "18:56" | grep -c api/chat'` → 0
- `ssh idc03 '/usr/bin/python3 ~/.local/share/ada-scenario-runner/scenario-provider-gate.py --unit ada-dev --env-file ~/.config/secrets/ada-dev.env --live-url http://100.75.102.88:8005 --dry-run'` → exit 1 while chain is capped.

lessons:
- Merging a fix ≠ deploying it: the smoke gate runs a *staged* copy in ~/.local/share — check the ExecCondition's actual file path before declaring a fix live.
- `systemctl --user stop` on a timer-triggered oneshot can be immediately re-fired by the timer; the re-fire is actually a free live verification of ExecCondition changes.
- ollama on omen logs to the *user* journal (`journalctl --user -u ollama`), not the system unit — `journalctl -u ollama` shows nothing.
- The provider gate's report writes are best-effort: under MDDB congestion they log `report write failed: timed out` per scenario but the skip verdict still stands — ExecCondition runs can take ~10min when MDDB is slow, that's normal not hung.
