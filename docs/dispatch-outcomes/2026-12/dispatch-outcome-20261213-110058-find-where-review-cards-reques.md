# Dispatch outcome — ssot-card-schema-producer-fields

## What changed

Commit `5e2cedd819b` on `dispatch/20261213-110058-find-where-review-cards-reques`
(16 files, +191/-21). Producer-level fixes so the ssot-optimize card-schema
warnings stop being emitted at the source:

**review_kind default for column=review cards**
- `scripts/board/board-api.py` `do_create`: `column=review` stamps
  `review_kind: verify` when neither `review_kind` nor `auto_done_when` is
  declared (explicit values win; `auto_done_when` alone satisfies the gate
  so no kind is stamped over it).
- `do_verify_close`: same default on the verify-fail → review path.
- `merge-sweep.py` (both hold paths), `reconcile-local-conflicts.py`
  (YAML fallback), `review-digest.py` (creation template, `triage`) —
  same stamp, same `auto_done_when` guard. `do_move`/`do_finish` and
  `kanban-dispatch.py` already stamped it.

**suggested for requests**
- `board-api.py` `do_request`: when `suggested` is absent and exactly one
  option is marked recommended — dict `recommended: true` or ★ in the
  option's id/label (the merge-sweep/answer-sweep convention) — the marked
  option is recorded as `suggested` (`id — label` composite for dicts).
  Zero/multiple marks stay unset on purpose: the gate warning remains the
  nudge to record a real recommendation.
- `lab-review-sweep.py`: `suggested: extend` (every answered lab-review to
  date picked extend — the non-destructive defer).
- `approve-ask.py`: default approve/hold menu now sends `suggested:
  approve`; custom `--options-json` menus stay unset unless `--suggested`.
- `runner-agent.py` `_raise_input_request`: `suggested: answer`.
- Dispatch rails teach the contract: `dispatch_task.py` TASK_RAILS and
  `runner-agent.py` RAILS request examples now include `options` +
  `suggested`, and document the recommended-option auto-derive.
- `board-cli.py request`: new `--suggested` flag.
- `card-pipeline.py` `FileSink.request`: `options: [proceed, hold]`
  parity with `ApiSink`/the board-api door (was writing buttonless
  requests).

**Docs**: `docs/ssot/kanban/ssot.kanban.yml` — `review_kind`,
`requests[].options`/`suggested`, and the `/request` endpoint entries now
document the auto-defaults, the `recommended: true` option mark, and the
gate's role as the reminder for unmarked requests.

**Live card fixes** (the 3 cards tripping the gate at dispatch time):
- `mddb-mcp-9000-fronts-primary-11023-chaba-569c59`: `review_kind: decide`
  (judgment call for Tony) + `suggested: proceed` on the re-delete ask
  (its own text recommends delete-now).
- `omen-root-fs-28g-deleted-open-devin-files`: `suggested: proceed` (★A).
- `gold-lab-news-sentiment-v2`: `suggested: hold` (ask recommends
  revisiting post-coverage ~2027-01 — don't act now).
- `reports/SSOT_OPTIMIZATION_WARNINGS.json`: surgically added the
  `kasset-recon-harvest` data-isolation entry — pre-existing master debt
  (card file identical on origin/master, absent from master's baseline);
  full regenerate was rejected because this worktree is 24 commits behind
  and a stale-tree baseline would un-accept unrelated warnings.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`
  (includes new assertions for suggested auto-derive — ★ string, ★ dict
  label, `recommended: true`, ambiguous/unmarked stay unset, explicit
  wins — and do_create review_kind stamping). Also fixed a pre-existing
  selftest failure: click-approve fixtures needed `spec:` after the
  specless-answer-gap guard landed.
- Live loopback test (`BOARD_API_PORT=18799` against the worktree):
  `POST /card column=review` → card YAML has `review_kind: verify`;
  `POST /request` with `recommended: true` dict option → `suggested:
  "choco — Chocolate"`; ★ in string option → verbatim suggested; explicit
  `suggested` preserved. Test card + its 2 auto-commits were fully
  reverted (`git reset --mixed`, file deleted, `.ref-seq`/render-state
  restored).
- `node scripts/ssot-optimize.mjs && node scripts/ssot-optimize-gate.mjs`
  → `95 warning(s), all covered by baseline` — zero new warnings.
- Pre-commit SSOT validation + optimize gate passed on commit.
- `runner-tooling.manifest.json` sha256 bumped for runner-agent.py in the
  same commit (pin contract).

## Notes / how to verify

- Producer map covered: board-api (`/card`, `/request`, `/action move`,
  finish, verify-close), kanban-dispatch, merge-sweep, answer-sweep
  (already compliant), lab-review-sweep, review-digest,
  reconcile-local-conflicts, approve-ask, runner-agent, dispatch_task
  rails, board-cli, card-pipeline, deploy-preflight (already compliant).
- Requests with genuinely no recommendation still emit no `suggested` —
  by design; the gate warning is the nudge.
- The three patched live cards union-merge cleanly (additive keys only).

lessons:
- board-api auto-commits every write to the checkout it serves — a
  "local test" POST /card created real commits in the worktree; reset
  --mixed + delete the card file + restore .ref-seq/render-state to undo.
- ssot-optimize-gate normalizes digits in warning text (line counts don't
  matter) but reads baseline from the INDEX — `git add` the warnings file
  before the gate sees a hand-edited baseline.
- Editing scripts/board/runner-agent.py requires bumping its sha256 in
  scripts/devin/runner-tooling.manifest.json in the SAME commit or
  pre-commit blocks.
- lab-review requests bypass board-api (atomic_dump_card) — API-side
  auto-derive can't reach them; they need explicit `suggested`.
- board-api --selftest had a pre-existing failure (click-approve fixtures
  missing `spec:` vs the specless-answer-gap guard) — fixed in passing.
