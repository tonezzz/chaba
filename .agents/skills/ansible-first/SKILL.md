---
name: ansible-first
description: Before any host, service, container, fleet, deploy, restart, provision or repeatable-configuration task — even when a job merely mentions a hostname, playbook, inventory, edge, DNS or a service name — check whether an existing Ansible playbook can do it idempotently before writing ad-hoc shell or SSH commands. Use this skill for the applicability checklist, to reuse chaba's ansible/ playbooks, and to choose --check/--limit/approval gates.
---

# Ansible-first applicability check

Use this at the start of a job, before the first mutating command. It is a 30-second triage, not a mandate: most local/repo work should **not** go through Ansible.

## 1. Triage the task

1. **Local file read/edit, repo change, test, docs** → skip Ansible; use normal tools.
2. **Kanban / wiki / SSOT / focus-inbox mutation** → use the board-api write door (`/card`, `/comment`, `/action`, `/publish`, `/wiki/page`). Ansible does not own those surfaces; do not shell into a host to edit their files.
3. **Remote host, service, container, fleet, provisioning, repeatable config** → Ansible candidate. Continue.
4. **Read-only host diagnosis** → MCP debug / read-only SSH is fine; Ansible `--check` is optional, not required.

## 2. Look for existing automation first

In an ada-ocb worktree:

```bash
grep -Rni -m 30 '<topic-or-host>' ansible/playbooks ansible/inventory docs/ssot/infrastructure | head -40
ls ansible/playbooks
```

Known entry points (canonical list = `ansible/README.md` layout + `ls ansible/playbooks` — it grows faster than this file): `ansible/site.yml`, `ansible/playbooks/deploy-runner-agent.yml`, `ansible/playbooks/runner-cap.yml`, `ansible/playbooks/verify-runner-tools-sync.yml`, `ansible/playbooks/audit-runner-tools.yml`, `ansible/playbooks/ada-ocb-upgrade.yml`, `ansible/playbooks/session-capture.yml`, `ansible/playbooks/secrets-converge.yml` (vault-backed `~/.config/secrets` slots), `ansible/playbooks/env-key-set.yml` (surgical single-key env edit), `ansible/playbooks/unit-lifecycle.yml` (gated unit start/stop/restart), `ansible/playbooks/cloudflare-dns-converge.yml`, `ansible/playbooks/fleet-restic.yml`, `ansible/playbooks/verify-litellm-gateway.yml`, `ansible/playbooks/wiki-webroot.yml` (FTP bridge to the Plesk wiki docroot — see below), plus `ansible/templates/` and `ansible/inventory/{group_vars,host_vars}`. Also check `~/ansible` for user-level playbooks/inventory before inventing a new one. Reuse an existing playbook rather than writing `ssh <host> 'sed -i ...'`.

**Non-SSH / special transports:** some targets have no SSH ops path — the pattern is a `hosts: localhost` playbook on the controller that wraps a credential-holding script, with writes gated on an approval var + `card_id` instead of `--limit`. First instance: `playbooks/wiki-webroot.yml` + `scripts/wiki/wiki-ftp.py` for the ReadyIDC/Plesk MediaWiki docroot (FTP creds in `~/.config/secrets/wiki-h3-gizmo.env`, provisioned on both tony-dell and idc02 so ada-ocb sessions run it locally — `cd ~/CascadeProjects/chaba && scripts/ansible-run.sh playbooks/wiki-webroot.yml -e wiki_action=...`; runbook `docs/kb/wiki-webroot-ftp.md`). Reuse that shape for any future non-SSH surface rather than inventing a new one.

**Controller:** run Ansible from `tony-dell` (`/home/tony/CascadeProjects/chaba`) — that is where `ansible-playbook` is installed and whose converge timer already calls these playbooks. idc03 has no Ansible on PATH.

## 3. Preflight before any change

- Confirm the target host from `docs/ssot/infrastructure/` (or inventory), not from memory.
- Run in check mode first: `ansible-playbook --check --diff --limit <host> <playbook>`.
- Secrets stay in vault/secret files and environment substitution — never in chat, command lines or committed YAML.
- Disruptive plays (service restart, edge/Caddy, DNS, firewall, package upgrades) need explicit Tony approval and a rollback note.
- Prefer idempotent tasks/templates; repetitive `sed` on a remote host is a smell.

SSOT query routing: an exact key/path/field question is answered by grep or the `ssot-search` skill on the local checkout (always current for that checkout); a fuzzy/topic question goes to the MDDB `infrastructure-ssot` collection (fed by `scripts/sync-ssot-to-mddb.py` from the served checkout) — hits are hints only, ALWAYS confirm against the YAML file before acting because the mirror lags merges. Before any fleet run, confirm the controller checkout is fresh (`chaba-repo-sync.timer` on tony-dell, ~hourly) — playbooks read SSOT from disk at `playbook_dir`.

## 4. If no playbook exists

