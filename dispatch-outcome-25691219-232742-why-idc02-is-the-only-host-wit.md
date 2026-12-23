# dispatch outcome — opencode-lane-enable-opencode-lanes-1-on-16be2f (KNB-2727)

## What changed

**Deployed (live on con01, verified):**
- `ansible/playbooks/runner-lane.yml` — NEW generic runner lane drop-in
  manager modeled on `runner-cap.yml`. Per-host
  `runner_lane_dropins: {file.conf: [ENV=val,...]}` in host_vars renders
  `~/.config/systemd/user/runner-agent.service.d/<file>.conf`; an
  OPENCODE_LANES=1 preflight asserts an opencode binary resolves;
  handler daemon-reloads AND restarts (Environment= needs restart).
- `ansible/inventory/host_vars/con01/vars.yml` — declares
  `opencode-lane.conf` = `OPENCODE_LANES=1` +
  `OPENCODE_BIN=%h/.opencode/bin/opencode`.
- con01 verified live: unit Environment carries both vars, last run
  `Result=success`, `runner-agent.timer` ~60s cadence, `--check` re-run
  idempotent (changed=0).

**Repo trail:**
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — con01
  runner-agent.service note records OPENCODE_LANES=1 + the INERT caveat.
- `ansible/playbooks/vars/nesttools-surfaces.yml` — comment records why
  con01 stays out of the opencode-mcp hosts list.
- `docs/ssot/jobs/ops/2026-12-19-opencode-lane-con01-enable.yml` — full
  finding/change/verification/rollback record.

**Follow-up cards filed:**
- KNB-2779 `opencode-lane-generalize-staged-dispatch-91f093` (queued for
  dispatch) — the staged-window host-pool change + latent no-burn fix.
- KNB-2780 `opencode-lane-promote-con01-lane-stage-s-f4f0d3` — con01
  lane promotion S0->S3 program (operator-gated, multi-stage).

## What was found (the card's premise was incomplete)

OPENCODE_LANES=1 is necessary but NOT sufficient for con01 to serve
executor=opencode. The staged-dispatch window is pinned to idc02 at
four independent layers, and con01's lane stage is S0:

1. `dispatch_repos.STAGED_LANE_HOST="idc02"` — queue staging writes
   `action.target_host=idc02` + `lane_envelope.target_host=idc02`;
   `_claimable` declines foreign target_host pins.
2. `runner-agent.prepare_profile_dispatch` — hard `HOST != "idc02"`
   ValueError; `expected.target_host` must equal HOST.
3. `lane_gate` stage.json is per-host — con01 defaults S0
   (shadow_replay only); staged envelopes effectively need S3.
4. `paid-frontier-report` profile has `target_host.allowed: [idc02]`.

**Latent bug found:** `_staged_lane_defer` (the OPS-1925 "no attempt
burned" probe) only runs inside `executor_defer_reason` — the note path
that executes only when `claimable()` already returned `""`. `claimable()`
never probes lane admission, so an unadmittable staged envelope IS
claimed and burns an attempt. Still reachable on idc02 today; fix is
scoped into KNB-2779.

Also verified: kanban-dispatch.service needs NO mirrored env — it
explicitly skips staged lane_envelopes as opencode-bound
(kanban-dispatch.py:1930-1935). con01's opencode.json `mcp:[]` stays
undeclared in nesttools-surfaces (lane renders worktree-local configs).

## Result

- con01 is now an OPENCODE_LANES=1-capable runner — required groundwork
  for its lane promotion (S1+ admits need the flag).
- The done-condition (queued free_lane card claims on con01) is NOT met
  — blocked by KNB-2779 (pool change) + KNB-2780 (S0->S3 promotion).
  Both are carded with full context.

## How to verify

- `ssh con01 'systemctl --user show runner-agent.service -p Environment'`
  → `OPENCODE_LANES=1`, `OPENCODE_BIN=/home/tony/.opencode/bin/opencode`
- `cat ~/.config/systemd/user/runner-agent.service.d/opencode-lane.conf` on con01
- `cd ansible && ansible-playbook playbooks/runner-lane.yml --check --diff --limit con01` → changed=0
- Fleet claim behavior unchanged: staged cards still pin idc02; con01
  claims nothing opencode until KNB-2779+KNB-2780 land.

spec_coverage:
  - item: "verify opencode binary works (opencode --version, models-sync status) on candidate host"
    status: done
    note: "con01: opencode v2.4.5 at ~/.opencode/bin, models-sync.timer active+enabled last Result=success (verified live)"
  - item: "--check --diff preflight before deploy"
    status: done
    note: "ansible-playbook playbooks/runner-lane.yml --check --diff --limit con01 — clean single-file diff"
  - item: "deploy opencode-lane.conf drop-in + daemon-reload on con01"
    status: done
    note: "applied via new runner-lane.yml; Environment live-verified; handler restarted unit; idempotent re-check"
  - item: "kanban-dispatch.service mirrored env where it claims (vps-lane.conf precedent)"
    status: done
    note: "verified NOT needed — kanban-dispatch.py:1930-1935 skips staged lane_envelopes as opencode-bound"
  - item: "opencode.json mcp section / nesttools-surfaces host list if a config is wanted"
    status: done
    note: "evaluated — con01 mcp:[] stays undeclared; lane renders worktree-local configs, global section only serves opencode-serve; documented in nesttools-surfaces.yml comment"
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: not-done
    note: "impossible until KNB-2779 (staged-window pool) merges AND KNB-2780 promotes con01 lane S0->S3; carded with full pin-map"
  - item: "declare-verify symmetry: ssot.audit.hosts.yml note + nesttools-surfaces.yml host list"
    status: done
    note: "con01 runner-agent.service note updated with INERT caveat; nesttools comment updated, hosts list intentionally unchanged"
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: not-done
    note: "flag deployed but claims gated by idc02-pinned staged window + con01 lane stage S0 — remainder carded as KNB-2779 + KNB-2780"

lessons:
  - "Play `vars:` in an ansible play overrides host_vars — a play-level `runner_lane_dropins: {}` default silently clobbered the con01 declaration (all tasks skipped); use `| default({})` at consumers instead."
  - "ansible.builtin.shell/command skip under --check unless `check_mode: false` — a 'preflight probe' that only checks file existence still needs the flag to actually run in --check --diff."
  - "Jinja `{%-` strips ALL preceding whitespace incl. newlines — inside a systemd drop-in template it collapsed every Environment= onto one line; put the for-tag inline (`{% for %}Environment=...`) instead."
  - "The opencode staged-dispatch window is idc02-pinned at FOUR layers (queue staging target_host, claim host-pin, prepare_profile_dispatch HOST gate, per-host lane stage.json) — OPENCODE_LANES=1 alone never creates claim capacity; check all four before promising a second runner."
  - "_staged_lane_defer's 'no attempt burned' probe is advisory-only: it lives in executor_defer_reason which runs only when claimable() already declined — claimable() itself never probes lane admission, so unadmittable staged envelopes still burn attempts (latent OPS-1925 gap, fixed in KNB-2779 scope)."
