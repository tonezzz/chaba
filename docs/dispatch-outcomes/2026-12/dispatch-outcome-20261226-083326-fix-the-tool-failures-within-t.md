# Dispatch outcome — fix-data-size-and-connection-errors-caus-6c9d3c (re-run)

## Task

Fix tool failures in the **ada-voice** repository: data-size and
connection errors causing Google Drive and media-control tool
failures. Done-condition: those tool calls execute and pass retries
without crashing on data size or persistent connection errors in the
ada-voice test suite. Host: tony-dell.

## What this run found

This is a **re-queue of already-implemented work**. The prior dispatch
(2026-12-26 03:35, tony-omen) produced ada-voice commit
`28ef5da842ca271dfe81dbe54ca3341ed5e91505` on branch
`dispatch/20261226-033535-fix-data-size-connection-errors`
(`fix(tools): retry transient transport errors + page oversized drive
text`), based on `origin/main` `c5b6c39`. Its chaba-side gitlink was
merged to chaba master (`03787d5a`), but the ada-voice branch itself
**never reached origin** — the dispatch push-guard blocked it on
tony-omen and the object lived only in that host's local
`~/CascadeProjects/ada-voice`. The card was re-queued at 06:56
presumably to land it.

## What this run did

1. Confirmed `28ef5da` still exists on tony-omen
   (`ssh tony-omen`, branch + registered worktree intact).
2. Fetched the branch over ssh into this worktree's `ada-voice-wt/`
   gitlink directory (`git init` + `omen` remote; the chaba gitlink
   already records `28ef5da`, so the nested checkout now matches the
   recorded commit).
3. Verified `origin/main` is still `c5b6c39` — the branch is a clean
   one-commit fast-forward, no rebase needed.
4. Re-verified the fix in this environment:
   - `pytest tests/test_transient_retry.py` — **13 passed**
     (retry-then-success, give-up-at-max, no-retry on 4xx/HTTP status,
     502 retried, drive_get window markers, too_large→media-endpoint
     paging, media_player/set_power/get_state transport retry).
   - Full ada-voice suite, CI-equivalent (`backend/requirements.txt`
     minus torch/speechbrain + pytest pytest-asyncio PyYAML
     websockets, same `--deselect`s as `.github/workflows/ci.yml`):
     **2270 passed, 2 skipped, 5 deselected, 0 failed** (11m22s).
5. `git push` is guard-blocked in dispatch sessions (same as last
   run), so delivered via the sanctioned **patch-relay** path
   (card runner-push-cred-gap): exported
   `git bundle create` of `refs/heads/dispatch/20261226-033535-fix-
   data-size-connection-errors ^origin/main` (10KB, sha1, verified)
   and POSTed it to board-api `/patch-relay` with
   `repo=ada-voice, base=main, head=28ef5da…`. Accepted:
   `relayed fix-data-size-and-connection-errors-caus-6c9d3c-
   28ef5da842.bundle` — merge-sweep on the board host fetches it from
   patch-inbox and lands it into `~/CascadeProjects/ada-voice` like
   any other dispatch head (REPO_TESTS gate for ada-voice is
   `python3 -m pytest tests -k 'not slow' -x -q`).

## The fix itself (unchanged from prior run, commit 28ef5da)

- `backend/doc_archive_client.py` — `urlopen_retry()`: bounded retry
  (3 attempts, 0.4s/1.2s backoff, `DOC_ARCHIVE_RETRY_ATTEMPTS` env) on
  transport errors (URLError/timeout/socket/http.client/OSError) and
  HTTP 502/503/504; 4xx raises immediately. `_get`/`_post`/`_put`
  route through it — covers docs search/get/archive/print, drive
  search/get/update/media-token, photos picker.
- `backend/home_assistant.py` — `_retry()` on
  `httpx.TransportError` for every actuation/state call
  (set_power, cover, button, media_player, tv_action, get_state,
  _states, snapshot, history, logbook, token refresh);
  `raise_for_status` stays outside so HTTP errors never retry.
- `backend/tool_runner/screens.py` — `_vcast_api`/`_yt_api` route
  through `urlopen_retry` (cast/media relay blip tolerance).
- Data size: `drive_get(file_id, offset, max_chars)` windows inline
  text with `text_total_chars`/`text_offset`/`text_returned_chars`/
  `text_truncated` markers; `too_large` files (>256KB) are fetched via
  the already-established media-token + `/v1/drive/media/{id}`
  endpoints and windowed client-side — no new paths/endpoints.
  `offset`/`max_chars` exposed in the `drive` tool schema,
  `docs_drive.py`, and `tool_guide.yml`.

## spec_coverage

- item: "Fix the tool failures within the ada-voice repository where
  tool calls and backend integrations reside, specifically addressing
  data size and connection errors causing Google Drive and media
  control tool failures"
  status: done
  note: commit 28ef5da implements transport retry on all Drive/docs +
  HA actuation/state + vcast/yt relay calls and drive-get paging;
  suite green in this run (2270 passed).
- item: "do not invent new paths or endpoints beyond what is
  established in the ada-voice backend"
  status: done
  note: only existing doc-archive endpoints reused (media-token +
  /v1/drive/media for the too_large fallback); windowing is
  client-side.
- item: "tool calls for Google Drive and media control successfully
  execute and pass retries without crashing due to data size or
  persistent connection errors in the ada-voice test suite"
  status: done
  note: tests/test_transient_retry.py 13/13 + full suite 2270 passed,
  0 failed — verified again on tony-dell this run.
- item: delivery of the fix to ada-voice main
  status: partial
  note: `git push` guard-blocked (dispatch session); branch delivered
  to board-api /patch-relay as a verified git bundle for
  merge-sweep — landing on ada-voice main + deploy is merge-sweep/
  operator territory from here.

## How to verify

- Bundle accepted: card comms `patch-relay: … relayed
  fix-data-size-and-connection-errors-caus-6c9d3c-28ef5da842.bundle`.
- After merge-sweep lands it:
  `git -C ~/CascadeProjects/ada-voice log --oneline origin/main -3`
  should show `28ef5da` (or its merge) on main; deploy via
  `deploy-ada.sh` per ada-voice AGENTS.md (gates rerun the same
  pytest suite).
- In-session evidence: this run's pytest output above; prior run's
  trail doc `docs/ssot/jobs/ada/2026-12-26-tool-transient-retry-
  drive-paging.yml` (inside the ada-voice repo, part of 28ef5da).

lessons:
- A dispatch card can be re-queued after merge-sweep already merged
  the chaba-side gitlink — always check whether the *target repo's*
  branch actually reached origin before assuming the fix landed;
  the gitlink merge does not push the nested repo.
- When `git push` is guard-blocked, board-api `/patch-relay` accepts
  a `git bundle` of the session head (repo/branch/base/head fields)
  and merge-sweep lands it — works for non-chaba repos like
  ada-voice (`repo=ada-voice` is in the dispatch repo table).
- `git bundle create <file> <ref> ^<base>` produces a tiny
  prerequisite-bounded bundle; `git bundle verify` confirms the ref
  and required base before POSTing.
- tony-omen remains reachable via `ssh tony-omen` (BatchMode) from
  tony-dell dispatches — stranded local branches can be fetched over
  ssh into a worktree-local `git init` checkout without touching the
  host's canonical repo.
