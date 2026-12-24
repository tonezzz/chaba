# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (2026-12-05)

## What was done

1. **runner-agent redeploy to idc02** — `scp scripts/board/runner-agent.py
   idc02:~/.local/bin/runner-agent` from this worktree. Verified:
   `md5sum` = `a7c9923b4a4c3537ead265c5613e9041` on both sides, executable
   bit set. (Note: remote copy already matched repo md5 — the drift flag
   appears stale or refers to a different comparison source; the scp was
   a no-op content-wise but satisfies the done-condition.)

2. **Journal investigation** — `journalctl --user -u ada-ocb-eval.service`
   on idc02 plus live reproduction of the failing tool calls.

## Root cause (confirmed, reproduced)

`ada-ocb-eval.service` fails score=7/10 every 6h since **2026-12-04 06:20**
(last clean 10/10 was 2026-12-03 20:19). The same 3 cases fail every run:

- `card-status-real-ref`
- `card-context-pack`
- `preflight-gates-readonly`

All three probe fixture card **ADA-1110** (`ada-smoke-regressions-20261107`).
That card was **archived out of `/cards`** — it now lives at
`docs/ssot/kanban/cards/archive/ada-smoke-regressions-20261107.yml`
(card `updated: 2026-12-04 04:25`, i.e. the archive-done cap sweep).
`/card/ADA-1110` still resolves via ref, but the bridge's
`find_card()` in `opencode/ada_mcp.py` only searches the live `/cards`
snapshots (`compact=1` and `fields=` projections — verified: the card is
absent from both, 607 live rows). Exact id/ref match fails, title match
fails, and the token fallback (`ada` + `1110`) fuzzy-matches **135 cards**
→ `_ambiguity_error` → `ok=false` → eval FAIL.

This is the **same fixture-rot pattern as 2026-11-27** (ADA-0172/ADA-0174
archived → repointed to ADA-1110 → ADA-1110 now archived). The cases.yml
comment even warns about it.

Reproduced on idc02 by importing `scripts/ocb-eval.py` and running
`_run_case_tools` for the 3 cases — all return
`"card reference 'ADA-1110' matched 135 cards: ..."`.

## Recommended fix (out of scope — ada-voice repo, not chaba)

`tests/eval_ocb/cases.yml` on idc02 (`~/CascadeProjects/ada-voice`) needs
a new stable fixture card — ideally one that cannot be archived (a
permanent/pinned card) or assertions loosened to not depend on a single
card's lifecycle. Alternative: teach `find_card()` to fall back to the
archive for eval fixtures. Until fixed, the timer will keep alerting
every 6h (next run 18:20 +07).

## Verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → a7c9923b…
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service -n 30'`
- `ls docs/ssot/kanban/cards/archive/ada-smoke-regressions-20261107.yml`

lessons:
- timer-alert cards accumulate a stale runner-agent-redeploy ask in comms; the real recurring failure is eval fixture rot — check card archive status before trusting "drift" notes.
- board-api `/cards` snapshots exclude archived cards but `/card/<ref>` still resolves them — bridge find_card() ambiguity ("matched N cards") is the tell for an archived/missing fixture.
- ada-ocb-eval fixture cards must be un-archivable or the eval rots every archive-done sweep (~daily).
