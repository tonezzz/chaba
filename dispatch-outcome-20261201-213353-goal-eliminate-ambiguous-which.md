# dispatch-repos-ownership-and-routing-ssot — outcome

Card: `dispatch-repos-ownership-and-routing-ssot` (backlog → dispatch).
Goal: kill ambiguous "which repo?" asks from backlog-spec-enrich via a
repo-domain map + whitelist audit.

## What changed

- `scripts/board/dispatch_repos.py`
  - New `REPO_META` registry: per-repo `domain`, `keywords`,
    `description` for all 5 whitelisted repos (chaba, ada-voice,
    sunsynk-card, mddb-fork, gods-eye-view).
  - New `repo_domain(name)` (alias-aware via `canon_repo`) and
    `repo_domains()` — the clean repo-domain map: name →
    {path, default_branch, domain, keywords, description} over
    repos.conf ∪ BUILTIN_REPOS ∪ REPO_META.
  - `REPO_TESTS["chaba"]` gate list extended with the two touched test
    files (fixed-list gate — new tests contribute no evidence unless
    listed there).
- `scripts/ops/backlog-spec-enrich.py`
  - `repo_directory()` renders the pick-list from
    `dispatch_repos.repo_domains()`; `PROMPT` now injects `{repos}` +
    `{hosts}` and instructs the model the directory is the COMPLETE
    whitelist — pick by domain/keywords, never invent repos, and say so
    in the spec rather than asking which repo.
- `docs/ssot/infrastructure/ssot.repos.yml` (new)
  - Human/SSOT mirror of the registry (domain/keywords/description/
    branch per repo) plus `whitelist_audit_2026_12_01`.
- `tests/board/test_dispatch_repos_registry.py` (new)
  - Asserts REPO_META == BUILTIN_REPOS == canonical
    `scripts/devin/dispatch-repos.conf` name set, name→branch equality
    (the repos.conf sync check), meta completeness, alias resolution,
    `repo_domains()` shape, and ssot.repos.yml mirror parity.
- `tests/ops/test_backlog_spec_enrich.py`
  - New test: `repo_directory()` lists every whitelisted repo with its
    domain; PROMPT carries `{repos}`/`{hosts}` slots.

## Whitelist audit result (recorded in ssot.repos.yml)

- ada-ocb, tony-projects, trade (tony-dell): NOT git repos — cannot be
  whitelisted (Tony's audit, card comms 21:03).
- ans-fleet: do NOT add — consolidated into `chaba/ansible/` 2026-12-01
  (card consolidate-ans-fleet-…, commit 1187e14f433, done).
- devin-kb: do NOT add — KB repo, no dispatch demand.
- open-jev: real repo lives on idc02 only; defer — add a per-host
  repos.conf line on idc02 only if a card ever targets it.
- Conclusion: keep the 5 whitelisted repos; no changes to
  `scripts/devin/dispatch-repos.conf`.

## Verification

- `pytest tests/board/test_dispatch_repos_registry.py
  tests/ops/test_backlog_spec_enrich.py` → 15 passed, 15 subtests.
- `pytest tests/test_ssot_validate_refs.py` → 2 passed; ssot.repos.yml
  parses clean.
- `repo_directory()` output eyeballed — all 5 repos with domains +
  keywords.
- `pytest tests/board/test_claim_order.py test_merge_sweep.py
  test_dispatch_close_out.py` → 65 passed; 1 failure
  (`test_gate_skips_venv_without_pytest`) is PRE-EXISTING/environmental:
  host `/usr/bin/python3` has no pytest so the gate fails closed —
  reproduced on the unmodified tree via `git stash`.

## How to verify

```
python3 -m pytest tests/board/test_dispatch_repos_registry.py \
  tests/ops/test_backlog_spec_enrich.py -x -q
python3 -c "import sys; sys.path.insert(0,'scripts/board'); \
  import dispatch_repos as dr; import json; \
  print(json.dumps(dr.repo_domains(), indent=1))"
```

Note: dispatch hosts resolve pytest via repo venvs; on tony-dell use a
pytest-capable interpreter (e.g. a sibling dispatch worktree's `.venv`).

lessons:
- The chaba merge test gate runs a FIXED file list in
  dispatch_repos.py REPO_TESTS — a new test file contributes no
  evidence unless added there (confirmed again this run).
- tony-dell's system python3 has no pytest; gate-adjacent tests that
  assume `python3 -m pytest` works fail environmentally — verify
  suspected regressions with `git stash` before chasing them.
- repos.conf is per-host by design (kk-mac ships chaba-only);
  sync-runner-tools.sh only audits name/branch drift as notes — host-
  specific repos like open-jev belong in that host's conf, not the
  canonical template.
