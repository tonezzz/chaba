# Dispatch outcome — mddb-ops RSS regrowth write-path analysis + GOMEMLIMIT revert

Card: `mddb-ops-rss-growth-write-path` (ref MEM-3741, parent OPS-3039 / restart-cadence-evidence-2026-12)
Date: 2026-12-31. Host: mn01. Mode: unattended dispatch — no push, no deploy.

## What was found

Per-cycle regrowth (memory.current ~500-800MB -> 1536MB MemoryHigh ceiling each 6h cycle) decomposes into:

- **anon ~400MB -> ~832-960MB** — Go runtime arena at GOGC=150 equilibrium. Live `/metrics` on :11026 (~2.1h into the 22:30 cycle) caught the sawtooth: `heap_inuse` 325->655MB in 40s under ~8MB/s ingest-churn alloc bursts; `sys` stable at 916MiB — i.e. ~300-600MB is freed-but-unreturned spans (scavenger debt). `go_goroutines` flat ~20 — no leak.
- **file ~100MB -> ~728MB** — bbolt mmap page cache (idxmeta 1.5M host-logs entries, docs/rev/freelist/meta pages on the now-17.5GB DB). Reclaimable clean pages — this is why the service never wedges; the kernel lets cache fill whatever anon leaves under `memory.high`.
- **kernel ~50MB** constant.

**Top contributor named: hypothesis (d) — Go runtime heap retention under a mis-set GOMEMLIMIT.** `GOMEMLIMIT=4096MiB` sits ~2.7x ABOVE the cgroup `MemoryHigh=1536M` (`60-idc03-memory.conf` via `ansible/playbooks/idc03-memory-guard.yml`). This is the identical inversion that wedged mddb-ops ~19h into memcg reclaim on 2026-12-12 — fixed then to 1300MiB (commit `661311c9f98`). The 12-28 bump to 4096MiB (`ec803f77c8c`, PR #469) rested on a stale "cgroup ~16.7GB" premise and targeted the ~2.6 docs/s delete-path collapse — which `mddb:2.19.16-deletebatch` then fixed at source (~2800 docs/s bench 12-29), resolving the comment's own revisit condition toward revert. The leader quadlet documents the intended invariant (GOMEMLIMIT 2800MiB < MemoryHigh 3800M).

Hypothesis rulings (full detail in the analysis doc):
- **(a) IN (partial)** — file=728MB IS the bbolt mmap working set on the delete-churned 17.5GB file (largest raw delta); `metaIndexCount`/idxmeta is file-side. RSS-side share: `FreelistMapType` holds the freelist as an in-heap Go map growing with file bloat (est. tens-to-~200MB, multi-day drift). Shares MEM-3288's churn root cause; durable fix stays file-side.
- **(b) IN as workload driver** — ~88k docs/day ingest + 30s TTL reaper (`main.go:536`) + delete churn produces the alloc bursts and write-tx rate that keep heap arena and page cache expanded. Sets the slope; not a defect.
- **(c) OUT** — `mddb_embedding_provider_configured=0` verified live; `MDDB_EMBEDDING_AUTODETECT=0` pinned 12-30 11:38 after the 04:32 WARN bursts (pre-pin autodetect drain). Queue bounded; inert now.
- **(d) IN** — the actionable defect, landed below.

## What changed (commit `78bb4c80865` on the dispatch branch)

- `stacks/idc03/mddb-ops/mddb-ops.container`: `GOMEMLIMIT` 4096MiB -> **1300MiB** (the proven 12-12 value), comment rewritten to record the GOMEMLIMIT < MemoryHigh invariant and the revert rationale. `GOGC=150` unchanged. Applies on next mddb-ops restart — the existing converge lane (`mddb-ops-maintenance.yml` untagged tasks / quadlet converge) deploys the file; the 6h cadence bounds time-to-live at <=6h regardless.
- `docs/ssot/jobs/mddb/2026-12-31-mddb-ops-rss-growth-analysis.yml`: full analysis, live evidence, per-hypothesis rulings, regrowth model, verification path.

Honest expectation: steady-state `memory.current` will still ride ~MemoryHigh — page cache refills whatever anon frees (that is `memory.high` working as designed). The change caps anon during transient alloc bursts (prune-old-docs `/v1/export` of ~300k host-logs docs, stats walks) so clean cache always has reclaim room — wedge margin + should trim the 26/2050 over-high excursion samples. After-evidence accrues via the existing `mddb-memory-sampler` series post-deploy; no new instrumentation needed.

## How to verify

1. After merge + converge/restart: `curl http://100.102.134.91:11026/metrics | grep go_memstats` — confirm env took effect on next burst window; `go_memstats_sys_bytes` should stay capped ~<=1.3GiB-equivalent during exports.
2. `~/var/chaba/reports/mddb-memory-series.jsonl` on idc03 — compare over-high sample count vs the 26/2050 baseline over the following week.
3. Confirm live quadlet: `grep GOMEMLIMIT ~/.config/containers/systemd/mddb-ops.container` on idc03 = 1300MiB.

spec_coverage:
  - item: "written analysis of what drives the per-cycle regrowth (top contributor named)"
    status: done
    note: "docs/ssot/jobs/mddb/2026-12-31-mddb-ops-rss-growth-analysis.yml — regrowth model + top contributor = Go heap retention under inverted GOMEMLIMIT (d)"
  - item: "landed mitigation (config/code change with before/after sampler evidence) OR decision record ruling each hypothesis in/out"
    status: done
    note: "both: GOMEMLIMIT 4096->1300MiB committed (deploys via existing converge/6h restart); decision record rules (a) in-partial, (b) in-as-driver, (c) out, (d) in. Before-evidence = live /metrics + 12-30 memory.stat; after-evidence pending deploy — accrues via existing mddb-memory-sampler, verification path documented"
  - item: "investigate hypothesis space (a)-(d), do not assume"
    status: done
    note: "live /metrics sampling, mddb-fork source read (bbolt opts, TTL 30s, embedding dropJob, bounded caches), config git history, ansible drop-in values"

lessons:
  - GOMEMLIMIT must stay BELOW the cgroup MemoryHigh — the leader quadlet documents it (2800<3800); ops repeated the identical 12-12 wedge when a stale "16.7GB cgroup" comment justified 4096MiB. Check `systemctl show <unit> -p MemoryHigh` before trusting quadlet comments.
  - mddb `/metrics` exposes go_memstats_alloc/sys/heap_inuse + go_goroutines — no ssh needed for Go heap forensics; sampling 3x20s catches the GC sawtooth (heap_inuse doubled 325->655MB in 40s).
  - go_memstats_sys_bytes >> heap_inuse_bytes is normal scavenger debt, not a leak — judge live set by alloc/heap_inuse and goroutine count, not sys.
  - memory.current riding exactly at MemoryHigh is expected cgroup behavior (page cache fills spare room) — the wedge risk lives in the anon component, not the total.
  - container-quadlet-converge is digest-only for mddb-ops; the real deploy lane is mddb-ops-maintenance.yml's untagged converge tasks via scheduled ansible-converge-check — quadlet edits land on next maintenance run or natural restart.
