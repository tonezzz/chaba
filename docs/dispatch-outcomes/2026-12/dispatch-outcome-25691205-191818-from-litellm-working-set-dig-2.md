# Dispatch outcome — litellm-weekly-restart-cadence-to-reset-97c28b

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml`: new job `litellm-restart` (host idc03,
  dispatch systemd, `OnCalendar=Sun *-*-* 06:30:00 Asia/Bangkok`, Persistent,
  timeout 10m, condition_path on the script). Schedule rationale: after the Sun
  05:00 mddb-restart window, Sunday has no 05:55 scenario bench (casting=Sat,
  cms=Tue, memory=Wed, reports=Thu, research=Mon, tools=Fri), ~40min before
  litellm-ledger (which reads litellm-db directly, unaffected). No Ada/voice
  impact expected — 06:30 Sunday is the lowest-traffic slot on the host and
  the litellm proxy restart is a ~30-60s blip with client retries.
- `scripts/litellm/restart-with-health.sh` (new, +x): `systemctl --user restart
  litellm.service` then polls `http://100.102.134.91:4000/health/liveliness`
  up to ~2min, exits nonzero on failure — same shape as
  `scripts/mddb/restart-with-health.sh`.
- `systemd/generated/idc03/litellm-restart.{service,timer}` + catalog
  `docs/ssot/generated/jobs.idc03.yml`: rendered via `render-jobs.py` /
  `render-jobs-catalog.py`; full-fleet render shows zero drift in other units.
- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-05-litellm-weekly-restart.yml`.
- Commit `11a8099e2cf` on `dispatch/25691205-191818-from-litellm-working-set-dig-2`
  (not pushed — merge contract for merge-sweep).

## Deployed + verified live on idc03

- Units installed via the established payload path
  (`render-jobs.py --host idc03 --ids litellm-restart --install` over ssh);
  timer enabled, next elapse **Sun 2026-12-06 06:30 +07**.
- First run driven through gated ansible `unit-lifecycle.yml`
  (`--limit idc03 -e unit_state=restarted -e unit_lifecycle_apply=true
  -e card_id=litellm-weekly-restart-cadence-to-reset-97c28b`):
  `litellm-restart.service` ran 19:25:19→19:26:15 +07,
  **Result=success, ExecMainStatus=0**, journal shows `litellm-restart-ok`.
- litellm.service restarted 19:25:32 +07, `/health/liveliness` = 200.
- Swap reset verified: cgroup `memory.swap.current` ~2.3G dormant pre-restart
  → ~0.17G at +1min → ~0.41G at +3min (regrowth is the expected heap ratchet;
  the weekly cadence keeps it bounded under SwapMax=3072M).
- Exec checkout note: the script was copied into idc03's `~/CascadeProjects/chaba`
  ahead of branch merge (untracked until merge lands; git-safe-pull's
  untracked-collision resolution covers it — content identical).

## Caveats

- `unit-lifecycle.yml`'s post-apply verify expects `ActiveState=active` for
  `unit_state=restarted`, which is wrong for Type=oneshot units (they end
  inactive/dead on success) — the play reported failed on verify while the
  restart itself succeeded. Verified directly via `systemctl --user show`.
- litellm RSS returns to the ~1.2G memory.high boundary within ~1min of restart
  — that is the real working set, not a problem; only the dormant swap tail
  needed resetting.

## Verify

- `systemctl --user list-timers litellm-restart.timer` on idc03 → next Sun 06:30 +07
- `systemctl --user show litellm-restart.service -p ExecMainStatus -p Result` → 0 / success
- `journalctl --user -u litellm-restart.service` → `litellm-restart-ok`
- `cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/litellm.service/memory.swap.current`
- `python3 scripts/render-jobs.py --check`

lessons:
- unit-lifecycle.yml verify step expects ActiveState=active for unit_state=restarted — oneshot jobs go inactive/dead on success, so gated applies of *.service oneshots always 'fail' verify; check ExecMainStatus/Result directly instead
- litellm.service restart clears dormant swap instantly (memory.swap.current 2.3G -> <0.2G) but RSS/swap regrow within minutes — the ratchet is fast early, slow later; weekly cadence is the right order
- render-jobs --install only writes locally — remote install = ship scripts/render-jobs.py + ssot.jobs.yml to /tmp preserving repo layout, then --host <key> --ids <csv> --install over ssh (re-confirmed)
