# Dispatch outcome — pin bge-m3 resident on tony-dell for the embed-pool :11446 leg

Card: `pin-bge-m3-resident-on-tony-dell-for-the-a3cddf` (OPS-3402, follow-up OPS-3224)
Branch: `dispatch/20261226-025058-follow-up-from-embed-pool-over`

## What changed

- `scripts/ops/ollama-warm-bge.sh` (new, +x) — repo copy of tony-omen's
  `~/.local/bin/ollama-warm-bge.sh` warmer: waits for the Ollama API,
  POSTs `/api/embed` with request-level `keep_alive:-1` so ONLY bge-m3
  stays pinned, logs via `logger -t ollama-warm-bge`, always exits 0.
  `OLLAMA_WARM_API`/`OLLAMA_WARM_MODEL` env overrides added.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job
  `embed-pool-warm-bge-tony-dell` (host tony_dell, dispatch systemd,
  every 10m, timeout 3m, condition_path on the script, emit_run).
- `systemd/generated/tony_dell/embed-pool-warm-bge-tony-dell.{service,timer}`
  — rendered manifests (OnBootSec=1min, OnUnitActiveSec=10min,
  Persistent, TimeoutStartSec=180, job-emit ExecStopPost).
- `docs/ssot/generated/jobs.tony_dell.yml` — catalog regenerated (187 jobs).
- `docs/ssot/jobs/infrastructure/2026-12-26-embed-pool-warm-bge-tony-dell.yml`
  — trail doc (findings, keep_alive semantics proof, install/verify path,
  rollback, lessons).

## Result

The dell embed-pool defer leg gets the omen warm-pin mechanism as
declared, rendered state. Verified live on dell (ollama 0.40.8):
`keep_alive:-1` moves `/api/ps` expires_at to ~year 2319 (indefinite);
`keep_alive:"10h"` moved it 06:53→12:55 — per-request pin works and
touches only bge-m3 (qwen2.5:7b chat expiry untouched). Script dry-run
via `ssh tony-dell bash -s` returned rc=0 with journal confirmation
"bge-m3:latest pinned (keep_alive=-1)". Warm embed on dell loopback:
1.7–10.9s (< 16s pool timeout); cold load ~29s is the gap this closes.
Gates: `render-jobs.py --check` OK (581 jobs/8 hosts);
`jobs-render-drift.py --repo-only` 7 ok / 0 warn / 0 fail.

**Install is post-merge by design**: jobs-units-converge consumes the
committed manifests in dell's exec checkout, so the timer cannot be
installed before this branch merges. converge-check auto-apply (COPY
ungated + ACTIVATE `jobs_units_apply=true`) lands+enables it on its
next pass after `chaba-repo-sync` pulls master; manual equivalent:
`scripts/ansible-run.sh playbooks/jobs-units-converge.yml --limit tony_dell -e jobs_units_apply=true`
from the tony-dell controller. Post-install verify (per spec): bge-m3
resident in `/api/ps` >1h; embed through idc03 :11446 <16s;
embed-upstream-watch defer probe for 127.0.0.1:11446 consistently up.

Deviation note: omen's ExecStartPost hook was NOT ported — dell ollama
is a system unit (`User=ollama`, `/etc/systemd/system/ollama.service`)
unreachable from tony user units; the rendered timer's OnBootSec=1min +
10m re-arm bounds the post-restart cold window. Documented in the trail
doc and job note.

## spec_coverage

- item: "scripts/ops or ansible/files equivalent of omen ollama-warm-bge.sh + units (request-level keep_alive pin, ~10min re-arm)"
  status: done
  note: scripts/ops/ollama-warm-bge.sh + rendered embed-pool-warm-bge-tony-dell.{service,timer} via ssot.jobs.yml (the jobs-render path the card offered); ExecStartPost N/A on dell (system unit) — see trail doc.
- item: "Declare in docs/ssot/infrastructure/ssot.jobs.yml"
  status: done
  note: job embed-pool-warm-bge-tony-dell added; manifests + catalog regenerated; render/drift gates clean.
- item: "Install via governed path (jobs-units-converge jobs_units_apply=true from tony-dell controller, or omen-style playbook)"
  status: partial
  note: declared+rendered only — converge consumes committed manifests on the dell controller, so install necessarily lands post-merge via converge-check auto-apply; manual command recorded in trail doc + card comms.
- item: "MAX_LOADED_MODELS=2 coexistence; pin bge-m3 only, request-level keep_alive NOT env -1"
  status: done
  note: script sends keep_alive:-1 per-request; verified live that qwen2.5:7b expiry is untouched and bge-m3 pins indefinitely on 0.40.8.
- item: "Verify: bge-m3 resident >1h; embed via idc03 :11446 <16s; embed-upstream-watch defer probe consistently up"
  status: partial
  note: pre-install evidence gathered (warm embed 1.7–10.9s on dell loopback, pin semantics proven, script rc=0 on host); >1h residency + :11446/watch verification require the installed timer — pending post-merge converge.
- item: "Trail doc under docs/ssot/jobs/infrastructure/ or monitoring/"
  status: done
  note: docs/ssot/jobs/infrastructure/2026-12-26-embed-pool-warm-bge-tony-dell.yml

lessons:
- keep_alive:-1 IS honored on ollama 0.40.8 (/api/ps expires_at -> year 2319); an unchanged expires_at after a -1 probe means a later default request already slid it back — that is the documented re-pin cadence, not a failure.
- embed-pool-capacity producers probe /api/embed every 2min WITHOUT keep_alive — they slide the pin expiry; timer interval must stay below OLLAMA_KEEP_ALIVE env (10m < 30m on dell).
- dell ollama is a SYSTEM unit (User=ollama) — omen's ExecStartPost-via-user-drop-in pattern does not port; OnBootSec + periodic re-arm is the equivalent.
- jobs-units-converge consumes COMMITTED manifests in the dell exec checkout — a dispatch branch can declare+render a job but cannot install it before merge; that is expected, not a gap.
