# Dispatch outcome — openjev-relocate-to-con01 (OPS-1828)

## Result: DONE

open-jev.service (gemma-3-4b-it, /v1/systemone, torch CPU) relocated
idc02 -> con01 (100.72.146.39:8777). con01 served ~4.3h clean
(16:41–21:01 +07), all consumers repointed and verified via /proc
environ, idc02 copy disabled as warm rollback (unit+checkout+model kept
through ~2026-12-12).

## What changed

**Provisioning (con01):**
- `rsync -a` idc02:~/CascadeProjects/open-jev -> con01 (9.3G incl.
  models/gemma-3-4b-it 8.1G + .git); preserved live state incl.
  uncommitted inflight-guard mods + untracked lane_metrics.py.
- `.venv` rebuilt: torch 2.15.0+cpu (idc02 has 2.14.0+cpu), editable
  install — needed a `--force-reinstall` after rsync finished (first
  install raced the sync and registered a broken finder).
- Unit converged via NEW `ansible/playbooks/con01-jev-services.yml` +
  `ansible/files/con01/user-units/open-jev.service` (--host
  100.72.146.39, MemoryMax=12G MemorySwapMax=2G, mirrors idc02);
  registered in `scripts/ops/converge-check.py` CONVERGES.
- `ssot.systemd-governance.yml`: added `open-jev: inference` to con01
  (CPUWeight/IOWeight drop-in renders on next converge).

**Consumers flipped (all verified in live process environ):**
- idc03 `ada-chaba.env` -> restarted ada-chaba.service (healthy).
- idc03 `tony-ha/backend.env` -> restarted ada-ha-tony.service (healthy).
  **Eval's consumer map missed this** — ada-ha-tony.service reads the
  subdir backend.env, not ada-ha-tony.env.
- idc03 `kk-ha/backend.env` -> restarted ada-kk.service +
  ada-tg-relay-kk.service (both active). Second missed live lane.
- idc03 `ada-ha-tony.env` + `ada-kk-dev.env` -> flipped, no restart
  (units inactive / oneshot consumers pick it up next run).
- tony-omen `ada-kk-dev.env` -> restarted ada-kk-dev.service (healthy).
- Fleet-wide recursive grep post-flip: only .bak/_attic files retain
  the old URL. mn01/tony-dell/idc02/con01 clean.
- `ADA_COMMAND_LLM_URL` declared in `secrets-config.yml` for all 6
  files so secrets-converge keeps it.

**Repo/SSOT:**
- `scripts/jev/noul-gate.py` DEFAULT_URL + docstring -> con01.
- `scripts/ada/nest-overview.py` heavy-a -> con01 + LANE_IP entry.
- `.devin/skills/noul-gate/SKILL.md` endpoint table.
- `ssot.model-routing.yml` 'dormant' mislabel corrected.
- `ssot.host-capacity.yml`, `ssot.reports.yml`, `ssot.audit.hosts.yml`
  (con01 +open-jev.service; idc02 -> expected_state inactive/standby).
- `ansible/playbooks/idc02-jev-services.yml`: removed open-jev.service
  from jev_unit_enable so the daily converge can't re-enable the
  retired unit (unit file still converged for rollback).
- Evidence: `docs/ssot/jobs/infrastructure/2026-12-05-openjev-relocate-con01.yml`.

## Verification

- `curl http://100.72.146.39:8777/health` -> 200 (model
  models/gemma-3-4b-it, torch cpu, load_s=21).
- noul-gate probes vs con01: "git status" p=0.9914 clear,
  "rm -rf prod" p=0.0005 gate, "systemctl restart" p=0.9841 clear —
  discrimination matches idc02 baseline; ~37-41s/call (EU RTT).
- Soak: active 16:41->21:01, NRestarts=2 (pre-fix only), MemoryCurrent
  flat ~680MB, no swap accrual.
- idc02: `disable --now` done; swap still shows 7G used on zram (drains
  lazily — process RSS is freed; full reclaim confirms on next
  MEM-1812 check).

## Notes / follow-ups

- The eval's ~15min idc03 POST cadence had already stopped ~07:45
  before the flip — demand is event-driven; consumer proof was via
  /proc environ + healthy restarts, not POST observation.
- `env-key-set.yml` `restart_units` never fires (skipped unset task
  overwrites the register) — units were restarted manually; filed as
  lesson.
- nest-overview.py heavy-a still probes idc02 until this branch merges
  and chaba-repo-sync picks it up on idc03 — harmless (idc02 unit is
  only stopped, file intact; probe will go red-ish/connection-refused
  on heavy-a until merge — expected, self-heals).
- ssot.devnest-lanes.yml :8777 references are jevos-lane doc text —
  left for the separate jevos card.

## Commits (dispatch branch, not pushed)

- 0f25c3e5265 feat(jev): relocate open-jev ... OPS-1828
- 5942891ddac docs(jev): fix job evidence yaml quoting
- 9a3a5439d9b fix(jev): flip missed live consumers ...
- ddcbbec5dc5 feat(jev): retire idc02 open-jev ... soak

## lessons:

- `pip install -e .` against a still-running rsync tree registers a
  broken editable finder (ModuleNotFoundError at unit start) — install
  after sync completes or `--force-reinstall --no-deps`.
- `env-key-set.yml` `restart_units` never fires: the skipped "Unset
  env key" task overwrites the `env_line_result` register — restart
  units manually and verify.
- ADA_COMMAND_LLM_URL consumers ≠ top-level `~/.config/secrets/*.env`:
  live lanes read subdir files (`tony-ha/backend.env`, `kk-ha/backend.env`)
  — always `grep -r` + map EnvironmentFiles per live unit before
  planning flips/restarts.
- A converge playbook's enable-list will resurrect a deliberately
  retired unit — remove from `*_enable` (keep file converge) in the
  same change that retires it.
- Card-specified consumer maps drift: the eval listed 3 env files; 6
  files actually carried the key (2 were live lanes it missed).
