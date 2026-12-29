# Dispatch outcome — register the two ADA-3052 memory-context-loop jobs

Card: `ssot-jobs-yml-register-ada-memory-digest-e5873b`
Branch: `dispatch/20261229-120256-register-the-two-ada-3052-memo`
Commit: `26dc91494c4` — `jobs(idc03): register ada-memory-digest + ada-memory-search-ledger (ADA-3052)`

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — added `ada-memory-digest` and
  `ada-memory-search-ledger` entries (host idc03, dispatch systemd,
  emit_run true, persistent, condition_path on the ada-voice scripts,
  cwd `%h/CascadeProjects/ada-voice`), inserted after
  `ada-memory-merge-proposals`.
- `systemd/generated/idc03/ada-memory-{digest,search-ledger}.{service,timer}`
  — rendered and committed (4 new files).
- `docs/ssot/generated/jobs.idc03.yml` — catalog regenerated
  (`render-jobs-catalog.py`); only the idc03 view changed.

## Spec deviation (deliberate, verified)

The card spec omitted `env:` for `ada-memory-digest`. Live state proved it
required: the hand-installed unit pins
`Environment="MDDB_BASE_URL=http://100.102.134.91:11023/v1"` +
`PYTHONUNBUFFERED=1` (ada-voice commit f120475) because
`backend/mddb_planes.py` defaults MDDB_BASE_URL to `127.0.0.1:11023`,
which is refused on idc03 — without the pin the digest writes degraded
(counts 0, empty key index); this exact bug was hit and fixed live on
2026-12-24. The canonical unit `ada-voice/scripts/ada-memory-digest.service`
carries the same pins. I added the `env:` block to the manifest entry so
the rendered unit preserves live behavior; the ledger needs no env
(ops+CMS defaults are fleet-canonical). Flagged on the card.

## Install path

Preferred path was `ansible/playbooks/jobs-units-converge.yml`, but the
Ansible controller is tony-dell and no ansible binary exists on idc03 —
plus the playbook consumes *committed* manifests, which only exist
post-merge. Used the card's sanctioned fallback:
`python3 scripts/render-jobs.py --host idc03 --ids ada-memory-digest,ada-memory-search-ledger --install`
run on idc03. It wrote all 4 units to `~/.config/systemd/user/`, ran
`daemon-reload`, `enable --now` on both timers, verified byte-identity
(`"identity": "verified"`). The daily converge-check will find zero drift
post-merge since installed bytes == committed render.

## Live state found (card context was stale)

- Both hand-installed timers were already `enabled`+`active` — the
  ada-voice deploy had already landed both scripts on idc03.
- `ada-memory-digest` last ran today 05:50 rc=0 (digests written, promote
  applied); next elapse Wed 2026-12-30 05:54 (+7, inside the renderer's
  5min RandomizedDelaySec herd jitter).
- `ada-memory-search-ledger` last ran Mon 2026-12-28 06:10 rc=0; next
  Mon 2027-01-04 06:13.
- Rendered units supersede the hand pair (same unit names); the render
  adds the `job-emit` ExecStopPost hook (emit_run) the hand units lacked.

## Verification

- `python3 scripts/render-jobs.py --check` → `OK 593 jobs, 8 hosts`
- `python3 scripts/ops/jobs-render-drift.py --repo-only` → 7 ok, 0 fail
- `python3 scripts/ops/jobs-render-drift.py --hosts idc03` → 7 ok, 0 warn,
  0 fail (host lane silent = all installed rendered units byte-identical,
  no orphans, all timers armed)
- `systemctl --user is-enabled/is-active` → both timers enabled+active
- Pre-commit SSOT validation passed (warnings are pre-existing file-wide
  IP-literal notices; the new MDDB_BASE_URL matches existing convention).

spec_coverage:
  - item: "Add ada-memory-digest + ada-memory-search-ledger entries to docs/ssot/infrastructure/ssot.jobs.yml (schema per existing entries; emit_run:true required)"
    status: done
    note: "Both entries added verbatim per spec fields; digest additionally carries env MDDB_BASE_URL+PYTHONUNBUFFERED — spec omitted it but the live unit requires it (ada-voice f120475 degraded-digest bug); deviation documented in note + card comms."
  - item: "python3 scripts/render-jobs.py --check (validate)"
    status: done
    note: "OK 593 jobs, 8 hosts"
  - item: "python3 scripts/render-jobs.py --host idc03 (regenerate systemd/generated/idc03/)"
    status: done
    note: "4 unit files written; jobs.idc03.yml catalog also regenerated (drift gate requires it)"
  - item: "commit ssot.jobs.yml + generated units"
    status: done
    note: "26dc91494c4 on dispatch branch — 6 files (manifest, catalog, 4 units)"
  - item: "install on idc03 — prefer ansible jobs-units-converge.yml; render-jobs --install --ids is deprecated fallback that must run ON idc03"
    status: done
    note: "Ansible controller is tony-dell and consumes committed manifests (post-merge only); no ansible on idc03. Used sanctioned fallback --install --ids on idc03: 4 units written, identity verified, timers enabled. Converge will no-op post-merge (byte-identical)."
  - item: "DONE WHEN: entries merged to chaba master"
    status: partial
    note: "Committed on dispatch branch; merge to master happens at dispatch close-out (no push per dispatch rules)."
  - item: "DONE WHEN: systemd/generated/idc03/{ada-memory-digest,ada-memory-search-ledger}.{service,timer} committed"
    status: done
    note: "All 4 files in 26dc91494c4"
  - item: "DONE WHEN: scripts/ops/jobs-render-drift.py clean for idc03"
    status: done
    note: "--hosts idc03: 0 fail 0 warn (repo + host lanes)"
  - item: "DONE WHEN: both timers active on idc03 (digest skipped-runs pre-deploy expected, not failures)"
    status: done
    note: "Both enabled+active with next elapses; deploy already landed so no skipped runs — digest ran rc=0 today 05:50 under the hand unit, next fire Wed 05:54 under rendered unit"

lessons:
  - "Job-card specs written before a live-bug fix can silently drop required env — always diff the spec entry against the installed hand unit before rendering; the ada-voice canonical unit (scripts/ada-memory-digest.service) is the reference."
  - "render-jobs-catalog.py must be re-run after ANY ssot.jobs.yml edit — jobs-render-drift's jobs-catalog lane FAILs on the stale committed docs/ssot/generated/jobs.<host>.yml even when units are clean."
  - "jobs-render-drift host lane emits findings only on FAIL/WARN — a silent host means byte-identical + armed; use --json to see the OK-level repo findings."
  - "On idc03 the ansible converge path is unavailable (controller=tony-dell, no ansible binary here, playbook reads committed manifests) — render-jobs.py --host idc03 --ids <csv> --install run locally is the correct install; post-merge converge no-ops on identical bytes."
  - "dispatch-guard blocks any command containing the literal 'ansible-playbook' unless '--check' is present — even --version probes."
