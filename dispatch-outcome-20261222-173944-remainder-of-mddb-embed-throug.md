# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 173944, mn01)

## Summary

Fifth re-dispatch of the 2-item spec-gap remainder; this run re-measured
the clean window, stress-checked the one remaining risk axis (embed
queue depth), and verified the armed auto-remeasure payload end-to-end
so tomorrow's verdict cannot be lost to a plumbing bug.

**Item (3) — done, reconfirmed live** (~17:42 +07): `/v1/health` on
`2.19.14-vectorskip` shows `writeAdmission{inflight:0, limit:16,
refused:0}`; zero write-timeout warnings and zero watchdog restarts
since the 12:18 wedge-restart; watchdog state healthy
(consecutive_failures=0, last_ok 17:41).

**Verify item — partial, all axes green at ~5.4h/24h.** Window
2026-12-22 12:20→17:42 +07 via `verify-add-bar.py --host idc03 --since
"2026-12-22 12:20"`: 161 canary probes (160 ok / 1 fail — the same
12:18 wedge-episode boundary probe), all-probe p95=0.0s, queue depth
p50=2/p95=62/max=76 (0 violations ≥100), 0 watchdog restarts, 0 cms
starts. Cannot honestly declare the 24h bar before ~12:20 2026-12-23.

**Timer payload verified end-to-end** (new this run): transient timer
`mddb-embed-verify-24h.timer` still armed on idc03 for **2026-12-23
13:00:00 +07**; deployed `~/.local/bin/mddb-embed-verify-24h-post.py`
is byte-identical (md5 105ef04e…) to the merged
`scripts/mddb/verify-add-bar-post.py`; no stale `verify-add-bar.py`
shadow in `~/.local/bin` — `find_bar()` resolves the exec-checkout copy
(md5 3436338a…, matches repo); `--dry-run` on idc03 produced a
well-formed verdict comment (its FAIL is correct — "24 hours ago" from
now still contains the 12:18 wedge; at fire time the window is
2026-12-22 13:00→2026-12-23 13:00, fully post-remediation).

**Queue-depth risk quantified:** the only axis with headroom risk.
Depth is bursty, not monotonic — spikes to 47–76 during ~15:43–16:21
and ~17:15–17:35 +07, draining to ~0 in ~20–40min. Driver: embed-pool-
shim all-upstream timeouts → mddb-cms 504 "no upstream answered in
time" → embed requeue churn (22 failures since 12:20, mostly
ada-cms-pages). Live depth 15 at 17:41. Margin to the <100 bar is
~24%. No mddb-cms restart/env change is safe before the bar closes
(any restart fails in-window probes and resets the clock); shim-side
retuning is a traffic-policy call left to the capacity cards.
Correlated symptom noted: `embed-lane-news.service` failed 16:43 on
embed timeouts (separate nomic lane/store — does not touch this bar).

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-22 17:42 +07: /v1/health writeAdmission{inflight:0,limit:16,refused:0} on 2.19.14-vectorskip; decision+impl+deploy trail docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "window 2026-12-22 12:20->17:42 +07 measured PASS (161 probes, all-p95=0.0s, queue max=76, 0 watchdog restarts) but only ~5.4h of required 24h elapsed — earliest honest close ~12:20 2026-12-23. Auto-remeasure armed + payload verified end-to-end: mddb-embed-verify-24h.timer on idc03 fires 2026-12-23 13:00 +07, posts verdict + re-queues card. Trail: docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck-5.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck-5.yml`
  — this dispatch's measurement + timer-payload verification + queue-
  depth risk assessment (new)
- `dispatch-outcome-20261222-173944-remainder-of-mddb-embed-throug.md`
  — this doc

No code changes — item (3) is deployed, the verify item is time-gated,
and the armed timer already carries the corrected poster.

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  → NEXT 2026-12-23 13:00:00 +07.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-22 12:20"`
  → reprints the partial-window PASS above.
- `ssh idc03 'python3 ~/.local/bin/mddb-embed-verify-24h-post.py --dry-run'`
  → well-formed comment (FAIL expected until the window slides past
  the 12:18 wedge).
- After the timer fires: card comms carries `[verify-bar]
  auto-remeasure` with VERDICT=PASS|FAIL, then the card is auto
  re-queued for the declare-done dispatch.

lessons:
- "verify-add-bar-post.py --dry-run is a safe end-to-end check of the armed timer payload — run it before the fire time; a FAIL verdict in dry-run just means '24 hours ago' still contains a known-bad period, not that the payload is broken."
- "mddb-cms binds MDDB_ADDR=100.102.134.91:11027 (tailnet IP), not 127.0.0.1 — curl to localhost:11027 returns empty; same for embed-pool-shim :11436."
- "embed queue depth is bursty not monotonic: spikes to ~76 track embed-pool-shim all-upstream 16s timeouts (504 -> requeue churn), drain in ~20-40min. The <100 verify axis has ~24% headroom — a mass-write burst inside tomorrow's window is the residual FAIL risk."
- "embed-lane-news.service (nomic lane, separate store) fails on the same upstream saturation — a symptom, not a cause; it does not touch the mddb-cms verify bar."
- "systemctl --user cat merges base unit + drop-ins — embed-pool-shim's effective config is the LAST Environment= block (UPSTREAMS=100.75.102.88 only, 5 deferred, TIMEOUT_S=16); don't read the first block as live config."
