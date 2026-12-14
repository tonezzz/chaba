# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt: retry after cap)

Date: 2026-12-14 ~13:35 +07. Host: idc02. Repo: chaba (worktree == origin/master 193a3ebc).

## Done-condition results

1. **runner-agent.py redeploy to idc02 — verified, effectively no-op.**
   `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent` ran clean;
   md5 `69d3f5aef10235447d839aa974ca2403` identical on both sides and identical to
   `origin/master`. The drift-guard "installed runner-agent drifted" defer flags are
   stale (same finding as the 12-12 dispatch). Note the newer chaba comms hint:
   `_self_update`/sync-runner-tools converges runner-agent anyway — the scp is belt,
   not the delivery path.

2. **Journal investigation — real root cause found and FIXED.**
   `journalctl --user -u ada-ocb-eval.service` showed the failure mode changed:
   - 12-13/12-14 early runs: intermittent `ssot-host-spec-tony-macbook` flake +
     MDDB write timeouts (transient, self-recovered).
   - 12-14 06:22 and 12:21 runs: deterministic 3-case FAIL —
     `card-status-real-ref`, `card-context-pack`, `preflight-gates-readonly`,
     all "answer missing ada-ocb-eval-fixture / ADA-1837 / pack_markdown /
     start_check…".

   **Root cause:** the eval fixture card `ada-ocb-eval-fixture` (ref ADA-1837,
   `done`, permanent un-archivable probe target for `tests/eval_ocb/cases.yml`
   in the ada-voice repo) was **cap-archived at 2026-12-14 04:23** ("8d in done,
   board over card cap"). Its archive-immunity contract requires an UNANSWERED
   request — but Tony answered `archive-guard-keep-open` on 2026-12-05
   ("keep-open — fixture stays as-is"), which silently removed the exemption.
   This is the 4th fixture-rot incident (after ADA-0172/ADA-0174, ADA-1110,
   ADA-1836).

## Fix applied (verified end-to-end)

- `POST /action do=unarchive id=ada-ocb-eval-fixture` → card back in `done`.
- `POST /request` on the fixture → new open guard request
  `permanent-fixture-do-not-answer-v2-of-ar-71fb72` ("do not answer"; cap-archive
  skips cards with unanswered requests) — exemption re-armed.
- Consumer proof: `systemctl --user start ada-ocb-eval.service` on idc02 →
  **score=10/10, Result=success, mddb 200** (ocb-eval-20261214-133312).

## Follow-up carded

- **OPS-2392 `fixture-archive-guard-durable-flag`** (backlog): the exemption
  depending on a human never answering a request is one click from breaking a
  6-hourly eval — propose a durable `archive_exempt` flag/tag honored by
  `archive-done.py --cap` and `do_archive(cap=True)`.

## Residual watch item

`ssot-host-spec-tony-macbook` flaked at 06:22 (missing 100.77.76/Ubuntu/
MacBookPro13|tailnet) but passed 12:21 and post-fix — likely bridge/MDDB
retrieval flakiness, not fixture rot. If it recenses, it's a separate ada-voice
bridge issue.

## How to verify

- `journalctl --user -u ada-ocb-eval.service -n 30` on idc02 → last run 10/10 success.
- `curl https://idc03.taila0626a.ts.net:10000/card/ada-ocb-eval-fixture` →
  column=done, open request `permanent-fixture-do-not-answer-v2-of-ar-71fb72`.
- Next scheduled run 18:24 +07 should stay green while the guard request stays open.

lessons:
- Timer-alert cards re-queue a stale spec (runner-agent scp) while the real defect lives elsewhere — always read the journal first; here the scp was a verified no-op and the fix was board state, not code.
- The fixture card's archive immunity depended on an unanswered request; Tony answering "keep-open" removed the exemption and the next cap sweep archived it — durable flags beat request-state exemptions.
- Cap-archive (`do_archive cap=true`) skips only cards with UNANSWERED requests — an answered guard request is not a guard.
- Verify by consumer surface: reran the actual systemd unit (10/10) rather than trusting the card move.
