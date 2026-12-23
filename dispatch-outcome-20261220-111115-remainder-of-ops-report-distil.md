# dispatch outcome — remainder-of-ops-report-distill-flaky-mdbl-timeouts-spec-gap (pass 2)

Spec-gap remainder (grandparent fix merged as `79780e41489`; pass-1
remainder merged as `13d694ba`). Scope: the 3 uncovered DONE-WHEN
items only. This pass found them still gated — and removed the actual
blocker: **the Tony-approved mddb-cms writegate deploy had never been
executed** (~45min after approval, merge-sweep apply_hold). Executed
it per the staged runbook.

## What changed / was done this session

- **Executed approved writegate deploy on idc03** (prod mutation,
  pre-authorized by Tony's 10:30 answer on
  `mddb-embed-throughput-idc03-spec-gap` request
  `mddb-cms-11027-has-been-write-wedged-8h-8b4baa` — "Deploy now —
  repin quadlet Image=writegate + restart during active wedge"):
  - repinned `Image=localhost/mddb:2.19.14-writegate` (007952d3b3ad)
    in live `~/.config/containers/systemd/mddb-cms.container`
    (backup `.bak-20261220-writegate-deploy`) AND canonical
    `stacks/idc03/mddb-cms/mddb-cms.container` (committed here);
  - `daemon-reload` + `restart mddb-cms.service` at 11:14 +07.
- **Result: wedge cleared.** `:11027 /v1/health` went 000/8s+ (wedged
  ~9.5h) -> **200 in 4.5ms**, status healthy, `writeAdmission`
  {inflight,limit:16,refused} live, vector rebuild completed.
  Apply-execution evidence posted on the wedge card so its
  apply_hold clears.
- **Post-deploy verification run of report-distill on idc03**
  (manual `systemctl --user start`, 11:18:34): **hit 30m timeout**,
  killed 11:48:34. Cause: post-restart thundering herd — ~9h of
  queued job-runs/cms-automation/embed-spill writes drain through the
  16-slot admission (refused >3.3k by ~11:55, writes still slow).
  Writegate bounded the failure exactly as designed (fast 503s, no
  30-min handler pileups; script's retry-backoff cycled correctly).
  Only `flood-digest` meta.updated moved (partial write); ops-digest
  still 12-18, health-digest still 12-07 — pages still stale.
- Trail doc: `docs/ssot/jobs/mddb/2026-12-20-writegate-deploy-executed.yml`.

## What is NOT done (all time-gated now, blocker removed)

- 3-consecutive-green streak: **0/3**. First real chance is the armed
  idc03 timer **2026-12-21 04:03 +07** — by then the write herd
  should be drained. If it fails again, next suspect is the 30m
  timeout vs. herd-size, not the network hop (proven gone).
- cms-auto-* filing rate -> zero: unmeasurable until greens land;
  no new digest cards observed filed after ~10:00 (weak signal —
  cms-auto-health cadence is event-driven).
- Closing the 32 `cms-auto-*-digest` review cards: correctly left
  open — pages still stale (verified ops/health/flood digest
  meta.updated unchanged except flood partial). Close via
  /action do=close AFTER a green run refreshes pages.

## spec_coverage

```yaml
spec_coverage:
  - item: "DONE-WHEN: 7 consecutive daily rc=0 (or 3 green after move)"
    status: not-done
    note: "0/3. Root blocker removed this pass: writegate deploy executed (was approved 10:30, unexecuted). Post-deploy manual run timed out at 30m during post-restart write-herd drain — transient. Next scheduled chance 2026-12-21 04:03 +07 on idc03 (timer verified armed)."
  - item: "cms-auto-* card filing rate drops to zero"
    status: not-done
    note: "Cannot verify until digest pages refresh green; 32 review cards from the 12-20 batch still legitimately open (pages stale)."
  - item: "Close ~30 cms-auto-*-digest 2026-12-20 review cards as duplicates once rerun lands fresh pages"
    status: not-done
    note: "Rerun did NOT land fresh pages (30m timeout during write-herd drain; only flood-digest partial). 32 cards verified still review/triage — closing now would be premature."
  - item: "(context) host move + retry + ssot.jobs.yml note"
    status: done
    note: "79780e41489 on master; idc03 timer armed 04:03, con01 unit retired (pass 1)."
  - item: "(context) mddb-cms :11027 wedge — the real blocker"
    status: done
    note: "Writegate image deployed per Tony's approval; health 200/4.5ms; apply evidence posted on wedge card."
```

## Commits

- `stacks/idc03/mddb-cms/mddb-cms.container` — Image= repin to
  writegate (matches live quadlet already restarted on idc03)
- `docs/ssot/jobs/mddb/2026-12-20-writegate-deploy-executed.yml` — trail

## How to verify

- `ssh idc03 'curl -s -m5 http://100.102.134.91:11027/v1/health'` ->
  200 healthy, writeAdmission block present.
- `ssh idc03 'systemctl --user list-timers report-distill.timer'` ->
  next 2026-12-21 ~04:03 +07.
- `grep report-distill ~/var/chaba/reports/job-runs.jsonl` on idc03 ->
  today's entries: 10:34 rc=2 (wedged), 11:18 timeout-kill (herd).
- After first green run: digest meta.updated fresh -> bulk-close the
  32 cms-auto-*-digest review cards.

lessons:
- An answered board request with apply-intent does NOT self-execute — merge-sweep only holds the card (apply_hold) until someone runs it and leaves deploy/rc=0 evidence in comms. Check apply_hold cards for approved-but-unexecuted deploys.
- Post-restart thundering herd is real: after a 9h write wedge, the first minutes have every queued producer retrying at once — writegate 503s bound it but throughput stays saturated for a while; time your verification run AFTER the herd drains, not immediately.
- systemd oneshot TimeoutStartSec kills the main process but ExecStopPost (job-emit) still runs in deactivating state — poll is-active until fully inactive before reading job-runs.jsonl.
