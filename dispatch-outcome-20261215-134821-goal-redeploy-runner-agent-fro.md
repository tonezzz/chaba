# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 3 / re-arm)

## Task
Redeploy `runner-agent` from chaba repo to idc02 via scp and resume timer
investigation for `ada-ocb-eval.service`.

## What was done

1. **Re-ran the scp deploy literally**: `scp scripts/board/runner-agent.py
   idc02:~/.local/bin/runner-agent` — remote md5
   `4c50fae67ecb0e5ec9b6f8c61c34b67a` now matches the repo file (the repo
   file itself changed since the last verification — previous md5
   69d3f5ae is stale; installed copy was already in sync before the scp,
   likely via an earlier deploy).

2. **Journal investigation — NEW failure mode found.** Unlike the previous
   no-op runs, the service is failing again: three consecutive scheduled
   runs on 2026-12-15 (00:20, 06:22, 12:21 +07) all scored **9/10** with a
   single FAIL on `attention-sweep`:
   `answer missing 'pending_requests'; answer missing 'oldest_backlog';
   tool returned ok=false: HTTP Err`. Last clean 10/10 was 12-14 18:21.

3. **Root-caused the eval failure to board-api, not the eval or
   runner-agent.** The `attention-sweep` scenario calls Ada's
   `ada_attention` tool → `GET https://idc03...:10000/board/attention`.
   Verified live from idc02: the endpoint returns **HTTP 500**
   `{"error": "'<' not supported between instances of 'datetime.date' and 'str'"}`.

4. **Fixed the defect in this worktree** (commit 8d8ef02368a):
   - `scripts/board/board_views.py:338` — `attention()` sorted backlog
     cards on raw `c.get("updated")`; card YAMLs with bare-date scalars
     (`updated: 2026-12-14`, currently 3 cards:
     trading-data-feed-freshness-monitor, trading-execution-realism-capacity,
     trading-corporate-action-total-return) load as `datetime.date` while
     most cards carry `"YYYY-MM-DD HH:MM"` strings → mixed-type sort →
     TypeError → 500. Sort key now `str(...)`.
   - `scripts/board/auto_dispatch_batch.py:241` — same latent mixed-type
     crash in candidate ordering; same `str()` normalization.
   - New regression test `tests/board/test_board_views_attention.py`
     (2 tests, pass via unittest; pytest not installed on this host).

## Result

- runner-agent redeploy: done, md5 verified.
- Journal investigated: real regression found and root-caused to
  board-api `/board/attention` 500.
- Fix committed on `dispatch/20261215-134821-goal-redeploy-runner-agent-fro`.
  It takes effect only after merge-sweep lands it on master AND the idc03
  served checkout (`chaba-tony-dell`) pulls — the 18:23 +07 eval run may
  still fail if that hasn't happened yet; subsequent runs should return
  to 10/10.

## How to verify

- `curl -s "https://idc03.taila0626a.ts.net:10000/board/attention?oldest=5"`
  → currently 500; after merge+pull on idc03 → 200 with
  `pending_requests`/`oldest_backlog`.
- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` →
  4c50fae67ecb0e5ec9b6f8c61c34b67a (matches repo).
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service -n 40'` → watch the
  next scheduled run for attention-sweep PASS.

lessons:
- timer-alert cards kept re-queueing a stale scp spec, but THIS time the
  journal showed a real new regression — always read the latest journal
  tail before declaring no-op; the failure mode had changed (9/10
  attention-sweep, not the old fixture-archive 7/10).
- board-api `/board/*` views are live-consumed by ada-voice eval tools;
  a 500 there surfaces as eval "tool returned ok=false: HTTP Err" —
  check the endpoint directly before blaming fixtures.
- Card YAML `updated:` bare-date scalars (datetime.date) vs "YYYY-MM-DD
  HH:MM" strings is a recurring mixed-type-sort crash class; reader-side
  sorts must str()-normalize (test_card_date_serialization pins the
  write side, but new bare dates still appear).
- pytest is not installed on tony-macbook dispatch hosts — unittest
  (`python3 tests/...py`) is the fallback for board tests.
