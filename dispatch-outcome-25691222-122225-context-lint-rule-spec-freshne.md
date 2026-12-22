# Dispatch outcome — kanban-spec-freshness-scheduled-sweep

Card: `kanban-spec-freshness-scheduled-sweep` (KNB-2997)
Branch: `dispatch/25691222-122225-context-lint-rule-spec-freshne`
Commit: `79bd6f34353` — "kanban: spec-refs-sweep job — weekly spec_freshness evidence + mjs done-exemption" (8 files, +641/-6)

## What changed

- **`scripts/ops/spec-refs-sweep.py`** (new) — sweep driver. Lazy-loads
  `scripts/spec-refs-verify.py` via importlib (same pattern as
  `board-api._spec_refs_mod`), builds the declared-truth corpora once,
  walks `docs/ssot/kanban/cards/*.yml`, and selects exactly the
  lint-flagged set: live column (backlog/doing/review/lab) + infra refs
  in spec/brief + `spec_verified` missing or older than
  `config.spec_freshness_days` (90d). Per flagged card it POSTs
  `/comment` (from `chaba`):
  `spec-refs-verify YYYY-MM-DD: N refs, X ok, Y stale, Z missing [VERDICT]`
  + unresolved-ref detail + stamp pointer. One summary comment per run
  lands on the standing digest card **`spec-refs-sweep`** (auto-created
  review/triage via `/card`, reopened if closed — fix-guard's
  merge-fix-guard pattern). **It never stamps `spec_verified`, never
  moves cards, never edits YAML** — board-api is the only write door.
  Resilience: 0.4s write spacing, 4x retry on lock saturation, abort
  after 3 consecutive transport failures, `--dry-run`/`--limit`/
  `--corpus`/`--api-base`.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — new job
  `spec-refs-sweep`: idc03, systemd, `on_calendar: Mon *-*-* 06:30:00`,
  persistent, timeout 20m, cwd/exec on the served checkout
  (`%h/CascadeProjects/chaba-tony-dell` — writer tree = freshest cards),
  `emit_run: true`, `condition_path` gates the unit until the script
  lands post-merge.
- **`systemd/generated/idc03/spec-refs-sweep.{service,timer}`** +
  **`docs/ssot/generated/jobs.idc03.yml`** — rendered artifacts
  (`render-jobs.py --check`: OK 565 jobs, 8 hosts).
- **`docs/ssot/jobs/kanban/2026-12-22-spec-refs-sweep.yml`** — job doc
  (decision record, semantics, verification, install notes).
- **`scripts/ssot-validate-all.mjs`** — `kanban_schema_lint`
  spec_freshness now exempts `column: done`, parity with
  `card_schema.py`. **Finding:** PR #386 exempted only the write door;
  the CI lint kept warning on ~350 done-column cards. The card's "401
  warnings, done exempt" premise was half-wrong — the true live baseline
  was 58. Post-fix: spec_freshness warnings **408 → 58**, zero on done
  cards, 0 errors / 188 total warnings.
- **`tests/ops/test_render_jobs.py`** — `RenderedUnits` now skips
  `enabled:false` jobs. Pre-existing gate failure: `embed-lane-banks`
  was retired 2026-12-20 (`enabled:false` renders no units by design)
  but stayed in the test's MIGRATED table. 44/44 pass now.

## Result / verification

- **Real run executed** from this worktree against live board-api:
  `python3 scripts/ops/spec-refs-sweep.py --live` →
  `58 flagged, 58 evidence comments, 0 failed, summary -> spec-refs-sweep`.
  Verified on the board: digest card `spec-refs-sweep` created in
  review/triage with the 12:32 summary comment; per-card evidence
  confirmed on `embed-path-boot-persistence-ada-memory-s-e962c1`
  (`[MISSING] unit embed-probe.service`).
- First-run numbers: 252 live cards scanned, **58 flagged**, 125 refs —
  124 ok / 0 stale / **1 missing** (`embed-probe.service` on
  `embed-path-boot-persistence-ada-memory-s-e962c1`, triage-flagged in
  the summary, NOT stamped).
- `node scripts/ssot-validate-all.mjs`: 0 errors, all files valid.
- `python3 -m pytest tests/ops/test_render_jobs.py`: 44 passed.

## Owner-shape decision (spec item 1)

