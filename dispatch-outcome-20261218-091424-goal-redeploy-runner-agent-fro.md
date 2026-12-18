# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 3)

## What was done

- Re-ran `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent`.
  Installed md5 `58c46f53f0122f4ac966fe448c90b743` matches the worktree copy.
  (Note: repo file changed since the earlier `69d3f5ae` deploy — the installed
  copy was already current before this scp.)
- Investigated `journalctl --user -u ada-ocb-eval.service` on idc02.

## Result

- `ada-ocb-eval.service` (6-hourly, runs `ada-voice/scripts/ocb-eval.py`)
  scores 9/10 every run and exits 1 on a single persistent FAIL:
  `ssot-host-spec-tony-macbook` — the bridge answer lacks expected tokens
  `100.77.76`, `Ubuntu`, `MacBookPro13|tailnet`.
- Source SSOT data is intact (`docs/ssot/infrastructure/ssot.host-roles.yml`
  still has all tokens for tony-macbook), so the defect is in ada-voice:
  `ada_ssot_get` not returning/answering the host-roles doc correctly, or
  fixture rot in `ada-voice/tests/eval_ocb/cases.yml`. This is outside chaba
  scope — same pattern as the prior pitfall (eval fixture rot in ada-voice).
- Secondary: the run's MDDB publish fails with `Connection refused` since
  ~12-17 12:20, so benchmark docs aren't landing in
  `ada-ha-scenario-reports`.

## Deliverables

- `reports/2026-12-18-ada-ocb-eval-idc02-investigation.md` — full findings +
  suggested follow-up (replay the case in ada-voice; check idc02 MDDB endpoint).
- Card comms updated on the board.

## Verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → `58c46f53...`
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service -n 40'` → recurring
  FAIL `ssot-host-spec-tony-macbook`, score=9/10, rc=1.

lessons:
- timer-alert cards re-queue the same stale spec (runner-agent redeploy) while the real defect is eval fixture/tool rot in a DIFFERENT repo (ada-voice) — check which repo owns the failing artifact before scoping.
- ocb-eval's MDDB publish on idc02 has been failing (connection refused) since ~12-17 12:20 — benchmark docs silently stop landing; check the job's MDDB endpoint when eval reports go missing.
- `ssot-host-spec-tony-macbook` eval case fails on missing answer tokens even though docs/ssot/infrastructure/ssot.host-roles.yml is intact — verify the served mddb copy/tool path, not just repo YAML.
