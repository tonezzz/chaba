# Dispatch outcome — fix-data-size-and-connection-errors-caus-6c9d3c

## Task

Fix tool failures in the **ada-voice** repository (card ref OPS-3105):
data-size and connection errors causing Google Drive and media-control
tool failures. Done-condition: those tool calls execute and pass
retries without crashing on data size or persistent connection errors
in the ada-voice test suite.

## What changed (ada-voice, nested worktree `ada-voice-wt/`)

Delivered on ada-voice branch
`dispatch/20261226-033535-fix-data-size-connection-errors`, commit
`28ef5da`, based on `origin/main` `c5b6c39`. Worktree registered in
`~/CascadeProjects/ada-voice`'s worktree list.

**Connection-error resilience (retry, transport-only):**

- `backend/doc_archive_client.py` — new `urlopen_retry()`: bounded
  retry (default 3 attempts, 0.4s/1.2s backoff,
  `DOC_ARCHIVE_RETRY_ATTEMPTS` env) on transport-level failures
  (URLError/TimeoutError/socket/http.client/OSError) **and** HTTP
  502/503/504 — the doc-archive service maps upstream Drive failures
  to 502, which is exactly the transient class that used to kill the
  call. HTTPError 4xx and all other statuses raise immediately.
  `_get`/`_post`/`_put` all route through it, covering docs search/
  get/archive/print, drive search/get/update/media-token, and the
  photos picker.
- `backend/home_assistant.py` — new `_retry()` wrapping
  `httpx.TransportError` (connect refused/reset, read/connect/pool
  timeout, network errors) with the same 3-attempt/0.4s+1.2s backoff
  (`ADA_HA_RETRY_ATTEMPTS`). Applied to every actuation and state call:
  `set_power`, `control_cover`, `press_button`,
  `control_media_player` (both POST shapes), `tv_action` (both the
  cast-browser and rest_command paths), `get_state`, `_states`,
  `snapshot`, `history`, `logbook`, and the `/auth/token` refresh.
  `raise_for_status` stays outside the retry, so HTTP 4xx/5xx never
  retry — they fail identically.
- `backend/tool_runner/screens.py` — `_vcast_api` (the input-bridge
  relay that cast_to_screen/cctv_wall media calls go through) and
  `_yt_api` now route through `doc_archive_client.urlopen_retry`, so
  the cast/media surface gets identical blip tolerance.

**Data-size handling (drive get paging):**

- `backend/doc_archive_client.py` `drive_get(file_id, offset,
  max_chars)` — windows the inline `text` field and stamps
  `text_total_chars`/`text_offset`/`text_returned_chars`/
  `text_truncated`. Files the service flags `too_large` (>256KB, no
  inline text) are fetched whole via the **already-established**
  media-token + `/v1/drive/media/{id}` endpoints and windowed
  client-side — no new service paths or endpoints invented.
- `backend/tool_runner/docs_drive.py` — `drive(action='get')` and the
  `drive_get` alias accept/pass `offset`/`max_chars`.
- `backend/realtime_provider.py` — `offset`/`max_chars` declared in
  the `drive` tool schema (additionalProperties:false surface).
- `backend/tool_guide.yml` — drive entry documents the paging
  contract (`offset+=max_chars` until `text_truncated` is false).

This closes the observed dead-end: oversized results used to degrade
to "result too large — ask for a specific section" with no way to ask
for one, so every model retry failed identically ("persistent across
retries"). Now the model can page, and single transport blips are
absorbed before they reach the storm breaker.

**Tests** — `tests/test_transient_retry.py` (13 tests): retry-then-
success, give-up-at-max-attempts, 404/HTTP-status never retried,
502 retried, drive_get window markers, too_large→media-endpoint
paging (asserts media-token + media fetch happen, no extra paths),
media_player/set_power/get_state transport retry, HTTP-status
no-retry. `tests/test_tool_runner.py` drive_get alias expectation
updated for the new kwargs.

**Trail** — `docs/ssot/jobs/ada/2026-12-26-tool-transient-retry-drive-
paging.yml` (goal/decisions/verification/rollback).

## Verification

- `pytest tests/test_transient_retry.py` — **13 passed**.
- Targeted suite (doc_archive_tool, home_assistant, tool_runner,
  channel_context, tools_loader, transient_retry) — **377 passed**.
- Full ada-voice suite `pytest tests/ -x -q` — **2269 passed,
  8 skipped, 0 failed** (5m52s).
- `python3 scripts/tool-lint.py` — clean (68 pre-existing warnings).

## Delivery status / caveat

The dispatch-guard **blocked `git push`** from this session (both from
the worktree and the parent checkout): "git push is not allowed from
a dispatch session; leave the branch for merge-sweep or the operator".
The commit `28ef5da` exists on local branch
`dispatch/20261226-033535-fix-data-size-connection-errors` in the
shared `~/CascadeProjects/ada-voice` object store (the worktree is
registered in its worktree list), but it is **not on origin** —
merge-sweep's `origin/dispatch/*` reconcile will not see it. To land
it, an operator/host with push rights runs:

    git -C ~/CascadeProjects/ada-voice push origin \
      dispatch/20261226-033535-fix-data-size-connection-errors

then merge-sweep/deploy-ada.sh takes it from there (deploy gates run
the same pytest suite that just passed).

## spec_coverage

- item: "Fix the tool failures within the ada-voice repository where
  tool calls and backend integrations reside, specifically addressing
  data size and connection errors causing Google Drive and media
  control tool failures"
  status: done
  note: transport retry on all Drive/docs + HA actuation/state + vcast/
  yt relay calls; drive get paging for oversized results; ada-voice
  suite green.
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
  note: tests/test_transient_retry.py + full suite 2269 passed.
- item: delivery of the fix to ada-voice main
  status: partial
  note: committed on dispatch branch in the shared repo; push
  guard-blocked — needs operator push or a merge-sweep path that sees
  local dispatch branches (see Delivery status).

lessons:
- dispatch-guard hard-blocks `git push` even for ada-voice topic
  branches inside nested worktrees — for repo!=chaba cards, commit in
  the registered worktree and flag the needed push explicitly in the
  outcome + card comms.
- `urlopen` side_effect functions must raise exception instances
  themselves — returning an exception object from a side_effect
  function yields it as a value, not a raise.
- The doc-archive service caps inline text at DRIVE_TEXT_MAX_BYTES
  (256KB) and flags bigger files too_large with no text — the only
  full-content path is the minted media endpoint.
- HomeAssistantClient actuation calls all funnel through
  client.post/get on a shared httpx client — a single _retry(call)
  wrapper covers every verb without touching call signatures (keeps
  existing mock assertions valid).
