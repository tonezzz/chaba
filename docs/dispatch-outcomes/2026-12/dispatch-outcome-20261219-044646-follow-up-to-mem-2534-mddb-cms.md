# Dispatch outcome — ops-mddb-watchdog-write-probe (follow-up to MEM-2534)

## What changed

`scripts/mddb/cms-wedge-watchdog.py` (commit `0b36e8053dd` on
`dispatch/20261219-044646-follow-up-to-mem-2534-mddb-cms`) — the watchdog
that stayed green through the 2026-12-15 ~5h `/v1/add` wedge (adds
18-32min, embed queue 4000/4000, `/health` 200 throughout) now probes the
write path and the embed queue every 2-min run:

1. **Write canary.** `write_probe()` POSTs a tiny `/v1/add` to dedicated
   collection `mddb-cms-wedge-watchdog`, fixed key `canary` upserted each
   run, via `curl --max-time MDDB_CMS_WRITE_TIMEOUT_S` (default 10s —
   total wall time; urllib's per-read timeout can't catch a trickling
   wedged handler). No `skipEmbeddings` — the embed-queue wait inside
   `/v1/add` IS the wedge signal. ~720 tiny embed jobs/day, negligible.
2. **Embed-queue depth.** `queue_stats()` GETs `/v1/vector-stats` (same
   endpoint `scripts/ada/embed-probe.py` reads). Observational only — a
   stats timeout never counts as a probe failure (vector-stats
   legitimately runs >10s under load). Depth >= `MDDB_CMS_QUEUE_ALERT_DEPTH`
   (3000, embed-probe's crit) posts a deduped `EMBED QUEUE SATURATED`
   comment on `mddb-cms-wedge-alert`; < `MDDB_CMS_QUEUE_OK_DEPTH` (500)
   posts `EMBED QUEUE DRAINED`. Depth also rides every alert/milestone/
   recovered comment, `state.last_queue`, and `--check`.
3. **Episode logic.** A run FAILS when EITHER probe fails → same
   consecutive-failure → deduped alert → gated auto-restart path
   (mddb-backup guard, 20min cooldown, 6/day cap, activating/reloading
   skip all unchanged). Alert text names which probe failed. Post-restart
   `wait_ready()` requires `/health` 200 AND a successful canary write.
4. **Manifest/docs.** `ssot.jobs.yml` job note + env list updated;
   generated units re-rendered (Description only — ExecStart/env
   unchanged); `docs/ssot/generated/jobs.*.yml` catalog regenerated
   (also picked up pre-existing tony_dell drift: market-calls-score,
   signal-screen-refresh). Trail doc:
   `docs/ssot/jobs/mddb/2026-12-19-cms-wedge-watchdog-write-canary.yml`.

## Verification

- **Live** (con01 → idc03 `:11027`, ~04:50): `--dry-run` rc=0 —
  `/health` 200, canary `/v1/add` 200 in 1.1s (collection auto-created,
  first canary doc landed), queue `depth=0/4000 dropped=0` surfaced.
- **Drill A** (dead port + isolated state + dead BOARD_API): 3 runs →
  `consecutive_failures` 1→3, alert + restart path fired, `last_error`
  names both probes.
- **Drill B** (the incident class — local stub: `/health` 200,
  `/v1/add` hangs past timeout, `/v1/vector-stats` queue 4000/4000, stub
  board-api): run FAIL rc=1 with `write-canary curl rc=28` while health
  ok; `EMBED QUEUE SATURATED` + `WEDGE SUSPECTED` (names write-canary)
  comments posted; restart attempts fired with `POST-RESTART STILL
  FAILING — health ok, write …`. Stub flipped to fast-add + depth 120 →
  rc=0, `EMBED QUEUE DRAINED` + `RECOVERED` posted, episode closed.
- `python3 -m py_compile` clean; `jobs-render-drift.py --repo-only` →
  1 ok, 0 fail; both YAML files parse.

## Deploy note (no action needed from this dispatch)

The timer's `ExecStart` path is unchanged and all new knobs default
correctly — idc03's exec checkout picks the script up via
`chaba-repo-sync.timer` (~15min cadence on idc03) after merge-sweep
lands this branch. The unit Description diff is cosmetic; refresh
whenever `jobs-units-converge` next runs for idc03. No ansible apply was
run (dispatch rules: no deploy).

## How to verify post-merge

- `ssh idc03 'journalctl --user -u mddb-cms-wedge-watchdog.service -n 10'`
  — expect three probe lines per run (health / v1/add / vector-stats).
- `ssh idc03 'python3 ~/CascadeProjects/chaba/scripts/mddb/cms-wedge-watchdog.py --check'`
  — shows `write_url`, `stats_url`, `last_queue`.
- MDDB `mddb-cms-wedge-watchdog`/`canary` doc on :11027 `updatedAt`
  advancing every 2min.

lessons:
- pgrep/pkill -f self-matches the invoking shell's own cmdline when the pattern text appears in the command — use a bracket trick ('wd-stub[.]py') or the kill takes out your own exec.
- A single-threaded python http.server stub can't simulate health-ok/write-wedged: the hanging POST blocks /health too — ThreadingHTTPServer is required for per-endpoint fault injection.
- curl -w '%{http_code} %{time_total}' appended after the body gives status+elapsed in one shot; rsplit on the last newline separates them cleanly.
- /v1/vector-stats on mddb is instance-level (no collection arg) and legitimately slow under load — keep it observational, never a probe failure.
