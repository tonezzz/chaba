# Dispatch outcome — god-benchmark-wiki-refresh (2026-12-15-110331)

## What was built

`experiments/trading-strategy-eval/wiki_benchmark_refresh.py` (~1130 lines,
stdlib-only) — a scheduled anti-drift refresh for the trading-eval wiki:

- **Master page** `Reports:Trading-Strategy-Evaluation-Program`: machine-owned
  blocks spliced between `<!-- CHABA-GEN:BEGIN/END <name> -->` markers —
  `benchmark-master` (full wikitable under `=== 1. Master benchmark page ===`)
  and `wave1-verdict:<sid>` (last cell of each `== Wave 1` row). First run
  bootstrap-wraps existing content via section anchors; narrative outside
  markers is preserved byte-for-byte.
- **Hand-row preservation (added after live dry-run)**: rows inside the
  benchmark table whose first cell claims no registry id are carried through
  verbatim; a curated row claiming a `deferred_or_reference` id replaces its
  compact queue row; rows claiming a strategy id regenerate (self-retiring
  hand rows once the registry lands them — verified: the in-flight
  PIT-liquidity-premium row survives until its registry entry merges).
- **Per-God stubs** `Reports:Trading-Gods/<Slug>` (14 pages from sibling card
  god-wiki-pages-template): fully machine-owned — whole page regenerated via
  `god_wiki_pages.build_pages()` + refresh stamp. Divergence guard: live must
  equal last-good push or raw generator output, else refresh pauses (never
  clobbers a hand edit). Orphan live stubs → warning.
- **Reads**: api.php + `~/.config/secrets/wiki-h3-gizmo.env` (Reports: ns 3006
  is Lockdown-protected). **Writes**: board-api `POST /wiki/page` loopback —
  the same guarded door the god-pages card used (the spec's "/publish →
  WikiReportSink / MediaWikiSink" alternatives can't do marker-splice partial
  updates; `/wiki/page` is the MediaWiki write path on board-api).
- **Safety**: authenticated readback verify after every write (empty page /
  missing markers / missing fingerprint = hard fail); per-page last-good
  snapshots in `~/.local/state/god-benchmark-wiki-refresh/last-good/`
  self-heal the observed blanking failure mode; unchanged inputs → no write.
- **Stamp**: `verified <max artifact ts> · src <last commit touching artifact
  paths> · fp <payload hash>` — src uses `git log -1 -- <paths>` not HEAD so
  unrelated merges don't churn all 15 pages.

## Job declaration

`docs/ssot/infrastructure/ssot.jobs.yml` → `god-benchmark-wiki-refresh`,
host idc03, `on_calendar: *-*-* 08:20:00`, persistent, timeout 5m,
`env_file: wiki-h3-gizmo.env`, `BOARD_API=http://127.0.0.1:8787`,
`emit_run: true` (loud failure via job-run alert). Rendered units committed:
`systemd/generated/idc03/god-benchmark-wiki-refresh.{service,timer}`.
Trail doc: `docs/ssot/jobs/trading/2026-12-15-god-benchmark-wiki-refresh.yml`.

## Verification (all live on idc03)

- 15 fixture tests pass (`tests/test_wiki_benchmark_refresh.py`; custom
  PASS/FAIL harness — pytest not installed on tony-dell).
- **First real run** ~04:37Z: master revid 1774→1775 — markers bootstrapped,
  4 blocks refreshed (3 wave1-verdict + benchmark-master), 3 hand rows
  preserved, readback verified; Journal skipped (no markers); **14/14 god
  stubs** regenerated + verified. `last-run.json` ok:true.
- **Registry-status simulation (done-when)**: scratch `--repo` with
  mai-dual-momentum flipped `incubate-paper → pilot-paper` → page showed
  `pilot/paper` in both the stage column and wave1-verdict cell (revid 1790);
  rerun against the real exec checkout restored `incubate/paper` (revid 1791).
  No human edit involved.
- **Idempotency**: second `plan_page` on refreshed text = no-op.

## Incidents handled

- Master page blanked 3× previously (revids 1650/1658/1664, all by "Ada") —
  restored revid-1660 content earlier this session (revid 1771), later
  superseded by the sibling session's richer revid 1774 which my refresh
  built on top of.
- `fetch_page` initially omitted `content` from `rvprop` → api.php returned
  revisions with empty slots, masquerading as a 4th blanking; fixed.
- Concurrent editors are active on this page (god-pit-liquidity-premium
  session landed revs 1772/1774 mid-build) — hand-row preservation +
  last-good + readback exist for exactly this.
- Worktree filesystem flapped (ENOENT/inconsistent-view bursts on
  CascadeProjects paths) late in session; commits were already safe in the
  object store and the outcome doc was committed via git plumbing.

## Remaining step (post-merge)

Dispatch close-out does not install units. After merge + idc03 repo-sync
lands the script in `~/CascadeProjects/chaba`, run on idc03:

```
python3 scripts/render-jobs.py --host idc03 --ids god-benchmark-wiki-refresh --install
```

Until then `god-benchmark-wiki-refresh.timer` is not active — kanban-act
will hold the card in review on `service_active:` evidence. The script was
already run manually end-to-end on idc03 (above), so the first timer fire
at 08:20 ICT should be a no-op or small refresh.

## Files

- `experiments/trading-strategy-eval/wiki_benchmark_refresh.py` (new)
- `tests/test_wiki_benchmark_refresh.py` (new, 15 tests)
- `docs/ssot/infrastructure/ssot.jobs.yml` (job entry)
- `systemd/generated/idc03/god-benchmark-wiki-refresh.{service,timer}` (committed earlier)
- `docs/ssot/jobs/trading/2026-12-15-god-benchmark-wiki-refresh.yml` (trail)

Commits on `dispatch/20261215-110331-automate-the-wiki-benchmark-re`:
`bb08ffd9e2f` (initial), `72143eff65f` (hand-row preservation + verdict
fidelity + artifact-sha + job trail), merges of origin/master.

lessons:
- api.php `rvprop` without `content` returns revisions whose `slots.main` is empty — a fetch that "sees" the right revid but empty text is a param bug, not a blank page; always verify slot content on first fetch.
- A "machine-owned" wikitable on a live page with concurrent editors needs row-level claim matching (first-cell → registry id), not whole-block replacement, or curated in-flight rows get silently deleted.
- Self-preserving generated rows (compact queue rows re-extracted as "hand rows") break idempotency — compare preserved candidates against what the generator would emit and skip exact matches.
- `git log -1 -- <artifact paths>` beats HEAD for provenance stamps on jobs that run from a frequently-merged exec checkout, or every unrelated merge rewrites all pages.
- This worktree's filesystem flapped (ENOENT/inconsistent-view bursts) — when `git`/`edit` tools fail but the main repo works, commit via `hash-object`/`commit-tree`/`update-ref` plumbing.
