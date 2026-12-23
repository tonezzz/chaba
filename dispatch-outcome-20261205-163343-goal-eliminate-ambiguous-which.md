# dispatch-repos-ownership-and-routing-ssot — outcome

## What changed

- `scripts/board/dispatch_repos.py`
  - New `REPO_META` registry: canonical name → {domain, description,
    keywords} for all 5 whitelisted repos (chaba=infra-ops,
    ada-voice=voice-assistant, sunsynk-card=home-assistant,
    mddb-fork=data-memory, gods-eye-view=geospatial-viz). Keywords are
    word-boundary routing hints for `_kw_hit`; deliberately excludes
    bare "ada" (every chaba card mentions Ada).
  - New `repo_domains()`: clean repo→domain map covering repos() +
    BUILTIN_REPOS + REPO_ALIASES; aliases inherit canonical meta;
    unknown repos.conf names surface as `unclassified` instead of
    disappearing.
  - `REPO_TESTS["chaba"]` gate command now includes the new
    `tests/board/test_dispatch_repo_domains.py` (fixed file list — a
    new test file contributes no merge-gate evidence unless added).
- `scripts/ops/backlog-spec-enrich.py`
  - Imports `dispatch_repos` (optional), new `repo_pick_list()` renders
    the domain map into the prompt via a `{repo_list}` placeholder —
    replaces the hardcoded bare-name repo list.
  - Prompt now forbids repo-choice asks outright: "pick the repo
    yourself from this domain map — never ask which repo"; "Repo
    choice is NOT a valid ask".
- `docs/ssot/infrastructure/ssot.repos.yml` (new)
  - Human/audit mirror of the registry + `whitelist_audit:` recording
    the candidate audit and the repos.conf sync check.
- `scripts/devin/dispatch-repos.conf`
  - Added the `ada-pi` legacy alias line — installed copies on con01
    (and presumably other hosts) already carried it; the canonical
    file had drifted.
- `scripts/devin/devin-dispatch.sh`
  - `_load_repos` bash fallback gained `gods-eye-view` + `ada-pi`
    (it was missing both — third copy of the whitelist, previously
    stale).
- `scripts/devin/runner-tooling.manifest.json`
  - sha256 pins bumped same-commit for `dispatch_repos` and
    `devin_dispatch` (contract: pinned tools must update pins
    atomically — this is what blocked attempt 1's checkpoint).
- `tests/board/test_dispatch_repo_domains.py` (new)
  - Covers: map completeness vs whitelist+aliases, full meta on
    whitelisted repos, alias inheritance, keyword self-hit +
    non-generic guard, unclassified fallback, enrich pick-list/prompt
    contract, repos.conf + bash-fallback sync.

## Whitelist audit verdict (recorded in ssot.repos.yml)

- ada-ocb, tony-projects, trade: NOT git repos on tony-dell (Tony's
  2026-12-01 audit) — cannot be whitelisted.
- open-jev: a model-serving lane on idc02, not a repo.
- ans-fleet: real repo but consolidated into chaba/ansible — not added.
- devin-kb: real repo, knowledge base not dispatch work — not added.
- Whitelist stays at the 5 repos + ada-pi alias.

## Verification

- `pytest tests/board/test_dispatch_repo_domains.py
  tests/ops/test_backlog_spec_enrich.py
  tests/board/test_runner_tooling_contract.py` → 33 passed.
- Full chaba REPO_TESTS merge-gate command (incl. the new test file)
  → 439 passed in ~3min on con01.
- `ssot.repos.yml` parses as YAML.
- repos.conf sync: con01 installed copy now matches canonical modulo
  the (now-added) ada-pi line; bash fallback parity asserted by test.

## How to verify later

- `python3 -c "import sys; sys.path.insert(0,'scripts/board');
  import dispatch_repos as d; import json;
  print(json.dumps(d.repo_domains(), indent=1))"`
- Re-run the gate command above; `repo_pick_list()` output is what the
  enrich prompt now embeds.

lessons:
- Editing scripts/board/dispatch_repos.py OR scripts/devin/devin-dispatch.sh requires bumping that tool's sha256 in scripts/devin/runner-tooling.manifest.json in the SAME commit — attempt 1 died on exactly this pin mismatch at checkpoint.
- A new pytest file under tests/ contributes nothing to the chaba merge gate unless its path is added to the FIXED list in dispatch_repos.py REPO_TESTS["chaba"]["command"].
- "Session finished ok / pushed branch" ≠ delivered work — attempt 1 left 6 files dirty+uncommitted on mn01 and the sweep counted it a failed attempt; always `git status` + commit before ending.
- dispatch-repos.conf has THREE copies that must stay in sync: the repo file, each host's $DISPATCH_DIR/repos.conf, and devin-dispatch.sh's no-conf fallback assoc array — diff installed vs canonical when auditing.
