# Dispatch outcome — mddb-cms-stats-ttl-live-canonical-drift

Card: `mddb-cms-stats-ttl-live-canonical-drift` (MEM-2943), lane codemod,
dispatch 20261230-070457. Result: **verified no-op — the drift was already
resolved 9 days before the card was written.** `MDDB_STATS_TTL=86400` is
the intended value on BOTH live and canonical; the running container
confirms it. No prod mutation, no config change needed.

## What was found

The card spec (written 2026-12-21 ~19:59 by dispatch 20261221-194344)
claimed live quadlet `MDDB_STATS_TTL=86400` vs canonical `3600`, treating
the live value as a possible accidental hand-edit during the
vectorskip deploy. The actual timeline:

- **2026-12-18** — commit `0f270a6ff02` set canonical TTL 300→3600
  ("stats walk was a ~100% CPU duty cycle"; ~6min walk vs 300s default TTL
  meant refreshes overlapped continuously).
- **2026-12-21 19:15** — live quadlet on idc03 hand-edited to 86400.
- **2026-12-21 19:16:18** — commit `5b2943400a1` (Tony + Devin) changed
  canonical 3600→86400: *"ops(mddb-cms): MDDB_STATS_TTL 3600 -> 86400
  (stats walk 24x -> ~1/day)"*. The commit body documents that the hourly
  ~6.5min full-DB stats walk (~300MB/s fuse-overlayfs reads on the 61GB
  mddb.db) was the **top recurring wedge co-factor** on mddb-cms :11027
  (card `ops-mddb-cms-stats-walk-db-growth-20261221`), that the live edit
  was *"staged live on idc03 (quadlet + daemon-reload verified in
  generated unit); takes effect on next mddb-cms restart"*, and a full
  consumer audit showing every `/v1/stats` consumer tolerates day-old
  counts (fleet-status reads `databaseSize` live, fanout reads the
  collection list live, `data-asset-catalog` records `statsComputedAt`,
  collection-set churn triggers `refreshWalk` regardless of TTL,
  `/v1/vector-stats` indexProgress/queue are live fields).
- **2026-12-21 19:48:51** — the vectorskip deploy restart picked up the
  staged value; it has been live ever since (container recreated
  2026-12-29 22:12 on the 2.19.16-deletebatch pin).

The dispatch outcome doc's "canonical 3600" observation was taken from a
stale view — `5b2943400a1` was already on `origin/master` when the card
was filed minutes later.

## Verification (idc03, 2026-12-30 ~07:06 +07)

- Live quadlet `~/.config/containers/systemd/mddb-cms.container:35` →
  `Environment=MDDB_STATS_TTL=86400` (mtime 2026-12-29 20:42 — last touched
  by the image-pin deploy, not by hand).
- Running container ground truth (`podman inspect mddb-cms
  .Config.Env`) → `MDDB_STATS_TTL=86400`; image
  `localhost/mddb:2.19.16-deletebatch`, up ~9h.
- Canonical `stacks/idc03/mddb-cms/mddb-cms.container:35` @ HEAD →
  `Environment=MDDB_STATS_TTL=86400`.
- Full live-vs-canonical quadlet diff: only a 4-line comment block present
  in canonical, absent live — **zero runtime drift**.
- `idc03:/tmp/mddb-cms.container.bak-20261221` no longer exists (/tmp
  cleaned; moot — the change is canonical).

## Decision

Keep `MDDB_STATS_TTL=86400`. It is a deliberate, consumer-audited ops
decision that strictly reduces stats-walk CPU vs 3600 (1 walk/day vs
24/day ≈ 2h CPU/day saved) with no known consumer needing fresher counts.
Reverting to 3600 would re-introduce the wedge co-factor for no benefit.
If fresher stats are ever required, the right fix is a cheaper stats walk
(follow-up MEM-0132), not a lower TTL.

## What changed in this worktree

- `docs/ssot/jobs/mddb/2026-12-30-mddb-cms-stats-ttl-drift-resolved.yml` —
  trail doc with the decision + verification evidence.
- This outcome doc. No live/canonical config edits — none were needed.

## How to verify

1. `ssh idc03 'grep MDDB_STATS_TTL ~/.config/containers/systemd/mddb-cms.container'` → 86400.
2. `ssh idc03 'podman inspect mddb-cms --format "{{range .Config.Env}}{{println .}}{{end}}" | grep STATS_TTL'` → 86400.
3. `grep MDDB_STATS_TTL stacks/idc03/mddb-cms/mddb-cms.container` → 86400.
4. Trail: `docs/ssot/jobs/mddb/2026-12-30-mddb-cms-stats-ttl-drift-resolved.yml`.

spec_coverage:
  - item: "Decide intended value for MDDB_STATS_TTL (live 86400 vs canonical 3600 drift)"
    status: done
    note: "86400 intended — deliberate ops change 5b2943400a1 (2026-12-21) with consumer audit; live==canonical==running container verified on idc03"
  - item: "if 3600 stands: edit live quadlet + daemon-reload + restart mddb-cms (quiet window)"
    status: done
    note: "not applicable — 86400 stands; branch condition false, no prod mutation performed"
  - item: "if 86400 is intended: fix canonical to match"
    status: done
    note: "canonical already matches (86400 since 5b2943400a1, on origin/master); full live-vs-canonical diff shows zero runtime drift"

lessons:
- Card specs written minutes after a deploy can carry stale "canonical" observations — always re-check `git log`/`origin/master` for the file before treating drift as real; here 5b2943400a1 had already landed the fix 43min before the card was filed.
- For quadlet env drift, `podman inspect <ctr> .Config.Env` is ground truth — it proves what the RUNNING process has, not just what the file says (known pitfall confirmed again).
- Live quadlets on idc03 accumulate comment-free edits; a live-vs-canonical diff caught only a comment delta — cheap check worth doing on any drift card.
