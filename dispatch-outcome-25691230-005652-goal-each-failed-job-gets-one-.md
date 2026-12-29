# Dispatch outcome — fleet-chronic-job-failures-triage (attempt 2)

Card: fleet-chronic-job-failures-triage
Branch: dispatch/25691230-005652-goal-each-failed-job-gets-one-
Commits: 42f0dd2e25f (fixes + ssot.jobs.yml + rendered units),
         57950d813d8 (verdict trail doc)

## What changed / what was found

**Fleet root cause (fixed live):** idc03 rebooted 2026-12-29 22:12 and
cloud-init regenerated all ssh host keys; fleet known_hosts pins were
stale, so every ssh/rsync to idc03 failed — that single cause explained
the idc03-side high-rate cluster (board-statics-sync, web-srv-sync,
audit-edge-upstreams ship). Verified the new ed25519 fingerprint
SHA256:uy4OJnZtZFxoEEXGaxsbBEMvcM6C+GZcH0Hni5rCXG4 against idc03's own
/etc/ssh pubkey over tailscale, then refreshed known_hosts on
tony-dell, idc02, con01, tony-macbook (backups
~/.ssh/known_hosts.bak-20261230-idc03rekey).

**Code fixes committed:**
- scripts/litellm/or-credits-poll.py — the script existed only as an
  untracked file in idc03's served checkout; the rendered unit execs
  the exec checkout -> ENOENT, 13/13 hourly fails since 12-28.
  Committed verbatim (docstring env path corrected).
- scripts/ops/db-freshness-watchdog.py — post_inbox() KeyError
  'ts_col' on the unreadable/no-rows failure dicts crashed the alert
  path exactly when it fired; all failure dicts now carry ts_col and
  the alert lane prints expected_alert_exit markers.
- scripts/mddb/vector-reindex.py — TypeError joining policy_skipped
  dicts in the con01 summary line (14/14 fails).

**ssot.jobs.yml:** timeout cap raises — tony-dell-monitor 1m->3m,
chaba-standard-drift 5m->10m, set50-factsheet-collect 60m->2h,
model-bench 30m->45m, ada-pi-orch-bench 2h->3h, global-index-bars
15m->45m, fleet-jobs-report +timeout 10m, mcp-fleet-report +timeout
15m (both were starving on the ~5m shared default); session-audit
+BOARD_API env (script default 127.0.0.1:8787 is refused on tony_omen);
db-freshness-watchdog expected_alert_exit:true. Rendered units
regenerated for all 7 repo hosts + catalog.

**Verdicts:** every chronic/high-rate job got one — see
`docs/ssot/jobs/ops/2026-12-30-chronic-job-failures-triage.yml`.
Recovered/expected jobs (log-shipper x2, kanban-sync,
cam-wall-pull-vps, opencode-models-verify, devin-dispatch-watch,
wp-cam-snapshot per-camera empties, aihub-credit-usage-sweep warn
contract) marked expected; the rest fixed or carded.

**Follow-up cards filed:** job-mddb-follower-con01-bind-addr (MEM-3683),
job-embed-lane-news-idc03-504 (MEM-3684),
chaba-pytest-suite-tony-omen-44-failures (OPS-3685),
litellm-or-credits-poll-spend-hook-dedup (OPS-3686).

## Result / how to verify

- `git log` on the dispatch branch: 2 commits; rendered units staged.
- yaml.safe_load(ssot.jobs.yml) and py_compile on edited scripts pass.
- Verify recovery: job-runs.jsonl should show rc=0 for
  board-statics-sync, web-srv-sync, audit-edge-upstreams, or-credits-poll,
  db-freshness-watchdog, vector-reindex within their next windows.
- NOTE (job-cards rule): dispatch close-out does not install units —
  ssot.jobs.yml changes need install evidence (timer active on target
  hosts via render-jobs.py --install / ansible) before the card can be
  fully verified; kanban-act may hold in review until then.
  jobs-render-drift.py FAILs daily on declared-but-uninstalled units.

spec_coverage:
  - item: "Timeout cluster: check shared RuntimeMaxSec cap vs real runtime; decide per job raise/incremental/split"
    status: done
    note: "8 jobs cap-raised or given explicit timeout in ssot.jobs.yml (incl. mddb-backup-adjacent starvers fleet-jobs-report/mcp-fleet-report on the ~5m default); verdicts in trail doc"
  - item: "100% failures: read last run per job and fix or retire"
    status: done
    note: "or-credits-poll (ENOENT->committed), db-freshness-watchdog (KeyError->fixed), vector-reindex (TypeError->fixed); mddb-follower/embed-lane-news/pytest-suite carded with evidence"
  - item: "High-rate: group by root cause before touching individually"
    status: done
    note: "idc03 ssh host-key root cause fixed live (known_hosts refresh x4 hosts); auth/contract cases marked expected; remainder carded"
  - item: "Each failed job gets one verdict"
    status: done
    note: "verdicts list in docs/ssot/jobs/ops/2026-12-30-chronic-job-failures-triage.yml covers the chronic set; recovered jobs marked expected"

lessons:
  - "idc03 reboots regenerate ALL ssh host keys via cloud-init — after any idc03 reboot, refresh known_hosts fleet-wide before declaring ssh/rsync jobs broken; fingerprint-verify against the host's own /etc/ssh pubkey over tailscale first."
  - "ssot.jobs.yml edits require re-render: python3 scripts/render-jobs.py --host <each repo host> + render-jobs-catalog.py, or the pre-commit render-drift gate blocks."
  - "Scripts that 'worked' on the served checkout can ENOENT on exec checkouts — check which checkout the rendered unit's ExecStart actually points at before assuming the file is missing everywhere (untracked-file trap: or-credits-poll.py)."
  - "expected_alert_exit jobs still need their alert path to actually run — a KeyError in post_inbox means the 'expected' exit was masking a crash in the reporting lane itself."
  - "Job-card done-when needs install evidence: ssot.jobs.yml/rendered-unit commits alone leave declared-but-uninstalled units that jobs-render-drift.py flags daily."
