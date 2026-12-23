# Ansible fleet-change procedure

**Canonical spec:** `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`
**Standing order:** AGENTS.md "Procedure-lookup duty" — answer from the system, not memory.

Use this for remote-host, service, container, fleet or repeatable-config jobs.
Do **not** use it for board state (`/card`, `/comment`, `/action`, `/publish`,
`/wiki/page` are the only writers there) or for local repo-only work.

## Where to run

Controller is **tony-dell** (`/home/tony/CascadeProjects/chaba`), because that is
where `ansible-playbook` is installed and whose `runner-agent-converge.timer`
already invokes the converge playbook. idc03 has no Ansible on PATH.

```bash
ssh tony-dell 'cd /home/tony/CascadeProjects/chaba/ansible && ansible-playbook ...'
```

Inventory: `ansible/inventory/hosts.yml`. Always `--limit` or an explicit group.

## The nine steps

1. **Locate** — `grep -Rni <topic> ansible/playbooks ansible/inventory docs/ssot/infrastructure`.
   Reuse an existing playbook; do not invent `ssh <host> 'sed -i ...'` when one exists.
   No playbook? One-off = direct shell + dry run + rollback note. Repeatable = add a playbook.
2. **Confirm target** from inventory + `docs/ssot/infrastructure/`, never memory. Respect
   `macos`, `disabled` and `portable` groups.
3. **Diagnose read-only** — hash src and dest, check service state, and capture the
   consumer-side symptom (for runner drift: `/queue` blocked reasons).
4. **Preflight** — `ansible-playbook --check --diff --limit <host> <playbook>`; require
   0 unreachable / 0 failed.
5. **Approval** — explicit go-ahead if the play restarts a service or touches
   edge/Caddy/DNS/firewall/packages. Call out oneshot timer restarts too.
6. **Backup** — timestamped sibling copy of each installed artifact.
7. **Converge** — real run with `--limit`; let handlers fire.
8. **Verify** — re-run step 3, re-run `--check` for idempotency, and prove consumer
   recovery (queue eligibility, claimed card, endpoint healthy).
9. **File evidence** — job SSOT under `docs/ssot/jobs/<area>/` with hashes, outputs,
   consumer proof, rollback path, lessons; mirror the lesson to KB/MDDB.

## Prep → plan → apply → verify (standard for non-trivial changes)

Canonical: `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml#prep_plan_apply_verify` (OPS-1424, decisions 1A/2A/3A, 2026-11-26).

Use this shape when a fleet change is more than a trivial read-only check:

| Stage | Mode | Gate | Artifact |
|---|---|---|---|
| **Prep** | read-only | No host mutation; baseline preflight (SSOT/paths/secret names, tools, units, disk/headroom, deps) | `reports/ansible-benchmark/<playbook>/<ts>/summary.yml` + `<host>.yml` |
| **Plan** | `--check --diff` | No mutation; blockers identified before approval | check-diff + parsed delta report referenced on card |
| **Apply** | gated mutation | Explicit `*_approved=true`, `card_id/card_ref` required, rollback stated, narrow `--limit` | run log/evidence refs on card |
| **Verify** | read-only | Producer+consumer proof; unverifiable = hold | verify report + board-api comment with `fp=` + artifact path |

Rules: board-api is the only card write door; no secret values in logs/artifacts; `rc=4` tolerated for scheduled read-only audits but blocker for targeted apply; bulky logs never pasted into card comms (reference artifact path).

## Worked example — runner-agent drift, 2026-11-25

All 7 Linux hosts held a stale installed `runner-agent`; the board-api drift gate
marked every host ineligible and 16 cards were stuck.

```bash
# diagnose
sha256sum ~/.local/bin/runner-agent ~/CascadeProjects/chaba/scripts/board/runner-agent.py
curl -s http://127.0.0.1:8787/queue | python3 -m json.tool   # blocked reasons

# preflight, then converge (controller = tony-dell)
cd ~/CascadeProjects/chaba/ansible
ansible-playbook playbooks/deploy-runner-agent.yml --check --diff
ansible-playbook playbooks/deploy-runner-agent.yml

# verify
ansible-playbook playbooks/deploy-runner-agent.yml --check   # changed=0 everywhere
curl -s http://127.0.0.1:8787/queue | python3 -m json.tool   # eligible != []
```

Result: 7/7 converged, drift-blocked hosts 0, queue 16 -> 7, 11 claimed.
Evidence: `docs/ssot/jobs/board/2026-11-25-runner-agent-drift-redeploy-verify.yml`.

## Keeping the agent procedure in sync

The skill is repo-canonical at `.agents/skills/ansible-first/SKILL.md`. On OpenCode hosts `~/.claude/skills/ansible-first/SKILL.md` is a symlink to a stable cache copy. After a repo update, refresh it:

