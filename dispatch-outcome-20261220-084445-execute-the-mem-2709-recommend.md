# Dispatch outcome — mddb-embed-11028-retire-execution (2026-12-20)

Executed the MEM-2709 RETIRE verdict end-to-end across idc02, idc03 and
tony-omen. Commit `1cb0dab2db6` on `dispatch/20261220-084445-execute-the-mem-2709-recommend`.
Full job trail: `docs/ssot/jobs/mddb/2026-12-20-mddb-embed-11028-retire.yml`.

## What changed

**Live (idc02):**
- `mddb-embed.service` stopped at 08:48:31 (clean SIGTERM shutdown) and
  **masked** — the quadlet-generated unit has no `[Install]` so `disable`
  is a no-op; mask is the durable off switch until rollback.
- `embed-lane-banks.timer` stopped+disabled; its last run finished rc=0 at
  08:48:30 just before the stop. Rendered units
  (`embed-lane-banks.{service,timer,service.d}`) moved to
  `~/.config/systemd/user/_retired-20261220/` so jobs-render-drift sees no
  orphans after `enabled:false`.
- DB cold copy: `~/.config/containers/mddb-embed/data` (mddb.db 20.6G +
  `mddb.db.ann`) moved to `~/backups/mddb-embed-11028-retired-20261220/`
  with a `RESTORE.md`. **Required `podman unshare`** — the files are owned
  by container subuid 100999; plain `mv` fails EACCES and even `du`/read
  is denied. Keep until ~2026-12-27, then delete (card MEM-2835 filed).
  fleet-restic ships `$HOME` nightly → automatic off-host replica.
- `~/mddb-backup.sh` `INSTANCES` default dropped `mddb-embed:11028`
  (dead plane would have failed the nightly leg); repo copy
  `stacks/idc02/mddb-backup/mddb-backup.sh` patched identically.

**Live (envs, all verified in `/proc/<pid>/environ` post-restart):**
- `ADA_BGE_SHADOW_ENABLED=1→0` in 5 env files:
  - idc03 `~/.config/secrets/ada-dev.env`, `ada-ha-tony.env`,
    `tony-ha/backend.env` → restarted `ada-dev`, `ada-ha-tony`
    (0 active sessions at restart), `ada-line-relay`, `ada-tg-relay`.
  - idc02 `~/.config/secrets/ada-lab.env` → restarted `ada-lab.service`.
  - tony-omen `~/.config/secrets/ada-dev.env` → restarted `ada-dev.service`.
  Timer/oneshot consumers (scenario-*, retention, distill, spend-ledger)
  pick up the new env on next run — no restart needed.

**Repo (commit 1cb0dab2db6):**
- `ssot.jobs.yml`: `embed-lane-banks` `enabled:false` + RETIRED comment;
  idc02 `mddb-backup` note records the dropped embed leg.
- `systemd/generated/idc02/embed-lane-banks.{service,timer}` deleted
  (render-jobs.py never deletes stale output).
- `ssot.audit.hosts.yml`: `mddb-embed.service` expected_state
  active→inactive + retired note; embed-lane-banks census line → removal
  comment.
- `stacks/idc02/mddb-embed/mddb-embed.container`: RETIRED header.
- `stacks/idc03/mddb/mddb.container`: reconciled — the commented
  `MDDB_EMBEDDING_*` block now documents that embeddings are NOT off;
  provider config is **persisted in mddb.db** (verified
  `/v1/stats` → `indexing.provider="bge-m3"`) and env absence does not
  disable embeddings, so next redeploy keeps current behavior.
- `scripts/devnest/mddb_probe.py`: `embed` bank removed from `BANKS`.
- `scripts/data-asset-catalog-db.py`: `mddb-embed-replica` plane marked
  `retired` (emits `status=retired`, skips probe).
- KB plane maps: `mddb-ops-split.md`, `data-assets-db-catalog.md`,
  `ssot-mddb-integration-assessment.md`, `bge-memory-search-shadow.md`
  (DISABLED banner).
- Drive-by: renamed `docs/ssot/jobs/ops/2026-12-20-opencode-lane-con01-s0-s1.yml`
  → `.md` — it was a markdown doc with a `.yml` suffix and the ONLY
  ssot-validate error fleet-wide.

## Verification evidence

- `curl http://100.123.163.11:11028/health` → connection refused (down).
- `POST :11023/v1/vector-search` on `ada-ha-bank-devin-tony` → scored
  results (memory_search dense leg healthy).
- `GET :11436/health` (embed-pool-shim) → `ok:true`, omen upstream
  36,976 wins, defer tier alive.
