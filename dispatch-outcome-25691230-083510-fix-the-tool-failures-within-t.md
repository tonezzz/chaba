# Dispatch outcome — fix-data-size-and-connection-errors-caus-6c9d3c (re-run 6)

## Task

Fix tool failures in the **ada-voice** repository: data-size and
connection errors causing Google Drive and media-control tool
failures. Done-condition: those tool calls execute and pass retries
without crashing on data size or persistent connection errors in the
ada-voice test suite. Host: tony-dell.

## What this run found

**The fix is landed and verified — this is a no-op verification run.**

- ada-voice `origin/main` = `e4f36c6` (advanced past the earlier
  `de6c5f2`/`197ce76` bases).
- `git merge-base --is-ancestor 28ef5da main` → **true**: the fix
  commit `28ef5da` ("fix(tools): retry transient transport errors +
  page oversized drive text") reached main via merge `eef1d1a`
  ("Merge commit '28ef5da…' into HEAD"). Re-run 5's deploy key +
  `gh-ada` pushurl on idc03 let merge-sweep land the relayed bundle
  automatically, as designed.
- Fresh bare clone + worktree of `main@e4f36c6` inside this
  worktree (removed after) ran the suite with the tony-dell exec
  checkout's `.venv`:
  - `tests/test_transient_retry.py`: **13/13 passed**
  - `test_transient_retry + test_doc_archive_tool + test_tool_runner
    + test_home_assistant`: **362 passed**
  - Full suite `pytest tests -k 'not slow' -x -q`: **2309 passed,
    5 skipped, 0 failed** (232s)

The done-condition — Drive/media-control tool calls survive transient
transport errors and oversized payloads without crashing — is covered
by `urlopen_retry` (doc_archive_client), `_retry` (home_assistant),
`_vcast_api`/`_yt_api` routing through the same retry, and drive
`offset`/`max_chars` paging + `too_large` media fallback, all on main.

## Deliverables

- No code changes (fix already merged upstream). Evidence posted as a
  card comms entry on this card.
- Verification trail: this doc + card comms 2026-12-30 ~08:4x.

## How to verify

```
git clone https://github.com/tonezzz/ada-voice.git
git merge-base --is-ancestor 28ef5da main   # -> true
cd ada-voice && .venv/bin/python -m pytest tests/test_transient_retry.py -q
# 13 passed; full suite: pytest tests -k 'not slow' -x -q -> 2309 passed
```

## Spec coverage

spec_coverage:
  - item: "Fix tool failures in ada-voice repo — data size and connection errors causing Google Drive and media control tool failures"
    status: done
    note: "ada-voice 28ef5da on origin/main (ancestor-verified); urlopen_retry + _retry + drive paging/too_large fallback cover both failure modes"
  - item: "do not invent new paths or endpoints beyond what is established in the ada-voice backend"
    status: done
    note: "fix reuses existing doc-archive /v1/drive/media endpoints and HA httpx calls; no new endpoints"
  - item: "tool calls for Google Drive and media control successfully execute and pass retries without crashing due to data size or persistent connection errors in the ada-voice test suite"
    status: done
    note: "main@e4f36c6: test_transient_retry 13/13, full suite 2309 passed / 0 failed"

## Notes for the operator

- Production rollout of ada-voice to idc03 remains deploy territory
  (`deploy-ada.sh` gates) — not part of this card's done-condition.
- Temp clones (`ada-land-check.git`, `ada-voice-check`) were created
  inside this worktree for verification and deleted; worktree is
  clean.

lessons:
  - Re-run dispatches on a "stranded merge" card should first check `git ls-remote` + `merge-base --is-ancestor` on the target repo — the landing may already have happened via merge-sweep after a creds fix.
  - `git clone --bare --single-branch` of ada-voice is fast enough to verify main state entirely inside the dispatch worktree without touching host checkouts.