```bash
git -C ~/CascadeProjects/chaba show origin/master:.agents/skills/ansible-first/SKILL.md \
  > ~/.local/share/chaba-skills/ansible-first/SKILL.md
```

## Lessons that generalise

- A "newer than repo" guard compares **mtime, not content** — a newer-mtime copy can
  be missing a thousand lines of features. Hash both sides.
- Drift flags are a lagging indicator between repo-sync and tool-sync; often already
  healed by the time a job lands. Verify before mutating.
- A restart handler on a oneshot service kills an in-flight pass. Expect one long
  replacement pass (tony-dell took 4m / 1.7 GB with 41 worktrees) before cadence
  returns to ~1 minute. Do not mistake it for a hang.
- Idempotency is the proof the fleet is converged: a second `--check` must show
  `changed=0` on every host.
- `ansible.builtin.shell`/`command` arg-splitting rejects two constructs with
  `failed at splitting arguments, either an unbalanced jinja2 block or quotes`
  (verified 2026-12-04, devin-snapshot pool playbooks): bash array-length
  `${#arr[@]}` — rewrite with `printf | wc -l` / `head -n -N` pipelines instead
  of `mapfile`+indexed loops — and apostrophes inside `#` comments in the
  script text (the splitter counts quotes naively, even in comments; keep
  shell comments apostrophe-free or move prose to the task name/YAML comment).

## Evidence-complete mode (chaba commit + push policy; opt-in, additive)

Codified in `.husky/pre-commit` + `scripts/commit-evidence.sh`. **Default
unchanged**: `role=exec|readonly` still blocks; **nothing is pushed; no
default flipped.** Honest scoping vs my own policy: this relaxes ONLY the
*checkout-role* block — **never** the privacy, SSOT-validate/optimize,
fast-pytest, syntax, no-secret, single-writer, push-guard, or
monitoring/correction rules; it can't override any hard line; I can't change
my own instructions. It is a second, *stricter* escape hatch **alongside** the
existing `CHABA_ROLE_COMMIT_OK=1`, which stays.

**"Commit + push when we have enough evidence"** = all gates pass + explicit
evidence bundle + nothing irreversible + human gates intact + verify
re-runs. **Not** "skip verify", "no push guard", or "override safeguards."

**Evidence-complete criteria (fail-closed):**
- already verified per ansible-first steps 3–8: diagnose read-only; preflight
  `--check --diff --limit`; backup; converge; verify exact check + `changed=0`;
  consumer proof; **no pending human decision**; **not disruptive / not DR /
  not irreversible** (`backups` HIGHEST-RISK; no delete-source without
  separate approval + snapshot + verified zip + restore); no secrets staged;
  no `docs/ada-memory/personal/`; hook privacy/SSOT/test gates pass.
- **job SSOT** (`docs/ssot/jobs/...`) + **KB** filed; verification record.
- evidence bundle dir `CHABA_EVIDENCE_DIR` containing marker
  `evidence-complete` + non-empty `evidence.md`.
- explicit per-invocation env: `CHABA_EVIDENCE_COMPLETE=1`,
  `CHABA_NO_PENDING_HUMAN_DECISION=1`, `CHABA_NOT_DISRUPTIVE_DR_OP=1`.
- staged-only; nothing auto-staged; nothing hard-to-undo.

**Commit (role=exec non-writer checkout):** the hook's `exec|readonly` block
is satisfied by `CHABA_ROLE_COMMIT_OK=1` **or** all evidence-complete
conditions; all other hook checks still run. Hook does NOT auto-push.

**Push:** opt-in only. `scripts/commit-evidence.sh -m MSG --evidence-dir DIR
[--push [--push-remote R --push-branch B]]`; default no push; hard-rejects
nothing-staged / privacy / secrets-looking; `git push` still honors repo push
guards (`push:chaba`, single-writer, `merge-sweep`, kanban-commit sweep,
fast-forward, etc.). Still serve/commit from the **served checkout**
(`chaba-tony-dell`) or a **dispatch worktree** per single-writer; non-served
warns; `exec/readonly` isn't a writer otherwise. Since my own policy forbids
undermining monitoring/correction, this mode never auto-pushes from the hook,
never reduces evidence, and always leaves job SSOT + KB + pushed artifacts.

**Rollback:** `git revert` the `.husky/pre-commit` hunk + remove
`scripts/commit-evidence.sh` + this section; unset envs; `CHABA_ROLE_COMMIT_OK=1`
legacy escape unaffected; no policy/default is changed retroactively.

**Not applied to self:** codifying this change itself was committed via
existing `CHABA_ROLE_COMMIT_OK=1`, not via evidence-complete mode; no push.
