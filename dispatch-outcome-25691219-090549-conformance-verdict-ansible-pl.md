# Dispatch outcome — conformance verdict host-login-screen.yml (SYS-2649)

Card: `host-login-screen-yml-dual-writes-screen-a4f17e`
Branch: `dispatch/25691219-090549-conformance-verdict-ansible-pl`
Commit: `8e9df06c476` — fix(ansible): single-writer screen-blank-seat units + audit/ssot drift fixes

## What changed

1. **`ansible/playbooks/host-login-screen.yml`** (play 2, tony-dell): deleted the two
   hand-rolled `copy` tasks that wrote `screen-blank-seat.service`/`.timer` to
   `~/.config/systemd/user/` (they lacked `ExecStopPost job-emit.py`,
   `TimeoutStartSec=300`, `OnBootSec=1min` vs the rendered units' `OnBootSec=2min`).
   Removed the now-unused `seat_service`/`seat_timer` vars; added a comment pinning
   unit-content ownership to `ssot.jobs.yml` → `render-jobs.py` →
   `systemd/generated/tony_dell/`. Kept the idempotent
   `systemd: name=screen-blank-seat.timer enabled/started` task (no content write)
   and the dconf idle-delay task.
2. **`docs/ssot/infrastructure/ssot.jobs.yml`**: `screen-blank-seat` `name:` and
   `note:` `:1` → `:0` (seat moved :1→:0 on 2026-11-30; env/exec were already
   correct).
3. **`systemd/generated/tony_dell/screen-blank-seat.{service,timer}`**: re-rendered
   via `scripts/render-jobs.py --host tony_dell`; only the `Description` line
   changed (`:1` → `:0`).
4. **`docs/ssot/infrastructure/ssot.audit.hosts.yml`**: added
   `screen-timeout-daemon.service` (user scope) to mn01 `expected_services` — the
   playbook's play 1 manages it there and `ssot.mysystem.home.yml` declares it;
   also fixed the same stale `:1` → `:0` in the tony-dell `screen-blank-seat.timer`
   note.
5. **Trail doc**: `docs/ssot/jobs/infrastructure/2026-12-19-host-login-screen-dual-write-fix.yml`.

## Verification

- `cd ansible && ansible-playbook -i inventory/hosts.yml playbooks/host-login-screen.yml --check --diff --limit tony-dell`
  → `ok=7 changed=1 skipped=2 failed=0`; **no unit-content task for screen-blank-seat
  remains** (only apply-gated enable/start + dconf). Play recap also confirms
  `screen-blank-seat.timer: active / enabled` live on tony-dell.
- `python3 scripts/render-jobs.py --host tony_dell --check` → `OK 532 jobs, 8 hosts`.
- `node scripts/ssot-validate-all.mjs` → 10862/10863 valid; the single error is
  **pre-existing and unrelated**: YAML syntax error in
  `docs/ssot/jobs/trading/2026-12-18-daily-trading-loop-phase2-intraday-track.yml`
  (untouched by this change).
- Pre-commit hooks passed (ansible-lint, SSOT validation, optimize gate).

No apply run was performed — live units on tony-dell are untouched; the rendered
units remain the only writer and already match the installed content (modulo the
Description string).

## Notes for reviewer

- The conformance verdict file `docs/reports/conformance/verdicts/ansible-playbooks-host-login-screen-yml.json`
  was left as the historical record of the 2026-12-16 sweep finding; this card is
  its recorded followup.
- Pre-existing drift noticed (not in scope): the play's read-only drift flag still
  reports `seat-xorg-missing` on tony-dell (`pgrep Xorg | grep :0` fails even though
  the LXQt seat is healthy) — flagged `changed=1` in the check run above.

lessons:
- Playbook-embedded unit copies and ssot.jobs.yml rendered units drift silently — whichever ran last wins; when a job is codified in ssot.jobs.yml, grep ansible/playbooks for the unit name and remove hand-rolled copy tasks.
- ssot.jobs.yml `name:` flows verbatim into the rendered unit Description — stale references there re-render into every generated unit file; fix name+note together and re-run render-jobs.py.
- ssot-validate-all.mjs takes ~80s and reports one pre-existing unrelated YAML error (jobs/trading/2026-12-18-daily-trading-loop-phase2-intraday-track.yml) — don't chase it as a regression.
