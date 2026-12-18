# Dispatch outcome — disk-remediate OPS-2013 part-C restore

Card: `disk-remediate-yml-lost-ops-2013-part-c-ffe98f`
Branch: `dispatch/20261218-222516-conformance-sweep-2026-12-13-u`
Commit: `5a7b2b9191c` — "disk-remediate: restore OPS-2013 part-C handlers dropped by #342"

## What changed

`ansible/playbooks/disk-remediate.yml` (+225/-15): restored the handlers
PR #342 (d65337b47ec) dropped, rebased onto the #342 pressure-based T1
structure (needs_fix + apply + --limit + tier-1 assert all preserved):

- **Chrome SW CacheStorage probe + sweep** — du total over
  google-chrome/chromium profile roots every assessment; T1 fix deletes
  files >`disk_chrome_cache_age_days` (7d) only when total >
  `disk_chrome_sw_cap_gib` (5 GiB, the documented bound shared with
  `chrome-sw-cache-gc.py`'s CHROME_SW_CAP_GIB).
- **devin sessions.db VACUUM double-gate** — db+wal+shm byte probe,
  fuser idle probe (added `fuser` to tool detection, idx 7), then
  `wal_checkpoint(TRUNCATE)`+`VACUUM` under `timeout 900` gated on
  idle AND post-cleanup avail > db + `disk_devin_vacuum_headroom_gib`
  (2 GiB). Runs after the post-cleanup df re-probe; a second re-probe
  feeds new `disk_df_final` so post level/report/JSON reflect the gain.
- **root-owned $HOME count + board escalation** — same-commit part-C
  item the card didn't name but the jobs doc/runbook document:
  `-e disk_escalate_card=<id>` posts a board-api comment; opt-in,
  empty default, never auto-deletes.
- Header comment, vars, assessment msg, post-remediation msg updated;
  stale "Chrome SW cache / Devin sessions.db stay human-escalated"
  line corrected.

Card's third bullet ("tony-dell devin prune parity") was **not**
dropped — it was never in the playbook; `devin-session-prune` (Sun
02:30) + `devin-cleanup` (Sun 03:30) for `tony_dell` live in
`ssot.jobs.yml` (~L1516-1559) and are intact. No restore needed.

## Latent bugs fixed during verification

- `copy:` status-JSON writes fatal'd on any checkout lacking
  `reports/ansible-benchmark/disk/` (no mkdir -p) — added an ensure-dir
  file task, same pattern as disk-headroom.yml.
- `--skip-tags fix` (the documented extra safety net) omitted the
  VACUUM task entirely so `register:` never fired and bare
  `disk_vacuum is changed` fatal'd — added `is defined` guard. The
  defect existed in the original #328 code too.
- fuser-idle gate hardened: original treated absent-fuser as idle;
  now requires binary + clean rc==1 (verified fuser semantics live:
  0=holders, 1=idle, >1=error — fails closed).
- Chrome sweep `changed_when` keyed on `-print` output (the original
  unconditional `echo` made every run report changed).

## Verification

- `ansible-playbook --syntax-check` clean (ansible-core 2.22.1 venv —
  no ansible on mn01; vault file bypassed via env for check only).
- Live smoke on mn01 (`-c local`, minimal inventory, become patched
  only on the two report-only /var+snap probes in a throwaway copy —
  mn01 has no passwordless sudo; copy deleted after):
  - `--check`: 25 ok / 0 failed; all new probes ran, real telemetry
    (chrome-sw=447944KiB, sessions.db idle=False in_use=True — mn01's
    own devin CLI holds the db, gate correctly blocks VACUUM,
    root-owned=6).
  - real dry-run (apply=false): status JSON written, dir ensure worked.
  - forced apply + `--skip-tags fix`: 33 ok / 0 failed — full
    post-remediation chain (re-probe → headroom parse → df_final →
    level → report → post JSON) exercised; all mutating tasks skipped
    by tag, zero host mutations.
- PENDING on-controller: first real `--check --diff --limit` from
  tony-dell against a browsing host exercises the sweep/vacuum apply
  paths (not run here — would mutate a live host's caches).

## Deliverables / trail

- `docs/ssot/jobs/infrastructure/2026-12-18-disk-remediate-ops2013-restore.yml`
  — decision + evidence record.
- Consumer docs needed **no edits** — the restore makes
  `chrome-sw-cache-gc.py` header, both jobs docs, the runbook, and
  disk-trend-watch help text true again (option (a) chosen per card
  preference).
- Verdict JSON left as the sweep's point-in-time record; card comms
  posted with outcome.

## How to verify

```
cd ansible && ansible-playbook -i inventory/hosts.yml \
  playbooks/disk-remediate.yml --check --diff --limit <host>
# assessment line shows: chrome-sw=…KiB devin-db=…MiB
#   (sessions.db idle=… in_use=…) root-owned-in-home=…
```

## lessons:

- `--skip-tags fix` omits tasks BEFORE `register:` fires — any `when:`
  referencing a tag-skipped task's registered var needs `is defined`
  first or the playbook fatal'd mid-run (bit the restored VACUUM chain;
  same latent bug existed in the #328 original).
- `copy:`/`template:` do not create parent dirs — artifact-writing
  playbooks need an explicit `file: state=directory` task or they fatal
  on fresh checkouts/worktrees.
- fuser exit codes (util-linux): 0=holders found, 1=idle, >1=error —
  gate on rc==1 for "proven idle", never treat probe-error as idle.
- ansible `command -v` must run via `shell:` (builtin) — the file
  already documents this latent bug; don't regress it when extending
  the tool-detect loop.
- Conformance "lost handler" cards: check whether the dropped item
  lived in the playbook at all — the tony-dell devin prune parity was
  ssot.jobs.yml entries that #342 never touched.
