# Dispatch outcome — re-mint exhausted OpenRouter bench key (OPS-2528, verify pass)

Card: `re-mint-exhausted-openrouter-bench-key-r-b255fe` · host: con01 · 2026-12-15
Dispatch: `20261215-192958-found-2026-12-15-during-openco` (armed after Tony
answered the merge-conflict request "resolve — let devin resolve and land it")

## Result: NO-OP — work already complete and merged; verified live

The original dispatch (`20261215-120215`, ran on idc02 ~12:02–12:25 +07)
already did the entire card and its commits are in `origin/master`
(`a02285a9719` — "ssot: openrouter bench key re-minted via provisioning API").
The merge-sweep conflict that held the card was on landing the dispatch
*branch*; the content itself had already auto-merged, and the remote branch
`dispatch/20261215-120215-...` no longer exists. A second dispatch
(`192241`) already recorded a no-op for the same reason. This run is the
third touch — pure verification, zero commits to the repo besides this file.

## What the merged work did (from `dispatch-outcome-20261215-120215-*.md`)

- Re-minted `OPENROUTER_BENCH_API_KEY` via the OR provisioning API
  (`POST /api/v1/keys` with `or-management.txt` on idc03) — no Tony dashboard
  step needed. New key `sk-or-v1-f1a…1a8` (hash `d1a8d396`), $30 limit,
  `limit_reset=weekly` verified via `/api/v1/auth/key`, exp 2027-06-30.
  Exhausted old key deleted.
- `litellm.env` rewritten on idc02 (live gateway since OPS-1931) + idc03
  (dormant copy); litellm restarted, `/health` green.
- SSOT updated: `ssot.llm-gateway.yml` bench-key entry → RESTORED 2026-12-15;
  `ssot.secrets.yml` `openrouter-litellm-bench` notes/rotate-steps;
  job trail `docs/ssot/jobs/infrastructure/2026-12-15-openrouter-bench-key-remint.yml`.
- `paid_frontier` lane verified claimable → OPS-2523 options A/C unblocked.

## Fresh verification this session (consumer surface, not just producer)

Queried MDDB `ocb-model-verify` collection directly from con01
(`POST http://100.102.134.91:11023/v1/search`) and parsed each host page:

| host | `litellm/or-claude-fable-5.1` | `litellm/or-deepseek-v4-flash` |
|---|---|---|
| con01 | ok | ok |
| idc02 | ok | ok |
| idc03 | ok | ok |
| tony-dell | ok | ok |
| tony-omen | ok | ok |

Done-when (≥3 hosts ok, lane claimable, SSOT updated, committed) is satisfied
by commits already on `origin/master`. No further action possible or needed
from this worktree — there is no unmerged dispatch branch to resolve.

## Follow-ups already on record (not re-filed)

- ADA-2530 (backlog): `or-gemini-2.5-flash` upstream-deprecated on OR (404,
  key-independent).
- Bench key still absent from or-key-watch probe slots — next exhaustion
  would again be silent until probes fail.
- idc03 `litellm.env` is a declared secrets slot; vault coverage of
  `OPENROUTER_BENCH_API_KEY` unverified — flagged in SSOT.

## How to verify

```
# ocb-model-verify pages (what this session used)
curl -s http://100.102.134.91:11023/v1/search -H 'Content-Type: application/json' \
  -d '{"collection":"ocb-model-verify","limit":50}' | grep -o 'or-claude-fable-5.1[^|]*| [a-z]*'
# SSOT entries
grep -n -A14 'openrouter_bench_key' docs/ssot/infrastructure/ssot.llm-gateway.yml
```

lessons:
- Card comms `verified: true` + `auto-merged <sha>` on the action block means the deliverable is already on master — check `git merge-base --is-ancestor <sha> origin/master` before re-doing work; merge-sweep "conflict" notes can refer to the dispatch *branch*, not the content.
- MDDB `/v1/search` returns a bare JSON list (not {results:[...]}) — parse accordingly.
- Re-dispatched cards can arrive minutes after a sibling dispatch already closed the loop; a cheap live re-verify (ocb-model-verify MDDB) is the right no-op evidence.
