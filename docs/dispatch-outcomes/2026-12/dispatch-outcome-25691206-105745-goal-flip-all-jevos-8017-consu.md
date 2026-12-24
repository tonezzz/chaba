# Dispatch outcome — jevos-consumer-flip-idc03 (OPS-1827)

## What happened

Gate check: the spec's >=24h soak gate was **waived by Tony** (card comms
2026-12-06 10:56 — "flip NOW, don't wait for the full 24h", ~19h soak elapsed
+ idc03 memory-headroom proof). Executed the full flip: consumers idc02->idc03
and retired idc02's flapping jevos copy.

## Changes

**Live (applied this session):**
- `board-api.env` on idc03: `JEVOS_URL=http://100.102.134.91:8017` via
  `env-key-set.yml` (governed path, backup + restart + assert); verified in
  the running process environ. chaba-board-api active, :8787 health 200.
- runner-agent `jev-lane.conf` drop-ins on idc03, idc02, tony-omen, tony-dell,
  mn01: appended `Environment=JEVOS_URL=http://100.102.134.91:8017` +
  daemon-reload; verified via `systemctl --user show` on all 5.
  (con01 has no JEV_LANE — untouched.)
- idc03 `kanban-dispatch.service`: re-rendered unit with env JEVOS_URL
  installed; `jev-lane-probe.{service,timer}` rendered for idc03 installed,
  timer enabled (manual run in progress at session end, next timer 12:00).
- idc02 `jev-lane-probe.timer` disabled --now (would fail hourly vs dead
  :8017 until retarget landed).
- idc02 `jevos.service` **disable --now** — inactive/dead; unit file +
  ~/jev-bench checkout kept ~7d warm rollback; ~2G memcg reclaimed.
  idc02:8017 now refuses connections; idc03:8017 ready (fingerprint
  d6c9958f, NRestarts=0, ~710MB/1.6G under load).

**Repo (commit 4183651354c on dispatch branch — merge contract):**
- Code defaults -> `http://100.102.134.91:8017`: `scripts/board/dispatch_repos.py`,
  `scripts/jev/{code-decision,code-decision-eval,loop-gate}.py`,
  `scripts/ops/decision-arena.py` (lane-corpus-build/probe/card-triage
  inherit dr.JEVOS — no edit needed).
- `ssot.jobs.yml`: kanban-dispatch `env.JEVOS_URL`; jev-lane-probe retargeted
  host idc02->idc03 + explicit `env.JEVOS_URL` + updated note.
- `ssot.devnest-lanes.yml` JEVOS_URL note; `ssot.audit.hosts.yml` jevos notes
  (idc03=PRIMARY, idc02=inactive/RETIRED-to-warm-standby w/ rollback).
  `ssot.host-capacity.yml` checked — no :8017 reference, unchanged.
- `systemd/generated/`: idc03 kanban-dispatch.service + jev-lane-probe.*
  regenerated; idc02 jev-lane-probe.* removed.
- Evidence: `docs/ssot/jobs/infrastructure/2026-12-06-jevos-consumer-flip.yml`.

## Verification

- Producer: both /health probes; idc03 fingerprint identical to idc02's.
- Surface: `lane-classify-probe.py --base-url http://100.102.134.91:8017
  --limit 3` → n=3 errors=0, real inference, low-conf profile matching the
  idc02 baseline (fallbacks dominate by design, conf<0.5 floor).
- Consumer env: board-api proc environ + all runner-agent units +
  kanban-dispatch unit all carry JEVOS_URL=idc03 (systemctl/proc verified).
- Error-rate watch: first full probe run on idc03 (load ~14) recorded
  errors=38/84 — all 30s per-case timeouts on the largest-payload tail
  (video-*/yolo-*). Calm-window full-corpus repro: 5/84 errors, same tail,
  p50 3.9s (faster than idc02's ~10-11s). Production classify_lane shares
  the 30s timeout → heavy cards degrade to fallback→devin (safe, cost-only).
  Hourly probe stats on idc03 are the trend signal; if errors stay >~5%,
  follow-up on classify timeout/threads — do NOT re-enable idc02 for this.
- Post-flip watch (continuation, not a gate): hourly jev-lane-probe stats on
  idc03 + card lane_source stamps — fallback= spike or probe errors = rollback
  signal (re-enable idc02 jevos + repoint JEVOS_URL; stateless, no data move).

## Notes / follow-ups

- Code-default propagation completes on merge -> repo-sync (served
  chaba-tony-dell ~15min, exec checkouts hourly). Until then, env pins cover
  every always-on consumer; stale-checkout ad-hoc script runs degrade to the
  safe fallback arms (classify→devin, code-decision→student).
- idc02 jev-lane.conf needed a rewrite (no trailing newline had glued the
  appended var onto OPENCODE_LANES) — caught via systemctl show, fixed clean.
- runner-agent.py's classifier is keyword-only — it never HTTP-calls jevos;
  the env pins are card-prescribed insurance, the real :8017 consumers were
  board-api + kanban-dispatch + probe + ad-hoc scripts.

lessons:
- Appending `Environment=` lines to systemd drop-ins with `>>` glues onto a
  missing trailing newline — check `cat -A` or rewrite the file; verify with
  `systemctl --user show -p Environment` after daemon-reload.
- `systemctl --user show -p Environment` does NOT expand EnvironmentFile
  contents — prove env-file flips via /proc/<MainPID>/environ instead.
- render-jobs.py --install is local-only, but rendered artifacts in
  systemd/generated/<host>/ can be scp'd + daemon-reload'd on the target to
  land a retarget before the manifest merge (identical bytes post-merge).
- dispatch_repos.JEVOS is read at import time — env flips need a service
  restart (env-key-set restart_units) or next oneshot activation to take.