- **One-off**: direct shell with explicit host, dry-run where possible, and a recorded rollback.
- **Repeatable**: add a playbook under `ansible/playbooks/` with a card/job trail, then run it through the same preflight.
- Record the decision and where it was filed so the next session does not redo the search.

## Guardrails

- No Ansible for board-api-owned mutations (see triage step 2) — the door is the single writer and owns credentials.
- No blanket fleet runs: always `--limit` or an explicit inventory group. Exception: `hosts: localhost` plays are already maximally scoped — implicit localhost is NOT in inventory so `--limit localhost` matches nothing; those plays gate writes on an approval var + `card_id`/`card_ref` instead (see `wiki-webroot.yml`). Do NOT declare `localhost` under `all.hosts` to make `--limit` work — it would leak into every `hosts: all` playbook.
- No direct edits to host config outside a playbook/template when a playbook exists.
- Every mutating or approval-gated ansible run MUST go through `scripts/ansible-run.sh` (pins `ansible.cfg`, enforces core>=2.20, appends `~/.local/state/chaba/ansible-runs.jsonl`, posts a board-api comment on gated applies); bare `ansible-playbook` is acceptable only for read-only `--check`/`--diff`/probe runs.
- Verify after the change with the same check that identified the problem (health tool, endpoint, service status), and file the evidence.

## 5. Governed workflow (standard procedure)

The full procedure is codified in `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` with a human/Ada-readable mirror in `docs/kb/ansible-fleet-change-procedure.md`. Follow all nine steps for any mutating fleet job:

1. **Locate** an existing playbook (grep above); reuse it, never reinvent `ssh <host> 'sed -i ...'`.
2. **Confirm target** from `docs/ssot/infrastructure/` and `ansible/inventory/hosts.yml`, not memory. Respect `macos` / `disabled` / `portable` groups; always `--limit` or an explicit group.
3. **Diagnose read-only** — hash source and installed copy, check service state, capture the consumer-side symptom (e.g. `/queue` blocked reasons). Never mutate on an unverified symptom.
4. **Preflight** — `--check --diff --limit <host>`; require 0 unreachable / 0 failed.
5. **Approval** — explicit go-ahead when the play restarts a service or touches edge/Caddy/DNS/firewall/packages. A oneshot timer service still counts: name the restart and its effect (an in-flight pass will be killed and replaced by one long pass).
6. **Backup** — timestamped sibling copy of installed artifacts before the run; record the path.
7. **Converge** — real run with `--limit`; let handlers fire.
8. **Verify** — re-run the exact step-3 check, re-run `--check` for idempotency (`changed=0` everywhere), and prove consumer recovery (queue eligibility / claimed card / healthy endpoint), not just matching hashes.
9. **File evidence** — job SSOT under `docs/ssot/jobs/<area>/` with hashes, check output, consumer proof, rollback path and lessons; mirror the lesson to KB/MDDB where Ada acts on it. Declare-verify symmetry: a change that alters EXPECTED state (new/changed service, port, unit, host or group membership) must update the declaring SSOT file (`ssot.audit.hosts.yml` / `ssot.jobs.yml` / `ssot.host-software.yml` / the inventory group that mirrors it) in the SAME job — otherwise the next audit re-flags the change as drift.

Ground truths worth carrying into every similar job:

- A "newer than repo" guard compares **mtime, not content** — a newer-mtime installed copy can still be missing features. Hash both sides before choosing a direction.
- Drift flags are a lagging indicator between repo-sync and tool-sync; often already healed by the time a job lands. Verify before mutating.
- The runner-agent pin in `scripts/devin/runner-tooling.manifest.json` is the shared gate for both `sync-runner-tools.sh` and `runner-agent._self_update()` — don't deploy an unpinned build.

## 6. Prep → plan → apply → verify (default for non-trivial fleet changes)

Canonical: `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml#prep_plan_apply_verify` (OPS-1424, 1A/2A/3A, 2026-11-26).

- **Prep (read-only, default):** preflight/baseline — SSOT/paths/secret names (never values), packages/tools, units/timers, disk/headroom, deps, env contract. No host mutation. Artifacts: `reports/ansible-benchmark/<playbook>/<ts>/summary.yml` + `<host>.yml`.
- **Plan (`--check --diff`):** deterministic "what will change"; capture parsed delta report and reference it on the card. Blockers (unreachable, missing secret, drift conflict) stop targeted apply.
- **Apply (gated mutation):** separate playbook/run; requires explicit approval var (`*_approved=true`), `card_id/card_ref`, rollback stated before run, narrow `--limit`. No destructive ops without confirmation.
- **Verify (read-only):** producer+consumer proof; board-api comment with short summary + `fp=` + artifact path. `fp=cleared` on resolution. Unverifiable = hold, not done.

Contract: board-api is the only card write door; no secret values in logs/artifacts/comments; artifacts canonical in `reports/ansible-benchmark/<playbook>/<ts>/` (no bulky card logs); `rc=4` tolerated for scheduled read-only audits, blocker for targeted apply.
