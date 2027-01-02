# Dispatch outcome — iteration-ci-failure-catalog-source-gh-r-c3a4ab (attempt 2)

## What I found

The card's core decision was already made and merged before this
dispatch: Option A (`gh run list`) shipped as PR #724 —
`_collect_ci_failures()` in `scripts/board/dispatch_iteration.py` turns
failed master workflow runs into `ci:<runId>` ci-finding items with
would-card/observe verdicts and streak+carded dedupe. Attempt 1
(tony-omen, 2027-01-02 00:34) exited 1 without leaving changes; this
run verified state and closed the two real gaps that kept the done-when
from holding on the canonical ledger.

**Gap 1 — signal dead on idc03 (the canonical shadow ledger).** gh was
installed user-locally at `~/.local/bin/gh` on idc03 (authed via
`~/.config/gh`, valid token — verified `api.github.com/user` = 200) but
the systemd user default PATH lacks `~/.local/bin`. Every 5-min
`dispatch-iteration-shadow` tick recorded
`ci_failures={ok:false, error:"missing binary: gh"}` — confirmed in
iterations.jsonl iteration 342. tony-dell's dry-run tick was fine
(gh is apt-installed at `/usr/bin/gh`; its ledger already shows
`ci_failures ok:true`).

**Gap 2 — lookback window unreachable.** The collect used unfiltered
`gh run list --limit 30`; at ~20 runs/h on chaba master that window is
~1.5h, so the 72h `CI_MAX_AGE_H` intent was dead code and failures
during any gh outage aged out permanently (idc03's gh was broken ~21h;
yesterday's failure cluster is already beyond even a 400-run window).

## What changed (3 commits on dispatch/20270102-125714-ops-3866-follow-up-the-dispatc)

- `f909eff` — `docs/ssot/infrastructure/ssot.jobs.yml`: env PATH pin
  for `dispatch-iteration-shadow` (`/home/tony/.local/bin` prepended to
  the user default; literal path because systemd `Environment=` does
  NOT expand `%h` — verified empirically). Re-rendered
  `systemd/generated/idc03/dispatch-iteration-shadow.service`.
- `507093b` — job note updated (3 gh calls/tick).
- `4d23aef` — `dispatch_iteration.py`: `_collect_ci_failures` now runs
  one `gh run list --status <conclusion> --created >=<cutoff>` per bad
  conclusion (failure, timed_out, startup_failure), merges by
  `databaseId`, sorts newest-first, tolerates partial call failures.
  `CI_RUN_LIMIT` 30→50 per status. New unit test
  `test_collect_per_status_calls_merge_and_dedupe`.

## Live verification

- Installed the rendered unit on idc03
  (`~/.config/systemd/user/` + `daemon-reload`) — post-merge
  jobs-units-converge is byte-identical/no-op.
- `systemctl --user start dispatch-iteration-shadow.service` →
  ExecMainStatus=0; ledger iteration 343:
  `ci_failures={"ok":true,"failed_runs":0}` (CI green right now —
  correct).
- New collect code run live on idc03 via /tmp copy:
  `ok:true, repo:tonezzz/chaba, 50 runs`, oldest 2026-12-31T23:52:46Z
  — full 72h window vs 0 reachable before.
- `python3 -m unittest tests.board.test_dispatch_iteration.CiFindings`:
  9/9 OK. (2 `AuditFindingSubline` errors pre-exist on master —
  unrelated; no Python changed in the env/unit commit.)
- Trail doc: `docs/ssot/jobs/infrastructure/2027-01-02-iteration-ci-failure-source-path-fix.yml`.

## Job-card install evidence (touched ssot.jobs.yml + generated unit)

- Committed unit: `systemd/generated/idc03/dispatch-iteration-shadow.service`
  carries the `Environment="PATH=..."` line.
- Live: unit installed on idc03, `dispatch-iteration-shadow.timer`
  active/waiting (unchanged, 5-min cadence), manual service run
  rc=0 at 2027-01-02T13:01:48+07:00 with `ci_failures ok:true` in the
  ledger — first-run evidence captured.
- The per-status collect code activates when the dispatch branch
  merges and idc03's served checkout pulls (kanban-commit ~15min) —
  until then the old collect still catches fresh failures inside its
  ~1.5h top-30 window, so the done-when holds throughout.

spec_coverage:
  - item: "DECISION NEEDED — pick signal source A (gh run list) vs B (board-api /ci-failures)"
    status: done
    note: "Option A chosen and merged as PR #724 (prior session, card comms 2027-01-01 16:00); this dispatch verified + hardened it."
  - item: "consumer side: map failed runs to ci-finding items (workflow, head_sha, conclusion, url) -> would-card verdicts"
    status: done
    note: "catalog() emits ci-finding with all four fields + created_at/age_days/carded; decide() -> would-card uncarded, observe carded (tests/board/test_dispatch_iteration.py CiFindings, 9/9 pass)."
  - item: "dedupe by run id across ticks"
    status: done
    note: "item id ci:<databaseId> is stable; prior-verdict streak carries it and carded-detection (run url/id in card corpus) flips repeat sightings to observe; merge/dedupe unit test added."
  - item: "ansible-lint failures could additionally route to would-run-playbook remediation"
    status: not-done
    note: "Optional ('could') — no workflow-name special-casing in decide(); all ci-findings get the generic would-card verdict. Named in trail doc followups."
  - item: "Done when: failed master-branch workflow runs appear as ci-finding items in iterations.jsonl within one tick of failing, with a would-card verdict, and no duplicate items across ticks"
    status: done
    note: "idc03 shadow tick now collects (ci_failures ok:true, rc=0, 5-min cadence = within one tick); would-card verdict path tested; per-run-id dedupe verified. Full 72h backfill lands when the per-status collect merges + served checkout pulls."

lessons:
  - "gh/CLI tools installed to ~/.local/bin are invisible to systemd user services — the user-manager default PATH lacks ~/.local/bin; pin env PATH in ssot.jobs.yml (literal path, %h does NOT expand in Environment=)."
  - "gh run list --limit N windows over ALL workflow runs (~20/h on chaba master) — any lookback beyond ~1-2h needs server-side --status/--created filters, one call per conclusion."
  - "gh run list --created requires the comparator form '>=<ISO8601>'; a bare date silently returns []."
  - "systemd-run --user -p 'Environment=PATH=%h/...' is a 5-second empirical check for specifier expansion — don't trust docs memory."
