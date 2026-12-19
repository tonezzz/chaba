# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap-spec-gap-spec-gap (remainder)

## What was done

Re-measured the single uncovered spec item — the parent verify bar —
against live idc03 mddb-cms :11027 at ~03:05 ICT, this time from the
wedge-watchdog's own ~2min probe stream (649 canary + 596 queue samples
in the trailing 24h) instead of spot checks. Result: **FAIL on all 3
axes** — worse than the 02:28 recheck. Trail doc:
`docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0303.yml`.

Also delivered `scripts/mddb/verify-add-bar.py` — a one-command verifier
that reproduces this entire measurement (canary p95, sustained queue
depth, watchdog restart count) over ssh with exit 0/1/2, so the
eventual post-unblock check and any future wedge recheck are
single-command instead of hand-rolled journalctl archaeology.

## Verify-bar measurement (2026-12-20 03:05 +07, trailing 24h)

| axis | bar | measured | verdict |
|---|---|---|---|
| /v1/add p95 | < 5s sustained 24h | all-probe canary p95 = 10.0s (censored floor); 279/650 probes FAILed at 10s bound (42.9%); even ok-only p95 = 7.8s; 19,265 write-timeout warnings, handlers at 43–52min elapsed now | FAIL |
| queue depth | < 100 sustained | 596 samples: p50=0, p95=246, max=452; 82 samples ≥100 (13.8%); live 148/4000 | FAIL |
| watchdog restarts | 0 in 24h | 12 watchdog-issued restarts, 14 service starts; daily cap 6/6 exhausted (00:02→01:49); canary failing ~70min post-restart; restart currently deferred (mddb-backup active) | FAIL |

Host state: load ~10.4 on 4 cores, mddbd 181% CPU — saturation
unchanged. Blockers unchanged: unblock request
`verify-bar-p95-5s-queue-100-zero-watchdo-b616cf` on
`mddb-embed-throughput-idc03-spec-gap` still open; MEM-2768 still
backlog. Earliest meaningful re-check is ~24h after the unblock path
lands.

## Process note — spec-gap chain self-terminates

This is the 3rd spec-gap generation for the same verify item. Reading
`scripts/board/merge-sweep.py`: `_maybe_card_spec_gap` fires on ANY hold
(including open requests) and names the child `<cid>-spec-gap`[:60].
Once a cid reaches 60 chars its own "-spec-gap" child truncates back to
the same id → board-api "already exists" → `spec_cov_carded` stamped →
no further card. This card is 56 chars, so exactly ONE more remainder
dispatch will fire (gen-4 id ends "-spe"), then the chain stalls in
review until the verify passes or Tony intervenes. Noted in the trail
doc so the next dispatch doesn't re-derive it.

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"` → VERDICT: FAIL, exit 1 (reproduces all numbers above)
- Trail doc: `docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0303.yml`
- Live: `ssh idc03 'cat ~/.local/state/mddb-cms-wedge-watchdog/state.json'`; `journalctl --user -u mddb-cms-wedge-watchdog.service --since "24 hours ago"` on idc03

spec_coverage:
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "FAIL on all 3 axes measured 03:05 ICT via new scripts/mddb/verify-add-bar.py + watchdog probe stream: canary p95=10s (279/650 probes failed), queue max=452 with 82 samples >=100, 12 watchdog restarts/24h. Blocked on open unblock request + MEM-2768 backlog; see trail doc docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0303.yml."

lessons:
  - The wedge-watchdog's own journal IS the verify dataset: `journalctl --user -u mddb-cms-wedge-watchdog.service` carries per-2min canary latency ("v1/add -> ok http=200 1.4s" / "-> FAIL") and queue depth — no need to probe live for a 24h p95.
  - Canary FAIL lines are censored latencies (10s curl bound) but handlers run far longer (43-52min observed) — treat fail=10.0s as a floor; all-probe p95 >= 5s is a definite fail.
  - ssh arg quoting: `" ".join(cmd)` silently drops quotes around `--since "24 hours ago"` — use `shlex.join` when wrapping remote commands in ssh.
  - merge-sweep's spec-gap auto-card truncates child ids at 60 chars; chains self-terminate by collision after ~4 generations — verify-gap cards can't loop forever, but each generation still burns a dispatch.
  - Verify-over-24h spec items re-dispatched during an active incident just re-measure the same wedge — the durable deliverable is the verifier script + trail doc, not another spot check.
