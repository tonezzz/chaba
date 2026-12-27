# Dispatch outcome — ops-loop-closure-batch

**Card:** ops-loop-closure-batch · **Branch:** dispatch/20261220-022755-tony-approved-batch-chat-2026- · **Commit:** 4584accc772 (17 files, +856/−68) · **Attempt:** 2 (attempt 1 died in a 4s startup crash on tony-omen; this run executed on mn01)

## What changed

All three Tony-approved loop-closure fixes landed in one commit, merged `origin/master` (122 commits) cleanly first — zero file overlap.

### FIX 1 — auto-arm follow-ups (chose option a)

`/card` create in `scripts/board/board-api.py` now defaults `queue=true` when the filing is `from=devin` + lands in `backlog` + carries a non-empty `spec:` and the caller didn't pass `queue`. Explicit `queue:true/false` honored verbatim; spec-less cards never auto-arm (specless-queue guard reused); `tony`/`ada`/`chaba` filings keep the explicit contract. A "auto-armed at create" chaba audit comm lands only if the card actually stays queued (a manual classification inside `_apply_classify_at_queue` parks it `idle` instead). The two daemons that post `from=devin` with spec — `scripts/devnest/opencode_session_audit.py`, `scripts/ada/session-audit.py` — got explicit `queue:false` opt-outs so their triage filings stay unarmed. `TASK_RAILS` in `dispatch_task.py` teaches future dispatches the contract. Contract documented in `docs/kb/board-api-write-door.md`.

### FIX 2 — coverage digest line

`scripts/report-delivery-digest.py` now calls `event-coverage.py --json` via subprocess (never recomputes) and renders a ~4-line standing table — stage split, verdict split, cataloged-not-studied size + top classes — in every digest. `report-ledger-nightly` (idc03, 07:45) gained a first exec step regenerating `docs/ssot/generated/event-coverage.yml`; the generated systemd unit was re-rendered (`render-jobs.py --host idc03`, check: OK 557 jobs). Posts now fire on new deliveries OR a `coverage_sig` move (sha1 over stage/verdict counts + backlog/orphan lengths, stored in digest state) — event-driven, and the `/publish` idempotency key includes the sig so a coverage-triggered post can't be deduped against a same-day delivery post. KB note in `docs/kb/report-request-ledger.md`.

### FIX 3 — classifier kw precision

`_kw_hit` in `dispatch_repos.py` + vendored `runner-agent.py` (lockstep, manifest sha256s bumped) is now word-boundary with `*` as the deliberate word-prefix stem marker (`diagnos*`→diagnose, `report*`→reports); trailing non-word chars keep prefix semantics (`docs/`). New `_manual_kw_hit` wraps it for the manual lane — plain kws word-boundary, regex-wildcard entries (`restore.*macbook`) keep pattern semantics (previously dead under substring matching, now live). `RESEARCH_LANE_EXEMPT_TAGS = {lab, research, event-study, anomaly}` exempts study cards from manual keywords entirely. Free_lane/devin kw lists swept for the same substring hazard (`gui`→guide, `install`→installed, `plan`→airplane, `try`→country all gone). Verified: unpinned `lab-fx-intervention-gold-politics` → `('devin','fallback',0.20)`; genuine spend titles (`buy hw`, `hardware rotation`, `costs money`, `restore macbook`) still → manual.

## Verification

- `pytest tests/board/test_codemod_lane_gate.py test_queue_time_classify.py test_queue_starvation.py test_report_delivery_digest.py` — **130 passed** (incl. new `ManualKwPrecisionTest` ~8 cases replaying the gold-buying spec + hazard sweep, `CreateAutoArmTest` 8 cases, digest coverage tests)
- `pytest test_runner_tooling_contract.py test_executor_contract.py` — **161 passed + 17 subtests** (manifest sha256 gate)
- `python3 scripts/board/board-api.py --selftest` — **selftest ok** (incl. new auto-arm asserts)
- `python3 scripts/render-jobs.py --host idc03 --check` — OK 557 jobs, 8 hosts
- Digest smoke: real `event-coverage.py --json` → coverage table renders, ledger URL stays last line

## Job-card caveat

This card touches `ssot.jobs.yml` (`report-ledger-nightly` exec list) + the committed generated unit. Per the job-card rule, "merged to master" is not done — the unit installs via `jobs-units-converge` on idc03, and live verification is the next 07:45 nightly run (first `event-coverage.yml` regen + coverage table in the digest post). The card's `done_when`/`auto_done_when` carries no `service_active:` check for this — flagged here per the close-out contract; kanban-act may hold in review until the timer fires.

Trail doc: `docs/ssot/jobs/kanban/2026-12-20-loop-closure-batch.yml`

```yaml
spec_coverage:
  - item: "FIX 1 — auto-arm automation-filed follow-ups (pick ONE of a/b/c, document choice, don't auto-queue specless)"
    status: done
    note: "Option (a) implemented at the /card door — from=devin+spec+backlog defaults queue; specless guard reused; queue:false opt-outs on the two devin-posting daemons; contract in docs/kb/board-api-write-door.md + TASK_RAILS; CreateAutoArmTest 8 cases."
  - item: "FIX 2 — coverage counts as standing section in nightly delivery digest, reuse generator"
    status: done
    note: "report-delivery-digest.py renders event-coverage.py --json output as a standing table; report-ledger-nightly regenerates event-coverage.yml nightly; posts on coverage_sig moves. Live first-run pending next 07:45 idc03 timer after jobs-units-converge installs the unit."
  - item: "FIX 3 — classify_lane kw precision: word-boundary + context for spend kws AND/OR research-tag exemption; regression test replaying gold-buying; sweep other kw lists"
    status: done
    note: "Both layers landed (word-boundary via _kw_hit/_manual_kw_hit + RESEARCH_LANE_EXEMPT_TAGS); ManualKwPrecisionTest replays the OPS-2691 spec; all lane kw lists swept for substring hazards; runner-agent.py lockstep + manifest bumped."
  - item: "Done-when: all three fixes landed with tests; OPS-2688-class gap can't recur silently; digest shows coverage section; classifier regression passes; docs/kb note"
    status: done
    note: "130+161 tests green, selftest ok; auto-arm audit comm + TASK_RAILS bullet close the silent-gap class; two KB docs updated."
```

lessons:
  - "/card's `from` actor can't distinguish a dispatch from an interactive Devin session — both post `from:devin`; daemons posting devin+spec need explicit `queue:false` after a create-default change or they silently change behavior."
  - "Substring-matched lane keywords die twice: once on mid-word hits ('buy'->'buying') and once on dead regex entries ('restore.*macbook' never matched under substring semantics) — word-boundary + explicit `*` stem marker + preserved-regex path fixes both at once."
  - "Vendored classifier copies (runner-agent.py) + runner-tooling.manifest.json sha256 must move in the SAME commit as dispatch_repos.py edits — test_runner_tooling_contract gates on it."
  - "board-api --selftest takes ~4min and prints alarming LOCK-HOLD-ALERT/outbox noise mid-run — that's fixture output, 'selftest ok' at the end is the verdict."
  - "Adding an exec step to an existing ssot.jobs.yml job only changes future runs after jobs-units-converge reinstalls the generated unit — declare the install dependency in the outcome or the card looks unverified."
