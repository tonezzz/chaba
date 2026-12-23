# Dispatch outcome — board-api-argv-handling-and-cli-shadow-fallback

Card: `board-api-argv-handling-and-cli-shadow-fallback` (OPS-2054), host mn01,
branch `dispatch/20261207-114554-two-fixes-one-card-1-board-api`.

## What changed

**`scripts/board/board-api.py`** — `__main__` is now `main()`:

- `-h`/`--help` print `USAGE` and exit 0; `-V`/`--version` prints
  `board-api 2026-12-07`; `--selftest` unchanged; **any other argument
  exits 2 with usage on stderr — before any bind**. The 2026-12-07
  incident (`--help` fell through to `serve_forever` and bound a real
  listener on :8787 serving a stale checkout) can no longer recur.
- The `BoardAPIHTTPServer` bind now runs **before** all side effects
  (`CARD_DIR.mkdir`, `LOCK_REPO_SENTINEL` write, lock-watchdog thread,
  watchdog-alert drain), so a refused start is completely inert.
- `EADDRINUSE` is caught → clean one-line refusal, exit 1, no
  traceback. Verified empirically: `HTTPServer.allow_reuse_address=True`
  (SO_REUSEADDR) does not permit a second live bind on Linux — the old
  behavior was a traceback, not a silent double-bind.

**`scripts/board/board-cli.py`** — `call()`:

- `HTTPError` from the implicit loopback default now retries **once**
  against `TAILNET_API` before raising (previously only connect-level
  failures fell back — a stale shadow's real 4xx was indistinguishable
  from a genuine one). A stderr note records the hop. Non-loopback
  `BOARD_API`/`--api` stays authoritative with no fallback; when both
  doors error, the tailnet verdict surfaces. Module docstring updated.

**Tests**

- `tests/board/test_board_api_main.py` (new, 7 tests): help/version exit
  0 without binding, stray args exit 2, `--selftest` dispatch,
  bind-failure exits 1 with zero side effects, clean argv binds+serves.
- `tests/board/test_board_cli.py`: replaced `test_http_error_does_not_fall_back`
  with `test_loopback_http_error_falls_back_to_tailnet`,
  `test_loopback_http_error_tailnet_verdict_wins`, and
  `test_explicit_api_http_error_does_not_fall_back`.

**Trail**: `docs/ssot/jobs/kanban/2026-12-07-board-api-argv-shadow-fallback.yml`

## Verification (all live on mn01)

- `board-api.py --help` / `--version` → exit 0, `:8787` never bound.
- `board-api.py --bogus-flag` → exit 2 + usage, `:8787` still free.
- `BOARD_API_PORT=<occupied>` → exit 1, clean "cannot bind … already
  owned" message, no traceback, sentinel untouched.
- Fake 400-shadow on `127.0.0.1:8787`: `board-cli comment` → stderr hop
  note → tailnet `{"ok": true}` (real write landed); `card-set` →
  tailnet's own verdict; `get` → real card JSON.
- `python3 -m unittest tests.board.test_board_api_main
  tests.board.test_board_cli` → 22 tests OK; plus
  `test_board_api_liveness test_card_run test_board_api_reads` → 62 OK;
  `board-api.py --selftest` → `selftest ok`.

## Notes / residual

- Chose the card's primary option (HTTPError fallback, loopback stays
  default) over flipping the default to tailnet — loopback is the
  fastest canonical path on idc03 and carries no tailnet dependency.
- Accepted residual: a shadow answering **200** still shadows — only
  undetectable-by-design; fix 1 removes the known spawn vector.
- Explicit `BOARD_API=http://127.0.0.1:8787` is value-equal to the
  default, so it also gets fallback (same as the pre-existing
  conn-error path); documented as "non-loopback BOARD_API/--api … no
  fallback".
- Changes left uncommitted in the worktree per dispatch rules; no push,
  no deploy. Deploy note for promotion: restart `chaba-board-api`
  after merge (kanban-commit already restarts on board-api.py pull).

lessons:
- `pkill -f <pattern>` matches the invoking shell's own cmdline when the
  pattern appears in the command — kill shadow processes by PID from
  `ss -tlnp`, not by pattern.
- board-api.py is importlib-safe (all side effects were already under
  `__main__`); extracting `main()` made argv behavior unit-testable —
  mock `LOCK_REPO_SENTINEL` or a test writes the worktree path into
  /tmp/board-api.lock.repo and corrupts git-safe-pull's checkout check.
- HTTPServer.allow_reuse_address=True only bypasses TIME_WAIT; a second
  live bind on the same addr:port still raises EADDRINUSE — "silent
  SO_REUSEADDR shadow" is not a real mode on Linux.
- card-pipeline audits the worktree diff — dispatch changes stay
  uncommitted; committing locally on the dispatch branch is not needed
  for merge-sweep.
