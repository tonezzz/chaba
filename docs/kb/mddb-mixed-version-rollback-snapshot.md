# mddb mixed-version rollback → full-snapshot resync (MEM-1884 / MEM-1922)

Short caveat for any mddb rollback or version-mixing between the fork line
(`2.18.10-merge`) and upstream-merge (`2.19.14-merge`). Learned during the
fleet rollout, card `mddb-21914-fleet-rollout` stage 4 (2026-12-06).

## The caveat

The two lines persist replication position in **incompatible formats**:

- `2.18.10-merge` = fork patch "follower last-applied-LSN persist" (custom marker).
- `2.19.14-merge` = upstream GO-050 replmeta (binlog `.meta` sidecar + LSN recorded
  in the apply tx). The fork patch was dropped — upstream covers it.

A `2.18.10-merge` binary cannot read a `2.19.14` replmeta marker, so the follower
reports `fromLSN=0`. The leader then refuses tail replication and forces a
**full snapshot resync**.

Observed cost (stage 4, con01 follower ← idc03 leader): **~13G snapshot over
tailscale** — transfer time is the dominant cost (hours on a slow follower disk),
plus catch-up apply after the snapshot lands.

## When it bites

- Rolling **any replication participant** back to `2.18.10-merge` while another
  stays on `2.19.14` (leader or follower — either direction leaves one side on
  the unreadable marker format).
- **Marker loss/corruption** on a `2.19.14` follower's data dir — same
  `fromLSN=0` path even with no version change.
- `2.19.14` replmeta markers **do not downgrade**: once a bank has run 2.19.x,
  its on-disk replication state is upstream-format only.

While the whole fleet stays on one version this is moot — it only matters the
moment versions mix or a marker is lost.

## Guidance

- Rollback is per-bank (`Image=` repin + `daemon-reload` + restart), but for
  **replication banks** prefer rolling the whole replication set together, or
  accept one full snapshot per mixed-version follower.
- Unclean leader stop has the same effect (every follower re-snapshots) — always
  clean `systemctl --user stop` on the leader.
- Upgrade order stays followers-first-then-leader; a mixed-version window is
  tolerable on the wire (2.19.14 follower tolerates the legacy heartbeat shape,
  commit 96e9c9f3) but NOT for the persisted LSN marker.
- If a resync is unavoidable, it is safe but slow — budget tailscale transfer
  time for the leader DB size (~13G at rollout time) and verify
  `/v1/replication/status` shows `healthy:true`, `lag_ms` ~0 afterwards.

Refs: `docs/reports/2026-12-06-mddb-2.19.14-upgrade-eval.md`,
`docs/reports/2026-12-06-mddb-2.19.14-fleet-rollout.md`,
`docs/kb/mddb-backup-binlog-2026-10-03.md` (binlog/LSN background).
