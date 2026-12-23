# Dispatch outcome — devin-session-audit-coverage (2026-12-08)

Card: `devin-session-audit-coverage` (AUD-2023). Branch
`dispatch/20261208-205111-in-the-devin-session-audit-ski`, commit
`9151868076b` — committed in the worktree, NOT pushed (per dispatch rails).

## What changed

- **`scripts/devin/devin-session-audit-coverage.py`** (new, +266): computes
  the AUD-2023 coverage triple mechanically. Window = summaries
  `~/.local/share/devin/cli/summaries/history_*.md` with mtime >
  `session-audit-marker` (ISO or epoch; absent/unparsable → last 24h, same
  rule as the skill). `sessions_with_capture_evidence` = grep heuristic
  (`lesson|kanban|card|ssot|focus-inbox|commit|dispatch-outcome|report-|cms-page`)
  over each summary. `--record` appends one JSONL row to
  `~/.local/share/devin/session-audit-coverage.jsonl` (the capture-metrics
  input). `--audited N` declares the honest read count — without it a
  recorded row stores `sessions_audited: null` instead of fabricating full
  coverage. `--selftest` + env overrides for fixtures.
- **`scripts/chaba/capture-metrics.py`** (+96): new "Devin session-audit
  coverage" signal reading the JSONL ledger — latest triple, audit_runs,
  evidence_ratio min/mean; `unmeasurable` + proposal until the first
  recorded audit. Summary table shows the triple inline.
- **`.devin/skills/devin-session-audit/SKILL.md`**: step 8 now names the
  script — pre-audit view, post-audit `--record --audited <n>`; ledger path
  documented; CMS report emit step unchanged.
- **`docs/ssot/jobs/session-summary/2026-12-08-devin-session-audit-coverage.yml`**:
  job trail (goal/delivered/verify).

## Result / verification

- `python3 scripts/devin/devin-session-audit-coverage.py --selftest` → ok
- Live run: window since marker 2026-11-20 → `sessions_in_window=154`,
  `sessions_with_capture_evidence=154` (ratio 1.0 — heuristic is a floor;
  <0.5 sustained is the regression signal per SKILL.md).
- `capture-metrics.py --self-test` → 21/21 passed; render verified both
  `unmeasurable` (no ledger) and `measured` (fixture ledger) states.
- `ssot.focus.sessions.yml` deliberately not used — it is a per-focus log,
  not a metrics sink; the JSONL ledger is the card's "capture-metrics input"
  half of the either/or.
- The real ledger starts empty by design: the next devin-session-audit run
  seeds it via `--record`. Did NOT write `~/.local/share` from this dispatch
  (outside-worktree writes are rejected in this mode).

## How to verify

```
python3 scripts/devin/devin-session-audit-coverage.py --selftest
python3 scripts/devin/devin-session-audit-coverage.py            # live triple
python3 scripts/chaba/capture-metrics.py --self-test
```

lessons:
- YAML job-trail files: `: ` inside plain scalars in block sequences breaks
  parsing — quote multi-clause notes items.
- capture-metrics.py flag is `--self-test` (hyphen), not `--selftest`.
- Ledger-writing scripts should treat an undeclared audit count as null,
  not default to in_window — otherwise the metric silently claims coverage
  nobody performed.
