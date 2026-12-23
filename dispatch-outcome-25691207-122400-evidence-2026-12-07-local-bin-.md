# Dispatch outcome — local-bin-drift-check-beyond-runner-agent (OPS-2047)

## What changed

- **`scripts/devin/local-bin-deploys.manifest.json`** (new): registry of
  66 repo→`~/.local/bin` deploys outside `runner-tooling.manifest.json` —
  ansible/files pools (dell/omen/idc02/idc03/macbook), playbook-deployed
  scripts (mn01-canary, macbook-day-awake, run-cpu-job,
  fleet-restic-backup, kk-external-backup, playlive helpers,
  devin-desktop-watchdog), and repo-canonical manual installs
  (job-run, session-harvest, devin-usage, health-snapshot,
  prune-devin-sessions, staleness-sentinel, yt-*, line-chat-timeline,
  mddb-restart-with-health, rika-wx-alert, cf-dns-upsert). Each entry:
  `dest`, `source`, `hosts`, `required`, `deploy` path.
- **`scripts/board/runner-fleet-health.py`**: REMOTE_PROBE reads the
  manifest from `origin/master` on each probed host, hashes every
  declared dest, and computes `want = sha256(git show
  origin/master:<source>)` as raw bytes. Tool-pin `inst` probing
  extended from 2 hardcoded tools to all 7 pinned tools. `judge()` emits
  `local-bin` violations for drift/missing-required only on hosts an
  entry declares; unreadable manifest or source degrades to notes.
- **`ansible/playbooks/tony-macbook-base.yml`**: canonical `copy` tasks
  for `desktop-standard.sh`, `display-scale-check` (installed name has
  no `.sh`), `incident-capture.sh` — ansible is now the single deploy
  path for the trio that was previously manual.
- **`tests/devin/test_local_bin_deploys.py`** (new): manifest contract
  tests + judge() behavior tests.
- **`docs/ssot/jobs/infrastructure/2026-12-07-local-bin-drift-check.yml`**:
  job trail.

Note: the playbook + probe-side edits were swept into the worktree's
auto compaction commit `deeff0ec229`; the judge-side changes, manifest,
test, and jobs doc are in `af64e699a59`. Both are on the dispatch branch.

## Surface channel (vs "comms defer like runner-agent")

Leaf scripts are not claim participants, so they cannot gate claims the
way `runner-agent._self_stale_check` does. The established channel for
host-level drift is the `runner-auto-<host>` card written by
runner-fleet-health — the same one `tool-pin` violations use. Drift now
surfaces there as `local-bin` violations with the deploy path and the
"port host-ahead copies back FIRST" warning in HELP.

## Live drift the census already found (will flag post-merge)

- `devin-usage` on tony-omen + tony-dell — repo is NEWER (swe-2-flash
  free-tier pricing + allowance-burn, DEV-0044); installs look manual.
- `prune-devin-sessions.sh` on tony-macbook — stale vs repo's newer
  dispatch-session-hiding + task-dir GC blocks.
- `job-run` on mn01 — diverges from both repo and omen/dell copies.
- `staleness-sentinel.sh` on tony-dell + tony-omen — installed copies
  carry LAN-IP `EVENT_SSH` default; repo uses tailnet `tony-dell`.
  dell's is the LIVE unit copy.
- `kk-external-backup.sh` on tony-macbook — drifted vs
  `scripts/ops/kk-external-backup.sh`.

The check goes live only after merge: the probe reads the manifest from
`origin/master`, so until then every host emits one note
("manifest unreadable") — verified live on tony-dell: 0 violations,
exactly that note.

## How to verify

- `pytest tests/devin/test_local_bin_deploys.py` → 11 passed, 66 subtests.
- `pytest tests/board/test_fleet_host_parsing.py` → 7 passed.
- `python3 -m py_compile scripts/board/runner-fleet-health.py` and the
  REMOTE_PROBE string both compile; `ansible-playbook --syntax-check
  ansible/playbooks/tony-macbook-base.yml` clean.
- Ran REMOTE_PROBE + judge() locally against the real tony-dell checkout:
  tool_pins ok with all 7 dests, installed covers all 7 tools,
  local_bin degrades gracefully pre-merge.

## Commits

- `deeff0ec229` (auto compaction snapshot): playbook deploy tasks +
  probe-side manifest/local_bin/inst changes.
- `af64e699a59`: judge local-bin violations + HELP, manifest, tests,
  jobs doc.

lessons:
- `run()` inside REMOTE_PROBE strips stdout — hashing `git show` output
  through it corrupts the sha; use a raw-bytes subprocess for blob hashes.
- Extending `inst` from hardcoded paths to manifest `dest`s requires
  adding the new key to the `pins` init dict too — a missing key raises
  inside the try and silently degrades the whole tool-pin check to notes.
- Worktree compaction commits (`Compaction summary for session ...`)
  sweep dirty tracked files mid-session — `git status` after resume may
  show less than you edited; check `git show --stat HEAD` before assuming
  work is uncommitted.
- Exec shells keep cwd across calls — a `cd ~/CascadeProjects/chaba` for
  verification silently redirects later `git status`/`pytest` to the live
  checkout; always `cd` back or use absolute paths.
- `display-scale-check` deploys WITHOUT a `.sh` suffix on tony-macbook —
  manifest `dest` must match the installed name, not the repo filename.
