# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch after Tony's unblock answer)

## What was done

Re-ran the ORIGINAL spec-gap card's two uncovered items ~6.5h after the
last recheck, now that Tony answered the unblock request (08:45: "Both
in parallel — dispatch MEM-2768 on tony-dell AND pick a capacity
option"). Trail doc:
`docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0955.yml`.

1. **Spec item (3) — still done, materially advanced.** The "consider
   backpressure/429" decision (merged in dispatch 003212) has since
   been IMPLEMENTED: MEM-2768 dispatch (084716, tony-omen) landed
   `feat/write-admission-backpressure @38e1a9d0` in mddb-fork — bounded
   write admission → fast 503+Retry-After (`MDDB_WRITE_MAX_INFLIGHT=16`,
   `MDDB_WRITE_ADMISSION_WAIT=5s`) across all write txs + durable embed
   spill (`MDDB_EMBED_SPILL_FILE`). **This dispatch built the image and
   staged it on the target host**: `localhost/mddb:2.19.14-writegate`
   (`007952d3b3ad`) built on tony-dell from a clean worktree
   (`~/CascadeProjects/mddb-fork-wt-writegate`), verified
   (`--version` → mddbd 2.19.14; feature env strings present in
   binary), and `podman save | ssh idc03 podman load` — the image sits
   on idc03 inert; the quadlet still pins `2.19.14-embedstorm`.

2. **Verify bar — re-measured, still FAIL on all 3 axes (worse).**
   `scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"`
   at ~09:52 ICT: 718 canary probes, 481 FAIL (67%), all-probe p95=10.0s
   floor; queue max=452 with 99 samples ≥100; 12 watchdog restarts + 16
   service starts; 22,881 write-timeout warnings. The wedge is now the
   longest continuous episode: `last_ok_at=01:53` (~8h),
   `consecutive_failures=238`, restart cap 6/6 exhausted at 01:49. A
   restart DID occur at 08:31 but never recovered — post-restart vector
   rebuild (~4m13s) + stats walk + the 8h write-backlog catch-up storm
   kept every probe failing. Every idc03 job wrapper is logging
   `mddb_error=TimeoutError` — fleet telemetry dark ~8h.

3. **Unblock path status after Tony's "both in parallel" answer:**
   - MEM-2768 fork work: code done → **image built + staged on idc03
     this dispatch**. Only the prod deploy (quadlet repin + restart)
     remains — raised board request
     `mddb-cms-11027-has-been-write-wedged-8h-8b4baa` recommending
     deploy-now (there is no "healthy window" to wait for; the wedge
     IS the incident; rollback = repin embedstorm).
   - Capacity option: `job-runs-growth-policy` landed 03:25
     (retention 30d→21d + skipEmbeddings on ledger writes) — reduces
     future growth/per-write cost but does not shrink the 57GB bbolt.
     The mass-capacity question (553k job-runs docs on 4 cores) remains
     open — backpressure bounds the symptom.
   - Quantization rollout (MEM-2768 item 3): tool + runbook delivered;
     approval request still open on
     `mddb-fork-cms-write-path-backpressure-spec-gap` — orthogonal
     restart-cost optimization, can follow the writegate deploy.

## Key findings (new this dispatch)

- **Restart alone cannot recover this wedge.** The 08:31 restart
  proved it: even a fresh boot drowns in the accumulated write backlog
  (every job on the host retries for hours) + 4min vector rebuild +
  stats walk. Each wedged hour makes the next restart worse — this is
  exactly what write-admission backpressure fixes (503s shed load
  instead of 30-min handler pileups).
- **The writegate image build is a 3-command recipe** now proven:
  `git worktree add` → `CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build`
  in `services/mddbd` → `podman build -f Dockerfile.release
  --build-arg TARGETARCH=amd64` → `podman save | ssh <host> podman
  load`. Dockerfile.release just COPYs the prebuilt binary into alpine.
- **MEM-2768 branch is local-only on tony-dell** — never pushed to the
  `fork` (github tonezzz/mddb) remote. The built image preserves the
  code, but pushing `feat/write-admission-backpressure` to fork origin
  is recommended so the work isn't hostage to one checkout.
- Deploy instructions for the approved path are in the trail doc
  (`deploy_ready_instructions`) — image already on idc03, rollback
  image retained.

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"` → VERDICT: FAIL, exit 1 (reproduces all numbers).
- `ssh idc03 'podman images | grep writegate'` → `localhost/mddb:2.19.14-writegate 007952d3b3ad` present, inert.
- `ssh tony-dell 'podman images | grep writegate'` → same image ID (build host).
- Trail doc: `docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0955.yml`.
- Card comms: status + deploy request `mddb-cms-11027-has-been-write-wedged-8h-8b4baa` on this card.

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "Considered + decided (docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml, merged earlier) AND implemented since: MEM-2768 fork branch feat/write-admission-backpressure @38e1a9d0 (write-admission 503+Retry-After + durable embed spill); this dispatch built localhost/mddb:2.19.14-writegate and staged it on idc03 — deploy pending approval request mddb-cms-11027-has-been-write-wedged-8h-8b4baa. Spec verb 'consider' satisfied; rollout tracked on MEM-2768 chain."
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "FAIL on all 3 axes measured 09:52 ICT via scripts/mddb/verify-add-bar.py: canary p95=10.0s floor (481/718 probes failed, 67%), queue max=452 (99 samples >=100), 12 watchdog restarts/24h + cap 6/6 exhausted, last_ok 01:53 = ~8h continuous wedge. Blocked on deploy approval (request raised) + required clean 24h window post-deploy; see trail doc docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0955.yml."

lessons:
  - A wedged mddb-cms gets WORSE every hour: the write backlog grows while handlers pile up, so each restart faces a bigger catch-up storm — the 08:31 restart never recovered. Deploying backpressure DURING the wedge is the fix, not a reason to wait for health.
  - mddb-fork image build is cheap and proven: git worktree + `CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build` in services/mddbd + `podman build -f Dockerfile.release --build-arg TARGETARCH=amd64` (binary COPY into alpine) + `podman save | ssh podman load` — ~3min total, no registry needed.
  - MEM-2768's branch existed ONLY as a local branch on tony-dell (never pushed to fork/github remote) — local-only branches are one checkout-deletion from lost; the built image was the only durable artifact until now.
  - `journalctl --user -u mddb-cms.service --since "30 min ago"` can show "-- No entries --" during deep wedge (handlers still in flight, nothing finished to log) — check a wider window before concluding the unit is silent/dead.
  - When a spec-gap verify item is blocked on a prod deploy, the highest-value dispatch output is staging the artifact + raising the approval request with deploy-ready instructions — not another measurement.
