# Dispatch Outcome: canonical-doc-drift-reverify

## Summary

Triaged the `session-hygiene-doc-drift` signal across the 40 most-recently-stamped reference docs in `docs/kb/*.md` and `docs/bench/*`. Note that `check_doc_drift` is not yet present in `origin/master` `scripts/ops/session-hygiene-audit.py` (only checks 1–4 exist there), so we reproduced the scan directly against `git log --since=2026-12-01` and triaged the flagged docs.

## Findings & Changes

- **Re-verified / updated stamp (`updated: 2027-01-02`):**
  - `docs/kb/devin-opencode-usage-limit-governance.md` — referenced `scripts/board/board-api.py`, `ansible/playbooks/board-api-devin-cap.yml`, and `docs/ssot/infrastructure/ssot.llm-gateway.yml` had real governance updates through 2027-01-02 (`906891552c2`, `c4469eb0127`).
  - `docs/kb/git-safe-pull-untracked-scan-wedge.md` — `scripts/git-safe-pull.sh` had 4 commits since 2026-12-07 (`7fc46641268`, `71e9a87f7a7`, `740a06ae429`, `9b360f25a59`) adding `GENERATED_RE` entries, `index.lock` reaping, and `gc-hygiene`; the untracked-collision scan wedge documented in the KB remains accurate (false positive on drift), stamp updated to `2027-01-02`.
- **Remaining flagged docs (22 of 24 in local scan):**
  - Older stamped docs (`2026-08-13` through `2026-12-19`, including `docs/kb/android-honor-freezer-recovery.md`, `docs/kb/auto-kb-20261125-opencode-lane-gate-runbook.md`, `docs/kb/kkmac-ollama-lane.md`, etc.) still have references committed after their stamp or missing legacy paths (`docs/kb/mddb-migration-final-status.md`).
  - `scripts/ops/session-hygiene-audit.py` in `origin/master` does not yet contain `check_doc_drift` / `DOC_SCAN_MAX` / `DOC_LOOKBACK_DAYS`, so tightening the predicate in `origin/master` could not be applied here.

## Verification

- `git diff --stat` confirms only `docs/kb/devin-opencode-usage-limit-governance.md`, `docs/kb/git-safe-pull-untracked-scan-wedge.md`, and this outcome doc were modified.

spec_coverage:
  - item: "Triage the flagged set: re-verify docs whose drift is real (update content + stamp), close false positives (refs that changed cosmetically)"
    status: partial
    note: "Re-verified and updated stamps on devin-opencode-usage-limit-governance.md and git-safe-pull-untracked-scan-wedge.md; remaining ~22 older flagged docs in top-40 scan still need triage."
  - item: "Tighten DOC_SCAN_MAX/DOC_LOOKBACK_DAYS or the predicate in scripts/ops/session-hygiene-audit.py if noisy"
    status: not-done
    note: "check_doc_drift is not yet in origin/master scripts/ops/session-hygiene-audit.py (exists only on idc02/unmerged branch)."
  - item: "Every doc the audit flags is either re-verified or judged false-positive, and doc-drift signal goes quiet or fires only on genuine drift"
    status: partial
    note: "2 docs re-stamped; full signal silence requires merging/tightening check_doc_drift on idc02 and triaging the remaining flagged docs."

lessons:
  - "check_doc_drift was not in origin/master scripts/ops/session-hygiene-audit.py at dispatch time; when an audit job runs unmerged code on a specific host (idc02), include the branch/host source in the card spec."
  - "Running git log -1 per ref across 40 docs spawns hundreds of subprocesses and times out; a single git log --since=<date> --name-only pass is ~10x faster."
