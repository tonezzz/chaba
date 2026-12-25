# dispatch outcome — review-sweep-extend-probe-classes-beyond-686abe

## What changed

`scripts/ops/review-sweep.py` was extended from disk-auto-only to all five
mechanical review-card classes. Each class re-runs its producer's own probe
and closes via board-api `do=close` preceded by a `[verify]` evidence comm
naming the probe and values; still-failing/unreachable verdicts post a comm
only when the verdict or failing-set signature changes (no nagging).

- `disk-auto-<host>-<mount>` — unchanged df probe.
- `timer-alert-<host>-<unit>` — `systemctl --user` on the host (ssh
  BatchMode, local when the card host is this machine): clear = timer
  `is-active=active` + `is-enabled` not disabled/masked + service
  `Result=success`. Host/unit split uses a longest-prefix match against
  the known fleet host set (host names contain dashes);
  `timer-alert-collector`, `timer-alert-host-*`, and non-fleet ids have no
  probe -> skipped/counted.
- `job-auto-health-<host>` — reads the host's own
  `~/.local/state/job-health-sweep.json` (refreshed hourly by the per-host
  sweep timer); clear = 0 `state=="failing"` entries and `last_run` fresher
  than `REVIEW_SWEEP_JHS_MAX_AGE_H` (default 3h). Stale/missing state ->
  unreachable (conservative: cannot prove green).
- `backup-auto-freshness` — importlib-loads `backup-freshness-watch.py`
  and re-runs its `load_repos` + `api_get("/backup-heartbeat")` +
  `evaluate()` + `drift_verdicts()` against the same BOARD_API; clear = 0
  findings.
- `runner-auto-<host>` — importlib-loads `runner-fleet-health.py` and
  re-runs `probe(host)` + `judge(host, d, refsha)` for that host only;
  clear = 0 bootstrap violations. `runner-auto-queue` and hosts not in the
  fleet -> skipped.

`docs/ssot/infrastructure/ssot.jobs.yml` review-sweep `note:` updated to
describe the extended scope (note is not rendered into the unit).

Default card glob expanded from `disk-auto-*.yml` to the five class globs;
`REVIEW_SWEEP_CARD_GLOB` still overrides. Results JSON now carries
`by_class` counters.

## Live verification (ran the extended sweep once from this worktree)

14 review cards scanned, BOARD_API=https://idc03.taila0626a.ts.net:10000:

- clear->closed (5): runner-auto-{con01,mn01,tony-macbook,tony-omen}
  (bootstrap checks pass), timer-alert-idc02-ansible-repo-sync-tooling
  (Result=success, timer active+enabled). Verified via /card/<id> -> done
  with [verify] comms.
- still-failing annotated (5): backup-auto-freshness (27 repos checked,
  failing set listed), job-auto-health-{con01,idc02,idc03,tony-dell}
  (live failing job lists from each host's sweep state).
- unreachable (4): disk-auto-kk-mac-* x3 + runner-auto-kk-mac — kk-mac
  ssh times out (host offline; consistent across probes).
- skipped: 0 — every review-column card in the globs had a probe or a
  counted skip path.

## spec_coverage

    spec_coverage:
      - item: "timer-alert-<host>-<unit>: probe systemctl — close if timer active + last result success; annotate if still failing"
        status: done
        note: "probe_timer() + live close of timer-alert-idc02-ansible-repo-sync-tooling"
      - item: "job-auto-health-<host>: probe journald/job-runs for listed jobs — close when all recovered, else update still-failing summary"
        status: done
        note: "probes the sweep's own journal verdicts via remote state file; all 4 review cards still failing -> annotated with live failing sets"
      - item: "backup-auto-freshness: probe /backup-heartbeat — close when all repos green"
        status: done
        note: "reuses backup-freshness-watch evaluate()+drift_verdicts(); currently 27 checked / failing -> annotated"
      - item: "runner-auto-<host>: re-run dispatch bootstrap checks — close when passing"
        status: done
        note: "reuses runner-fleet-health probe()+judge(); 4 closed, kk-mac unreachable"
      - item: "Close = do=close with [verify] evidence comm naming probe and values"
        status: done
        note: "comment() precedes close_card(); verified on closed cards"
      - item: "Cards without a clear probe stay skipped (counted)"
        status: done
        note: "klass=None -> skipped++; timer-alert-collector/-host-*/runner-auto-queue covered"
      - item: "DO NOT touch spec-gap/dispatch cards"
        status: done
        note: "classify only matches the five auto-* prefixes; all other review cards untouched"
      - item: "DONE: next review-sweep run closes/annotates every mechanical review card; count-by-class comm posted to this card"
        status: done
        note: "live run + count-by-class comm posted; review column now holds only still-failing mechanical + non-mechanical cards"

## How to verify

- `REVIEW_SWEEP_DRY_RUN=1 BOARD_API=https://idc03.taila0626a.ts.net:10000 python3 scripts/ops/review-sweep.py` from an exec checkout.
- Closed cards: `GET /card/runner-auto-con01` etc. -> column done + `[verify] review-sweep(...)` comm.
- Next scheduled run: review-sweep.timer on idc03 (daily 12:00, 20m timeout).

## lessons

- `systemctl --user` remote probes: emit `echo "K=$(cmd)"` markers — bare sequential commands misalign when a property is empty.
- job-auto-health cards are cheapest probed via the per-host `~/.local/state/job-health-sweep.json` (hourly refresh) rather than re-running the full journal sweep remotely.
- Host names contain dashes (`tony-dell`): parse `timer-alert-<host>-<unit>` by longest-prefix match against the known fleet set, never by naive split.
- `backup-freshness-watch.py` / `runner-fleet-health.py` are import-safe (main guarded) — importlib by path avoids the dash-in-filename problem and reuses the producers' exact verdict logic.
- kk-mac flaps offline — expect unreachable verdicts, not failures; the sweep counts them without closing.
