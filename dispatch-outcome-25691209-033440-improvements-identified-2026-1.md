# dispatch-outcome — colab-lane-hardening (OPS-2033)

## What changed

All five hardening items implemented in the dispatch worktree
(`dispatch/25691209-033440-improvements-identified-2026-1`), commits
`3d1a0b2a167` (prior-session quota/progress infra, swept in by the
compaction commit) + `8234be2c4ab` (this session's completion). Nothing
pushed, nothing deployed — the live lane reads `queue/*.py` from Drive,
so deployment is a separate rclone sync (noted on the card).

1. **Per-pack checkpoint/resume** — contract, not mechanism. Packs write
   `packs/<name>/progress.json` atomically; the runner reads it into
   `queue/lease.progress` every heartbeat and appends `progress=d/t` to
   packs-index fail events. Exemplars: `doc-render-ss1` pack.yml
   (`prog()` per shot) and `devnest-qwen3-8b-hf-prestage/prestage.py`
   (download/verify/archive phases + archive+manifest resume fast-path).
2. **Quota guard** — runner publishes `queue/pack-costs.json`,
   `queue/quota-events/<day>-<worker>.json`, `queue/quota-status.json`
   (month gpu/vm actuals + pending estimate). `mcp-colab` reads them in
   `colab_queue_start` before publishing the request: every call returns
   a `quota[YYYY-MM]` estimate line; `COLAB_QUOTA_ENFORCE=1` +
   `COLAB_MONTHLY_GPU_MIN=<gpu-min>` refuses over-budget projections
   (`override_quota=True` bypasses once). Estimate-only by default.
   Auto-queue in `colab-t4-connect.mjs` logs an `autoqueue-quota` event.
3. **Stale runtime-record GC** — `runtime_registry.gc_stale` deletes
   records >`NEST_RUNTIME_GC_S` (24h) on any live `register()`
   (throttled 1h); `colab_session_status` collapses >24h records behind
   a count line.
4. **Drive OAuth grant watch** — connect script mirrors every
   consent/OAuth click to `queue/oauth-consent/<ms>.json` (deduped);
   doctor check 7 reports the count.
5. **colab-mcp bridge E2E** — `scripts/colab/colab-mcp-e2e.py`: stdio
   MCP probe (initialize → tools/list → tools/call
   open_colab_browser_connection → verify new tab on CDP Chrome).
   Written but NOT exercised live — must run on tony_omen where
   colab-mcp lives; first run may need `--server`/schema tweaks (script
   prints the discovered inputSchema).

## Verification

- `python3 -m pytest tests/colab/ -x -q` → **114 passed, 9 skipped**
  (incl. 9 new tests: GC/progress in test_runtime_registry, quota guard
  in test_mcp_colab_control).
- `py_compile` all touched .py; `node --check` connect script;
  `bash -n` doctor — all clean.
- Live verification pending Drive sync (see deploy note).

## Deploy note (follow-up)

`queue-runner.py` + `runtime_registry.py` must be rclone'd to
`gdrive:ada-nest/queue/` (runner.py name on Drive) for the live lane —
the runner-drift pitfall from card comms applies. `colab-lane-doctor.sh`
check 8 warns while `quota-status.json` is absent/stale.

Job record: `docs/ssot/jobs/devnest/2026-12-09-colab-lane-hardening.yml`.
KB updated: `docs/kb/colab-mcp-jobs.md` (checkpoint + quota sections),
`docs/kb/colab-t4-connect-lane.md` (OAuth watch, E2E probe pointer).

lessons:
- The compaction-summary commit sweeps uncommitted worktree changes into git — check `git status` vs `git show --stat HEAD` before assuming prior-session edits are uncommitted.
- progress.json must live at packs/<name>/ root ($PACK_DIR), not under out/ — runtime_registry.pack_progress and the lease reader look there.
- quota-events uses per-worker-day filenames (<yyyymmdd>-<worker>.json) not per-unit files — rclone has no append, so read-modify-write own file only.
- colab-mcp E2E can't run from a dispatch worktree — the server lives on tony_omen behind BROWSER=chrome-cdp-open.sh; the probe script is the deliverable, live run is a follow-up.
