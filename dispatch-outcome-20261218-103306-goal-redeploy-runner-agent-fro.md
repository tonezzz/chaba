# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt re-run)

## Done-condition
- runner-agent.py on idc02: VERIFIED — `md5sum scripts/board/runner-agent.py`
  = `58c46f53f0122f4ac966fe448c90b743` == `idc02:~/.local/bin/runner-agent`
  (installed 2026-12-18 09:45 by prior attempt; no drift since).
- ada-ocb-eval.service journal investigated on idc02: every 6-hourly run
  since 2026-12-17 06:20 (+07) scores 9/10; sole FAIL is
  `ssot-host-spec-tony-macbook` returning an `ok:false` error JSON in
  ~0.04s.

## Root cause (deeper than prior attempt's fixture-rot hypothesis)
`ada_ssot_get` (ada-voice bridge, `opencode/ada_mcp.py`) reads MDDB CMS at
`http://100.102.134.91:11027/v1` on idc03. Live repro on idc02
(`ocb-eval.py --dry-run`, 10:35) reproduced 9/10; direct tool call returns
`{"ok": false, "error": "<urlopen error [Errno 111] Connection refused>"}`.

mddb-cms on idc03 is the failing dependency:
- Was wedged all morning: `/v1/add` handlers completing after 44–54 min
  (writeTimeout=2m); fleet job-emit `mddb_error=TimeoutError` everywhere.
- 10:30:17 an ad-hoc `podman run --rm mddb-cms-compact-1797564631
  -compact-db=/app/data/mddb.db -compact-to=...` started on idc03 (user
  tony; NOT the declared `mddb-cms-compact.timer` ansible lane — no run
  on tony-dell today). mddb.db is **74G** (was ~11G on 12-12 — ~7x growth
  in 6 days).
- mddb-cms.service crash-loops (`bolt.Open err=timeout`, NRestarts>45)
  because the compaction holds the bbolt lock — CMS :11027 is fully down
  until compact finishes and the file is swapped + service restarted.
- Compact output was 2.6G at 10:37; disk has 57G avail — headroom OK.

Expected: eval keeps failing 9/10 until compaction completes + swap +
restart; next run ~12:20 will likely still fail — not a new defect.

## Follow-ups already carded
- `ada-ocb-eval-flake-ssot-cases-fail-while-b7b456` (backlog): make the
  eval degrade-not-fail on transient CMS refusal (ada-voice repo).
- `mddb-cms-wedge-alert` (review), `ops-mddb-watchdog-write-probe`
  (backlog): watchdog saw /health 200 while writes were dead 45min.

## Deliverables
- `docs/ssot/jobs/infrastructure/2026-12-18-ada-ocb-eval-mddb-cms-compact.yml`
  — full investigation trail (uncommitted in this worktree; merge-sweep
  lands it).
- Card comms updated on board-api.

## Verify
- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → 58c46f53…
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'`
- `ssh idc03 'ls -lh ~/.config/containers/mddb-cms/data/'` — watch
  mddb-compact-*.db grow, then confirm swap + `curl
  http://100.102.134.91:11027/v1/stats` returns 200.

lessons:
- timer-alert "runner-agent drifted" defers are a red herring loop on this
  card — the real defect is downstream (MDDB CMS :11027 on idc03); verify
  the tool error before re-scoping to ada-voice fixtures.
- mddb-cms /health returns 200 while /v1/add writes take 45min — health
  green does NOT mean the CMS write/read path works; check job-emit
  mddb_error timeouts as the real wedge signal.
- Ad-hoc `mddbd -compact-db` on idc03 leaves mddb-cms crash-looping on
  bolt.Open timeout for the whole compaction window (74G DB = long
  outage); the ansible compact lane exists precisely to gate/swap this.
- bbolt DBs here grow ~7x in days when the write path wedges/retries —
  compaction is remediation, not prevention; watch which collection
  bloats mddb-cms.
