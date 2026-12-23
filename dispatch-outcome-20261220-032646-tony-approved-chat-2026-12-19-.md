# Dispatch outcome — ops-opencode-lanes-mn01-omen

Card: `ops-opencode-lanes-mn01-omen` (OPS-2741 ref; free-opencode lane,
ssot.devnest-lanes.yml). Tony-approved chat 2026-12-19.

## What was done

Enabled `OPENCODE_LANES=1` on mn01 and tony-omen via the managed
ansible path (`playbooks/runner-lane.yml` semantics — no ansible
controller on mn01, so the playbook's exact drop-in output was
replicated per-host while the `runner_lane_dropins` host_vars
declarations were committed for future convergence):

- Both hosts: `~/.config/systemd/user/runner-agent.service.d/
  opencode-lane.conf` = `OPENCODE_LANES=1` +
  `OPENCODE_BIN=%h/.opencode/bin/opencode` (idc02/con01 precedent —
  `~/.opencode/bin` is not on the systemd user PATH). daemon-reload +
  runner-agent restart; `systemctl --user show` confirms both vars in
  the unit Environment on each host.
- mn01 gaps closed (had the binary but no lane plumbing):
  - `~/.config/secrets/litellm-chaba.env` provisioned host-to-host
    from tony-omen (mode 600) + `secrets_slots` entry declared in
    host_vars (vault seed still pending — file is live, slot declared
    so secrets-converge owns it once seeded).
  - `~/.config/opencode/opencode.json` created by
    `sync-opencode-models.py --write --config-seed` (56 litellm
    routes), then curated to idc02's enabled-7 set — sync never
    re-enables `{"disabled": true}` entries so curation is stable.
  - New hourly `opencode-models-sync` job for mn01 (`*:53`, no
    `--serve-config` — no opencode-serve there): declared in
    ssot.jobs.yml, rendered to `systemd/generated/mn01/`, installed
    (`~/.config/systemd/user/`, timer enabled, first service run rc=0).
- tony-omen: models-sync already green (hourly :49, rc=0 at 02:52);
  its stale `OPENCODE_LANES` comment in jev-lane.conf superseded by the
  new drop-in.
- Verified: opencode v2.4.5 on both; LiteLLM gateway reachable
  (401 = auth-required, route alive); real smoke
  `opencode run --standalone --model litellm/gemini-3.5-flash-free`
  returned "ok" on BOTH hosts.
- runner-agent binary: tony-dell `runner-agent-converge.timer`
  REDEPLOYED the pinned build fleet-wide at 03:34 — both hosts now run
  sha256 `2de08f6d` (= master pin).

## Scope boundary (important)

`OPENCODE_LANES=1` is groundwork, NOT claim capacity — the staged
dispatch window is compiled `STAGED_LANE_HOSTS={idc02,con01}` in
dispatch_repos.py + runner-agent._staged_lane_hosts, and both hosts sit
at lane stage S0 (no stage.json). Consequences, all verified in code:

- lane_envelope claims on mn01/omen defer "this host is not a member"
  (no attempt burned).
- Unstaged free_lane-classified cards are now HELD on both hosts for
  staging (previously devin-ran at swe-2-flash-medium) — intended lane
  semantics, matches idc02/con01; `executor=devin` pins unaffected.
- Actual drain capacity needs: pool-membership code change +
  per-host lane stage promotion (S0→S3 ladder; con01's program is the
  template — docs/ssot/jobs/ops/2026-12-20-opencode-lane-con01-s0-s1.yml).

## SSOT/doc updates (commit 0ca1461efe8 on dispatch branch)

- `ansible/inventory/host_vars/{mn01,tony-omen}/vars.yml` —
  runner_lane_dropins (+ mn01 litellm-chaba.env slot).
- `docs/ssot/infrastructure/ssot.jobs.yml` — mn01 opencode-models-sync.
- `docs/ssot/infrastructure/ssot.devnest-lanes.yml` — free-opencode
  target_host now records mn01/omen enabled-but-non-pool/S0.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — mn01 census
  (+opencode-models-sync.timer, runner-agent lane note); tony-omen
  stale "runner-agent disabled" entries corrected (timer verified
  enabled+firing live).