- `GET :11023/v1/stats` → `indexing.provider="bge-m3"`, queue active.
- `systemctl --user is-active/is-enabled`: mddb-embed inactive+masked,
  embed-lane-banks.timer disabled.
- Journals since restart: ada-{ha-tony,dev,line-relay,tg-relay} on idc03
  and ada-lab on idc02 — zero shadow/error lines; mddb container INFO-only.
- `node scripts/ssot-validate-all.mjs`: 9942/9943 valid, 0 errors from
  this card (the .yml→.md rename cleared the only failure).

## Consumer audit (:11028)

Only consumers were: embed-lane-banks job (retired), ADA_BGE_SHADOW_*
(fail-soft shadow, now disabled), `mddb-backup.sh` leg (dropped),
manual shadow/eval scripts (`embed-lane.py banks`, `mddb-embed-backfill.py`,
`bge-*.py`, `webgpu-bge-compat.mjs` — left as manual tools),
`mddb_probe.py` bank entry + `data-asset-catalog-db.py` plane entry
(marked retired). No production consumer.

## Follow-ups filed

- OPS-2834: two PRE-EXISTING stale podman healthcheck timers on idc02
  (`765f9d99…`, `f9c2bf83…`) failing every few seconds for days —
  unrelated noise found in the journal sweep.
- MEM-2835: delete the cold copy after 2026-12-27 if no rollback.
- Untouched per report: prod rerank-adoption decision (needs judged
  fixture rebuild) — separate card.

spec_coverage:
  - item: "(1) idc02: stop+disable mddb-embed.service AND embed-lane-banks.timer; verify nothing else consumes :11028"
    status: done
    note: "Both stopped; timer disabled, service masked (no [Install] — disable is no-op on generated units). Consumer audit in job doc + outcome: only shadow envs, backup leg, manual scripts."
  - item: "(2) Keep DB files ~7 days — move to declared cold tier or tar to backup, do NOT delete"
    status: done
    note: "Moved (not deleted) to idc02:~/backups/mddb-embed-11028-retired-20261220/ via podman unshare; RESTORE.md inside; deletion card MEM-2835 filed for ~2026-12-27."
  - item: "(3) Disable ADA_BGE_SHADOW_* envs in ada-voice backends"
    status: done
    note: "ENABLED=0 in all 5 live env files across idc02/idc03/tony-omen; 6 consuming services restarted; verified in /proc environ."
  - item: "(4) SSOT cleanup: mark plane retired + remove/mark embed-lane-banks in ssot.jobs.yml; run ssot-validate"
    status: done
    note: "enabled:false + audit.hosts expected_state=inactive + census removal + generated units deleted + KB maps; ssot-validate-all 0 errors from this card."
  - item: "(5) Reconcile stacks/idc03/mddb/mddb.container commented MDDB_EMBEDDING_* envs vs persisted provider config"
    status: done
    note: "Comment block rewritten: embeddings NOT off — persisted mddb.db provider config (bge-m3 via :11436) drives behavior; envs documented as fresh-dir fallback."
  - item: "(6) VERIFY consumer-side: memory_search spot-check, :11436 health, no new error logs"
    status: done
    note: ":11023 vector-search returned scored hits; shim ok:true upstreams alive; journals clean post-restart (idc02 noise is pre-existing stale healthcheck timers, carded OPS-2834)."
  - item: "DONE WHEN: services stopped+disabled, envs cleaned, SSOT updated, 7-day rollback path documented in card comms, verification evidence posted"
    status: done
    note: "All posted to card comms; rollback path in RESTORE.md + job doc + this outcome."
  - item: "ROLLBACK: re-enable units + restore envs — DB files retained"
    status: done
    note: "Nothing deleted; RESTORE.md gives the full re-arm sequence; cold copy + last nightly mddb-embed-*.db.gz both retained."

lessons:
  - "Generated quadlet units with no [Install] section cannot be `disable`d — `systemctl --user mask` is the durable off switch (is-enabled reports 'generated')."
  - "Rootless-podman data dirs owned by subuid 100999: plain-user `mv` across directories fails EACCES even though same-fs rename within the parent works — use `podman unshare mv` (also required to read/delete the files at all)."
  - "ssot.jobs.yml `enabled:false` renders no units, but render-jobs.py never deletes stale files — systemd/generated/<host>/<id>.{service,timer} must be `git rm`'d by hand or jobs-render-drift FAILs on orphans."
  - "mddb embedding provider config is PERSISTED in mddb.db — commenting out MDDB_EMBEDDING_* envs does NOT disable embeddings (verified :11023 provider=bge-m3 after the 12-07 'embeddings OFF' change)."
  - "Env-file edits need a service restart to take effect; oneshot/timer jobs pick them up on next run for free. Check /proc/<pid>/environ to prove the live value."
