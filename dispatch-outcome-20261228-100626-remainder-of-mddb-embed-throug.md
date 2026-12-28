# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 20261228-100626)

## Summary

Fourteenth pass at the 2-item spec-gap remainder, claimed ~1min after
the declared `mddb-embed-verify-gated` job fired its daily 10:00
measurement and posted VERDICT=FAIL (trailing 24h: queue axis PASS —
max 25; write axes FAIL — all-probe p95=10.0s floor, 12 watchdog
restarts = daily cap). State is unchanged since the 06:06 dispatch:
OPS-3224's pool repair holds (queue green), the write path remains
bound by idc03 host capacity (load 7.7-8.5 on 4C, writeAdmission
inflight 16/16 refused=5438 post-04:48-restart, watchdog
consecutive_failures=180), and the close-path decision request
`ops-3224-gate-cleared-...-aeb9ee` is still OPEN — no answer in
answers.jsonl.

Item (3) reconfirmed done (writegate backpressure live and
fast-failing). Verify item stays not-done — it is blocked on a human
decision plus host-capacity remediation, not on embed-path work.

New work this pass: broke the FAIL→requeue→dispatch burn loop inside
the verify machinery. `verify-add-bar-post.py` `wake()` now skips
`POST /action do=queue` when the verdict is FAIL **and** the card has
unresolved `requests[]` entries (resolved = status in
{answered, closed}, matching board-api). The verdict comment still
posts daily and now carries a "Re-queue suppressed" line, so evidence
keeps accumulating; PASS / MEASURE-ERROR / resolved-requests keep the
legacy wake, and a card-fetch failure still fails open to queueing.
Deployed copy is the idc03 exec checkout — chaba-repo-sync delivers
the change after merge; no unit or manual install needed. 9 new unit
tests; `tests/mddb/` 40/40 green.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-28 10:08 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:16,limit:16,refused:5438} on the writegate image — refused re-accrued 5438 in ~5.3h since the 04:48 restart under real saturation; watchdog journal signature is fast http=503 ~5s refusals, not blocking handlers. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "10:05 gated-job measurement (trailing 24h, fully post-OPS-3224): queue axis PASS (max 25, 0 violations) but p95 axis FAIL (all-probe p95=10.0s, fail_fraction=0.9958) and restart axis FAIL (12 watchdog restarts = MDDB_CMS_MAX_RESTARTS_PER_DAY cap). Blocker is idc03 host capacity (3x mddbd + jev + doc-archive on 4C/16G, load ~8, mddb-ops host-logs TTL churn) — pending Tony decision on open request ops-3224-gate-cleared-done-12-27-04-23-2-aeb9ee (keep gated verify / amend bar / close on evidence). Gated job stays armed daily 10:00 and self-reports PASS on recovery; FAIL wakes are now suppressed while that request is open. Trail: docs/ssot/jobs/mddb/2026-12-28-mddb-embed-verify-fail-wake-suppression.yml + 2026-12-28-mddb-embed-verify-post-gate-fail-capacity.yml"

## Files changed

- `scripts/mddb/verify-add-bar-post.py` — `get_card()` +
  `unresolved_requests()` helpers; `wake()` gains `verdict`/`card_state`
  params and skips re-queue on FAIL+open-request; main() pre-fetches
  card on FAIL and appends a suppression note to the verdict comment;
  docstring updated.
- `scripts/mddb/embed-verify-gated-post.py` — docstring note that the
  poster suppresses FAIL wakes while requests are open.
- `tests/mddb/test_verify_add_bar_post.py` — new, 9 cases.
- `docs/ssot/jobs/mddb/2026-12-28-mddb-embed-verify-fail-wake-suppression.yml`
  — trail doc (fresh measurements + change record).
- `dispatch-outcome-20261228-100626-remainder-of-mddb-embed-throug.md`
  — this doc.

## Live actions taken

- idc03 board-api: `POST /comment` — pickup note on the spec-gap card.
- idc03 read-only via ssh: uptime/free/vmstat, `systemctl --user cat` +
  `list-timers` for mddb-embed-verify-gated, `/v1/health`, watchdog
  `state.json`. No service, unit, or data changes.
- No new board request — the close-path decision is already open and
  unanswered; a duplicate ask would be noise.

## How to verify

- `python3 -m pytest tests/mddb/test_verify_add_bar_post.py -x -q` →
  9 passed (suppression matrix + fail-open paths).
- After merge + idc03 repo-sync, tomorrow's 10:00 gated fire on a FAIL
  verdict posts the comment with the "Re-queue suppressed" line and no
  `do=queue` action appears in the card comms while the request is
  open. `journalctl --user -u mddb-embed-verify-gated.service` on
  idc03 shows `wake: FAIL verdict + N unresolved request(s) ...`.
- `curl -s http://100.102.134.91:11027/v1/health | jq .writeAdmission`
  → live backpressure counters (item 3 evidence).
- Card comms carry the 10:05 `[verify-bar]` FAIL verdict and the open
  request `ops-3224-gate-cleared-...-aeb9ee`.

lessons:
- "Spec-gap verify loops burn a dispatch per FAIL verdict — suppress the re-queue while a decision request is open; the verdict comment is the durable evidence, a dispatch can only re-declare not-done."
- "board-api's resolved-request set is {answered, closed} — missing status counts as open; mirror that exact check when gating on 'decision pending'."
- "The mddb-embed-verify-gated job's ExecStart points at the idc03 exec checkout, so script fixes self-propagate via chaba-repo-sync after merge — no unit reinstall needed for scripts/-only changes."
- "idc03 capacity picture 10:08: load ~8 (improved from ~9.5) but writeAdmission still saturated 16/16 with 5438 refusals since the 04:48 restart — queue axis stays green (embed pool fixed), write axes stay red until host relief lands."