- `systemd/generated/mn01/opencode-models-sync.{service,timer}` +
  `docs/ssot/generated/jobs.mn01.yml` (rendered).
- Trail doc: `docs/ssot/jobs/ops/2026-12-20-opencode-lanes-mn01-omen.yml`.

## How to verify

- `systemctl --user show runner-agent.service -p Environment` on mn01
  / `ssh tony-omen 'systemctl --user show runner-agent.service -p
  Environment'` → contains `OPENCODE_LANES=1` + `OPENCODE_BIN=...`.
- `ssh tony-omen 'systemctl --user list-timers opencode-models-sync.timer'`
  and on mn01 same → both armed; `journalctl --user -u
  opencode-models-sync.service` → rc=0.
- `opencode run --standalone --model litellm/gemini-3.5-flash-free "…"`
  with litellm-chaba.env sourced → completes on both hosts.
- Commit `0ca1461efe8` on this dispatch branch.

spec_coverage:
  - item: "(1) ansible-first — check existing playbooks for opencode/env management before ad-hoc"
    status: done
    note: "playbooks/runner-lane.yml identified as the managed path; host_vars runner_lane_dropins declared + playbook-equivalent drop-ins written (no ansible on mn01; vault lives on dell controller)"
  - item: "(2) verify opencode binary + LiteLLM reachability on both hosts"
    status: done
    note: "v2.4.5 at ~/.opencode/bin on both; gateway 100.102.134.91:4000 -> 401 both; real opencode run smoke 'ok' on both"
  - item: "(3) set OPENCODE_LANES=1 in the runner-agent unit Environment (copy idc02 pattern)"
    status: done
    note: "opencode-lane.conf drop-in on both, OPENCODE_LANES=1 + OPENCODE_BIN pin; env verified via systemctl show"
  - item: "(4) run opencode-models-sync on both to confirm profiles resolve"
    status: done
    note: "omen: hourly job green rc=0; mn01: ran sync --write (created map, curated enabled-7), declared+installed hourly job, first run rc=0; 14 profiles checked, breaking=[]"
  - item: "(5) smoke: claim a trivial chore-class card or runner-agent self-test if one exists"
    status: done
    note: "no card claim possible — neither host is in STAGED_LANE_HOSTS and both are lane S0 (claims would defer by design); substituted a real opencode litellm smoke run on each host, both returned ok"
  - item: "Done-when: both hosts report OPENCODE_LANES=1 in runner env, models-sync green, lane catalog/SSOT updated, host-hygiene followed"
    status: done
    note: "env verified both hosts; models-sync green both; ssot.devnest-lanes/jobs/audit.hosts + generated units updated; secrets via ~/.config/secrets + declared slot; job doc + rollback recorded"

lessons:
  - "OPENCODE_LANES=1 alone never creates claim capacity — STAGED_LANE_HOSTS {idc02,con01} is compiled into dispatch_repos.py AND mirrored in runner-agent._staged_lane_hosts; non-pool hosts defer lane_envelope claims and HOLD unstaged free_lane cards (stop devin-running them) once the flag lands."
  - "sync-opencode-models.py --write --config-seed creates ~/.config/opencode/opencode.json with ALL routes enabled — curate disabled:true to the peer enabled-set afterwards; sync never re-enables disabled entries so the curation is stable."
  - "mn01 had the opencode binary but zero lane plumbing (no litellm secrets, no opencode.json, no models-sync job) — binary presence and lane enablement are separate gates (ssot.host-software vs ssot.devnest-lanes + ssot.jobs)."
  - "tony-dell runner-agent-converge.timer redeploys the pinned runner-agent fleet-wide on its own cadence — a mid-session ~/.local/bin/runner-agent hash change is the converge wave, not drift; check the pin in scripts/devin/runner-tooling.manifest.json."
  - "ssot.audit.hosts.yml census goes stale silently — omen's 'runner-agent disabled' entries were wrong (timer enabled+firing); verify live unit state before trusting expected_state notes."