Option **(a)** — a declared `ssot.jobs.yml` job — chosen over folding
into an existing digest or a weekly reminder card: the sweep needs the
served checkout's freshest card tree plus board-api write access (both
already true on idc03), and a dedicated job keeps cadence, `emit_run`
telemetry, and failure backoff independent of digest-job health.
Summary lands as comms on the `spec-refs-sweep` digest card — reviewable
on the board, no new card per flagged card.

## Install status — PENDING post-merge (no `auto_done_when` on card)

This card carries **no `auto_done_when` checks**, so per dispatch rails
this is stated plainly: the timer is **declared + rendered + committed**
but **not yet installed** — dispatch close-out does not install units,
and installing on idc03 is a prod change outside dispatch rails. The
standard lane owns it: once merged and the served checkout syncs,
`ansible-converge-check` → `jobs-units-converge.yml` (idc03, auto-apply
whitelist) copies `systemd/generated/idc03/spec-refs-sweep.*` into
`~/.config/systemd/user` and enables the timer — or manually
`scripts/render-jobs.py --host idc03 --ids spec-refs-sweep --install`
on idc03. `condition_path` keeps the unit inert until
`scripts/ops/spec-refs-sweep.py` lands on `chaba-tony-dell`, so early
install is safe. First scheduled fire: Mon 2026-12-29 06:30 +07
(RandomizedDelaySec=5min, Persistent catch-up). The first real run
already happened manually (above), so the mechanism is proven
end-to-end; only the cadence wiring remains.

spec_coverage:
  - item: "1. Decide owner shape — recommend (a) scheduled ssot.jobs.yml job, digest via comms not per-card cards"
    status: done
    note: "spec-refs-sweep declared on idc03 (Mon 06:30); per-card evidence comments + one summary on standing digest card spec-refs-sweep — no card-per-card."
  - item: "2. Sweep must NOT auto-stamp; output = per-card evidence comment 'spec-refs-verify YYYY-MM-DD: N refs, X ok, Y stale, Z missing' + summary"
    status: done
    note: "script posts exactly that line (+verdict/unresolved detail/stamp pointer); zero spec_verified writes anywhere — verified live."
  - item: "3. Stale/missing refs flagged in summary for triage, not silently stamped"
    status: done
    note: "summary lists verdict_bad cards with unresolved refs (1 this run: embed-probe.service); nothing auto-stamped."
  - item: "4. Add job to docs/ssot/jobs/, register in generated/jobs.*.yml, wire timer, verify one real run produces evidence lines"
    status: partial
    note: "job doc + ssot.jobs.yml + rendered units + jobs.idc03.yml committed; real run produced 58 evidence comments + summary rc=0. 'Wire the timer' = declared+rendered; install is post-merge via jobs-units-converge (documented above) — dispatch cannot install prod units."
  - item: "Done when: scheduled sweep runs on cadence, emits evidence for every live spec_freshness-flagged card, summary lands somewhere reviewable, zero auto-stamps, ssot-validate clean"
    status: partial
    note: "Evidence+summary verified for all 58 flagged cards; zero auto-stamps; ssot-validate 0 errors. 'Runs on cadence' pending first timer fire (Mon 06:30) after post-merge install — condition_path + Persistent make the gap safe."

lessons:
  - "The '401 spec_freshness warnings' figure was inflated ~7x: PR #386 exempted done-column cards only in card_schema.py (write door); ssot-validate-all.mjs kanban_schema_lint never got the exemption and kept warning on ~350 done cards. When a lint exists in two places (CI + write door), check BOTH got the rule change — card_schema.py and the mjs lint are separate implementations of the same contract."
  - "tests/ops/test_render_jobs.py MIGRATED table goes stale on job retirement: enabled:false renders no units, so RenderedUnits tests must skip disabled jobs — embed-lane-banks (retired 2026-12-20) failed the pre-commit gate for 2 days unnoticed."
  - "Job docs under docs/ssot/jobs/<domain>/ are validated by the pre-commit SSOT check — plain-scalar YAML keys containing { } break parsing; quote multi-word keys."
  - "For card-state sweeps on idc03, run against %h/CascadeProjects/chaba-tony-dell (served/writer checkout) not the exec checkout — kanban-commit makes it the freshest card tree; pair with condition_path so the unit is inert until the script syncs post-merge."
  - "spec-refs-sweep posts ~1 comment per flagged card per week via board-api /comment from=chaba — deliver_comment only pushes ada|tony comments to running sessions, so bulk chaba comments are safe (no session echo, no TG)."
