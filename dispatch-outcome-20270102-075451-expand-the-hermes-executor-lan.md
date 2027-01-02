# Dispatch outcome — hermes-lane-expansion-eval-admit-bounded-e4923a

Date: 2027-01-02 · Host: idc02 · Branch: dispatch/20270102-075451-expand-the-hermes-executor-lan

## What this dispatch found

The card's core work was already merged by the prior session (branch
`feat/hermes-lane-graduation`, worktree `chaba-wt-hermes-grad`):

- **PR #742** (`9ba90157dce`): `run_bounded()` in
  `scripts/hermes/hermes_lesson_polish_runner.py` — zero-toolset
  `hermes -z -t ""` oneshot, isolated HERMES_HOME, shared
  `kk_mac_executor.verify()` verifier, artifact mirrored under taskdir
  only; `HERMES_TASK_CLASSES` widened in `dispatch_repos.py` +
  `runner-agent.py`; board-api validation picks it up; eval harness
  `scripts/bench/hermes-bounded-eval.py` + `evals/hermes-lane/` corpus.
- **Shadow eval** (`evals/hermes-lane/out/eval-2027-01-01-shadow.md`):
  25 historical kk_mac/devin cards replayed on idc02 — 24/25 first-pass,
  effective 25/25 after one transient CLI `exit=2` retry; ~9s/item.
- **Live canary** OPS-3996 (`task_class=summary`, idc02): passed
  `bounded-live` 1/1 at 2026-01-01 20:56.
- **PR #747** (`d11358ff88b`): Tony-approved promotion — bounded classes
  live-admitted; `finish_hermes_lane` posts the bounded response (≤3000
  chars) to card comms.

Verified live this session: idc03 served checkout carries the widened
`HERMES_TASK_CLASSES` and `chaba-board-api` is active; idc02 taskdirs
show the bounded canary verdict; `tests/board/test_hermes_lane.py`
16+7 pass on this branch.

## What this dispatch changed

- `scripts/hermes/hermes_lesson_polish_runner.py` — docstring was stale
  (claimed `ALLOWED_TASKS={"lesson_polish"}` only); now documents the
  widened set and the bounded-class contract.
- `docs/kb/hermes-lesson-polish-lane.md` — retitled to "Hermes Executor
  Lane", added the bounded-classes section (contract, prompt/artifact
  resolution, deliverable surface, no-auto-route note), the adapted
  admission-gate procedure, the `verify_only` rejection rationale, the
  bounded eval/canary evidence, PR trail #735/#742/#747, and the
  idc02-only host scope.
- Filed follow-up card **`hermes-lane-host-expansion-install-herme-976b04`
  (SYS-4032, queued)**: install hermes + litellm key material on con01
  and tony-omen (both verified to have runner-agent but no hermes
  binary), add `hermes-lane.conf` drop-in, runner-lane.yml scoped apply,
  first bounded canary per host.

## Per-class decisions

- `summary` — **admitted** (live, `bounded-live`), eval evidence above.
- `structured_extract` — **admitted** (live, `bounded-live`), schema-valid
  JSON under the shared kk_mac verifier in eval + contract.
- `verify_only` — **rejected** for the bounded lane: fleet semantics
  require running the card's verify command, which needs a tool surface
  the zero-toolset hermes call deliberately lacks; evidence-in/verdict-out
  collapses into summary/structured_extract. Stays a `claude`-lane class.
  Rationale documented in `docs/kb/hermes-lesson-polish-lane.md`.

spec_coverage:
  - item: "(a) runner support in hermes_lesson_polish_runner.py (task dispatch + artifact contract + verifier)"
    status: done
    note: "run_bounded() merged via PR #742 (9ba90157dce); verified on master + idc02 taskdirs"
  - item: "(b) stage/evidence gate mirroring opencode S0-S5 (jobs_completed counters, review windows, operator attestation escape)"
    status: partial
    note: "Evidence pattern applied as eval stages (frozen corpus replay -> live canary -> Tony-approved promotion, PR #747) and documented as the admission-gate procedure in docs/kb/hermes-lesson-polish-lane.md; no persistent stage.json/jobs_completed machine — bounded classes are terminal (no S3-S5 surface). If Tony wants the full counter machinery for future classes, that is new work."
  - item: "(c) board-api executor validation update (HERMES_TASK_CLASSES in dispatch_repos.py + board-api.py)"
    status: done
    note: "HERMES_TASK_CLASSES={lesson_polish,summary,structured_extract} in dispatch_repos.py:488 + runner-agent.py:463; board-api.py:4911 validates; verified live on idc03 served checkout (active)"
  - item: "(d) host expansion to con01/tony-omen once idc02 proves the widened classes"
    status: not-done
    note: "idc02 proof exists (eval 25/25 + canary + live admit) but con01/tony-omen have no hermes binary (verified via ssh 2026-01-02); install+enable is remote deploy work — filed as SYS-4032 (hermes-lane-host-expansion-install-herme-976b04), queued"
  - item: "EVAL DESIGN: replay N historical summary/structured_extract cards through hermes on idc02 in shadow mode, score vs kk_mac/devin outcomes"
    status: done
    note: "25-card corpus replay, evals/hermes-lane/out/eval-2027-01-01-shadow.md committed via PR #742"
  - item: "possibly verify_only"
    status: done
    note: "evaluated and rejected with documented rationale (no tool surface for verify semantics) — docs/kb/hermes-lesson-polish-lane.md 'verify_only — evaluated, rejected'"
  - item: "Done when: >=2 widened classes admitted with eval evidence in the card, or a documented rejection per class"
    status: done
    note: "summary + structured_extract admitted live with eval evidence in card comms + committed eval report; verify_only documented rejection"

## How to verify

- `git log origin/master --oneline | grep -E "9ba9015|d11358f"` — both merges present.
- `grep -n "HERMES_TASK_CLASSES" scripts/board/dispatch_repos.py` — widened set.
- `python3 -m pytest tests/board/test_hermes_lane.py -x -q` — 16 passed.
- Card comms on `hermes-lane-expansion-eval-admit-bounded-e4923a` carry the eval + canary + promotion trail; follow-up SYS-4032 carries host expansion.

lessons:
  - Re-dispatched card whose work already merged upstream: verify live state (served checkout + taskdirs + tests) instead of re-implementing — the remaining value was doc-drift repair + follow-up carding.
  - docs/kb/hermes-lesson-polish-lane.md drifted stale within a day of the class widening — KB docs describing ALLOWED_TASKS/contract sets need a same-PR update rule.
  - Host expansion for executor lanes is gated on binary install + secrets provisioning, not just the ansible drop-in — check `command -v <bin>` on target hosts before scoping the work.
