# Dispatch outcome — aihub-bridge-hardening (OPS-3319)

Card: `docs/ssot/kanban/cards/aihub-bridge-hardening.yml`
Branch: `dispatch/20261226-041712-goal-harden-the-ai-hub-bridge-` @ e2dec06ff08
Job trail: `docs/ssot/jobs/infrastructure/2026-12-26-aihub-bridge-hardening.yml`
Runbook: `docs/kb/aihub-page-capture.md` (new "Hardening" section)

## What changed

All four card items implemented in the chaba repo (worktree-only; NOT
deployed — deploy path is merge → chaba-repo-sync →
`ansible-playbooks/aihub-bridge.yml --limit tony-dell` → extension reload
→ one-time token entry, see below).

1. **Queue TTL** — `page-dump-bridge.mjs` `sweepQueue()` evicts commands
   older than `COMMAND_TTL_MS` (30 min default, env), caps queue at
   `MAX_COMMANDS` (500), stamps `_seen_at` on undated commands, and drops
   foreign/missing-token entries. Runs on every `/commands`, `/status`,
   `/commands/ack` and a 60s interval — bounded even with a dead
   extension. Queue writes now atomic (tmp+rename). `/status` exposes
   `queue.{pending,ttlMs,maxCommands,evictedTotal}` + `auth.required`.
2. **Auth token** — shared `auth_token` in deployed
   `~/.local/ai-hub/config.json` (or `AIHUB_BRIDGE_TOKEN` env), never in
   the public repo config. All endpoints except `/health` require Bearer
   or `?token=` (timingSafeEqual); `/config` strips the secret; queued
   commands must carry `token` or they are evicted. Producers stamp it
   automatically. Ansible playbook preserves/generates the token
   on-host and chmods config 0600. Extension sends it via new
   `bridgeFetch()` from `chrome.storage.local.bridgeToken`, entered once
   in the sidepanel (new "Bridge token" field, manifest 0.4.9). No token
   configured = fully open, backward compatible.
3. **Poll latency** — alarm `periodInMinutes` 1 → 0.5 (chrome.alarms 30s
   floor, Chrome 120+; older clamps to 1min = no regression) plus a
   debounced `tabs.onUpdated` wake (5s debounce, 15s min gap) and
   `kickPoll()` on install/startup.
4. **tab_match adoption** — sweep `TARGETS` got per-slug `tab_match`
   (aistudio rate-limit, console /billing, console /iam-admin,
   app.devin.ai/org/); `settrade_aihub_portfolio` sends
   `tab_match=wma1.settrade.com` on navigate/eval_js/click;
   `aihub-cmd.py` gained `--tab-match` on capture/eval;
   `capture_aihub_dump.py` gained `--tab-match`. Chose adoption over
   host-default fallback to avoid hijacking unrelated same-host tabs.

Side fixes: `capture_aihub_dump.py` `_queue_command` previously
**overwrote** commands.json (`cat >`) — now merges atomically;
`aihub-cmd.py` enqueue writes via tmp+os.replace.

## Verification

- Live bridge under node v22.12.0 (temp HOME, PORT=19876): `/health`
  open; all other endpoints 401 without token, 200 with Bearer and
  `?token=`; bad token 401; expired + wrong-token commands evicted
  (`evictedTotal=2`); `_seen_at` stamped; ack removes + records result;
  `/config` strips `auth_token`; open mode (no token) serves tokenless
  queue unchanged.
- `node --check` clean: page-dump-bridge.mjs, background.js,
  sidepanel.js.
- `pytest tests/ops/test_aihub_bridge_hardening.py` — 15 passed
  (static contract + functional enqueue token-stamping against temp
  HOME). `tests/test_ssot_validate_refs.py` — 6 passed.
- Python producers `py_compile` clean; playbook YAML parses.

## Deploy notes (not done by this dispatch)

1. Merge branch → tony-dell chaba-repo-sync picks up extension files.
2. `ansible-playbook playbooks/aihub-bridge.yml --limit tony-dell` —
   installs bridge, preserves/generates `auth_token`, restarts unit.
3. `chrome://extensions` → reload unpacked AI Hub (0.4.9).
4. Sidepanel → NotebookLM → Auth → "Bridge token" → paste value from
   `~/.local/ai-hub/config.json` on tony-dell (one-time). Until entered,
   the extension 401s — producers unaffected (they stamp from the file).

spec_coverage:
  - item: "queue TTL / eviction in page-dump-bridge.mjs"
    status: done
    note: "sweepQueue() TTL+cap+token-evict on reads/acks/60s interval; verified live (evictedTotal=2) + pytest"
  - item: "shared token in config.json / auth token validation"
    status: done
    note: "auth_token gate on all endpoints but /health, queue token check, producer stamping, ansible preserve/generate, sidepanel entry; verified 401/200 matrix live"
  - item: "optimized poll latency (shorter period or wake path)"
    status: done
    note: "alarm 1min->0.5min (30s floor) + debounced tabs.onUpdated wake + startup kickPoll in background.js"
  - item: "tab_match adoption for redirect-prone pages"
    status: done
    note: "sweep targets, settrade job, aihub-cmd + capture_aihub_dump flags; per-producer adoption chosen over host-default"
  - item: "verified via service logs and tests without regression"
    status: partial
    note: "code+tests verified locally under node/pytest; live service-log verification requires tony-dell deploy (out of dispatch scope — no push/deploy allowed)"

lessons:
  - "chrome.alarms floor is 30s (periodInMinutes 0.5) on Chrome 120+ — pair with a debounced tabs.onUpdated wake; MV3 setInterval is not service-worker-safe."
  - "Extension auth bootstrap: extensions can't read ~/.local files — token must be entered once via chrome.storage; /config must strip auth_token or the 'secret' is public."
  - "capture_aihub_dump.py used `cat > commands.json` and clobbered the whole queue — audit file-queue producers for merge-vs-overwrite when hardening."
  - "python3 -c remote programs need REAL newlines in the shell arg (inside single quotes), not literal \\n escapes — sweep http_json remote snippet broke once on this."
