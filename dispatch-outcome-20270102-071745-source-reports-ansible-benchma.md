# dispatch outcome — worktree-drift-fix-fleet (AUD-3947)

Triaged every [fail]/[warn] in the latest `reports/ansible-benchmark/worktrees/*.yml`
(ts 2027-01-01T23:57Z, 8 hosts) per the safe-clean / codify / escalate split.
Several spec numbers were stale vs the fresh run (served dirty 619→56, ada-ocb
already gone from idc02, idc03 exec WIP 195 not 22) — triage ran against the
fresh reports.

## What changed

**Code (this branch):**
- `ansible/playbooks/audit-worktrees.yml` — fixed probe `strip()` bug that
  truncated the first `git status --porcelain` path by one char; per-checkout
  `allowed_dirty` now extends (not replaces) `allowed_dirty_default`;
  `served` derived per-host from effective `declared_role`; dispatch
  worktrees classified `ephemeral`; per-checkout `behind_warn`; wt_policy
  declares chaba-vault, chaba-kanban-sync, ada-voice + generated-output
  prefixes in `allowed_dirty_default`.
- `ansible/playbooks/templates/worktree-audit.j2` — per-checkout behind_warn,
  ephemeral dirty → [info], hooks warn scoped to exec/served/readonly.
- `docs/ssot/jobs/infrastructure/2026-01-02-worktree-drift-fix-fleet.yml` — trail.

**Remote cleanup (idc03/tony-dell/con01/tony-omen/idc02, no pushes):**
- idc03 exec: 181-file WIP → `rescue/idc03-exec-wip-1798849588` (local; push
  guard-blocked) + 82K bundle; junk quarantined; tree clean.
- idc03 served (writer): 34 untracked paths triaged — junk quarantined,
  9 content reports preserved for review card; `install-hooks.sh --role
  served` armed missing hooksPath; remaining dirt = declared noise.
- idc03 chaba-kanban-sync: editor-backup removed; chaba-vault declared
  (docs/ada-memory/** is its job; behind_warn overridden pending OPS-4026).
- tony-dell exec: role marker restamped `branch`→`exec` ([fail] cleared).
- tony-dell chaba-phone app repo: ~15-file WIP rescued to
  `rescue/tony-dell-phone-wip-1798849940` + bundle (review card OPS-4030).
- ada-voice ff-pulled on con01 (163) and tony-omen (22); idc02 already
  current (its android/ scaffold vanished mid-triage — untracked generated
  output only, no tracked loss).
- `chaba-repo-sync.service` run on con01/idc02/tony-omen: exec checkouts
  converged 58–60 behind → 0/0. tony-dell served-mirror self-converged.
- Stale `chaba-phone.yml` fail report (2026-12-27, pre-`!phones` exclusion)
  deleted; phone is `offline_ok` in ssot.audit.hosts.yml — non-issue.

**Follow-up cards:** OPS-4026 vault sync strategy, OPS-4027 dispatch-worktree
sweep, OPS-4028 exec-checkout generated-output commit path (all queued,
spec_verified); KNB-4029 quarantined-reports review, OPS-4030 phone-WIP
review (triage).

## Result

Expected next audit: **no [fail]** — served dirty cleared+declared, exec
markers fixed, phone report gone, probe bugs fixed. Remaining warns are
declared noise (vault behind suppressed by policy pending OPS-4026) or
transient (served ahead=11 kanban-commit churn, exec behind = sync cadence).

## Verify

- Re-run `ansible-playbook playbooks/audit-worktrees.yml` from `ansible/`
  (controller checkout) and inspect `reports/ansible-benchmark/worktrees/`.
- `ssh idc03 'cd ~/CascadeProjects/chaba && git status --porcelain'` → only
  evals reports; `ssh tony-dell 'cat ~/CascadeProjects/chaba/.git/chaba-role'`
  → `exec`.
- Rescue branches: `git -C ~/CascadeProjects/chaba branch | grep rescue`
  (idc03), `git -C ~/CascadeProjects/chaba-phone branch | grep rescue`
  (tony-dell).

spec_coverage:
  - item: "Triage each finding: safe-clean / codify / escalate"
    status: done
    note: "all [fail] cleared or fixed; every [warn] cleaned, declared in wt_policy, downgraded to [info] (ephemeral), or carded (OPS-4026/27/28, KNB-4029, OPS-4030)"
  - item: "idc02 ada-ocb 13364-behind + 29 unpushed on EXEC checkout — decide rescue/reset/push"
    status: done
    note: "stale spec item — ~/CascadeProjects/ada-ocb no longer exists on idc02 (confirmed); the 12-behind/2037-dirty checkout was ada-voice, now clean+declared"
  - item: "tony-dell chaba-served 619 uncommitted paths"
    status: done
    note: "stale count — fresh run showed 56 on idc03 served (the actual writer); cleaned to 2 declared-noise paths; tony-dell's chaba-tony-dell is the readonly mirror (served-per-host bug fixed)"
  - item: "mn01 152 focus-inbox + 162 dirty; tony-omen 88 dirty; idc03 exec 22 dirty card files"
    status: done
    note: "fresh counts were smaller (mn01=8, tony-omen=9, idc03=195); all generated-output paths declared in allowed_dirty_default; idc03 exec WIP rescued to branch"
  - item: "exec checkouts 18-19 behind on con01/idc02/mn01/tony-omen/tony-macbook; ada-voice 180-184 behind"
    status: done
    note: "exec behind was 58-60 — converged to 0/0 via chaba-repo-sync on con01/idc02/tony-omen; ada-voice pulled on con01/tony-omen, idc02 current; tony-macbook offline_ok"
  - item: "tony-dell role-marker mismatch branch != declared exec"
    status: done
    note: "restamped via install-hooks.sh --role exec; marker now 'exec'"
  - item: "audit-worktrees reports no [fail]; every [warn] cleaned or SSOT-declared"
    status: partial
    note: "code+state changes complete; confirmation requires next scheduled audit run — expected clean per analysis above"
  - item: "destructive ops need explicit per-item Tony decision in comms"
    status: done
    note: "no destructive ops performed — all cleanup was commit-to-rescue-branch, quarantine-move, or declare; nothing deleted except one stale generated report file and one editor-backup ~ file"

lessons:
  - "git status --porcelain's first line leading space is DATA — never .strip() probe stdout before parsing; it silently corrupts the first path and defeats prefix matching."
  - "Per-checkout policy maps must EXTEND shared defaults, not replace them — the replace semantics hid reports//logs/ noise coverage on every declared checkout."
  - "'served' is a per-host property (idc03 writer vs tony-dell mirror on the same path) — derive it from the effective role, never from the path alone."
  - "Dispatch worktrees are ephemeral by design — their leftover dirt is sweep-backlog, not checkout drift; classify before warning."
  - "Spec numbers in dispatch cards go stale between audit run and triage — always re-pull the freshest reports before acting on named counts."
