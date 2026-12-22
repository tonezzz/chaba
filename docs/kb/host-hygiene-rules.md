# Host Hygiene Rules — how machines stay clean this time

> Adopted 2026-10-21, after the tony-dell drain. Applies to every host
> (dell, omen, mn01, macbook, idc01-03). The failure mode these kill:
> *things get installed ad-hoc, half-removed, and nobody can tell what's
> live.* Root cause is always the same: live state diverges from declared
> state and nothing reconciles them.

## R1 — Declared-or-dead

Every running unit/container/timer exists in the repo (`systemd/`,
`stacks/`, or quadlet dir) **and** is declared in
`ssot.audit.hosts.yml expected_services`. Anything else: disable it or
declare it — never leave it ambiguous. The audit is the enforcement:
run `scripts/audit-hosts.py --host <h>` after any service change;
`last_observed` >14d is a defect, not a statistic.

## R2 — No half-states

A unit is **enabled or deleted**. Never `.parked`, `.bak`, `.disabled`,
`migrated-off/` — those directories are where services go to become
unanswerable. History lives in git; deletion is recoverable, ambiguity
is not. Retiring a service = delete the unit file + commit the removal
in the repo + remove the SSOT expectation in the same change.

**Retirement consumer-grep (added 2026-12-22 — the bankq lesson):**
`expected_state: inactive|absent` only proves the *unit* is in its
declared state — nothing checks who still *points at* it. Before marking
a retirement/repoint done, grep every consumer surface for the unit's
name, port and env prefix:

```bash
scripts/retire-service-check.py <unit.service> --term <ENV_PREFIX> --term <PORT> --host <h>
```

Covers: `ansible/inventory/host_vars/*/secrets-config.yml` + decrypted
`vault.yml` env slots (key paths only, values never printed),
`ssot.jobs.yml` env_file consumers, code env defaults, and live
`~/.config/secrets/**` on `--host` (env key names + value class
`off|set|addr|commented` — never values). Run once per repo that consumes
the env (ada-voice etc. are separate checkouts — `--repo`). Doc, backlog,
archive and `.bak`/`_attic` hits are reference — eyeball them; the
actionable surfaces (secrets-config, vault, ssot.jobs, code, live env)
must be clean or deliberately `off` before close. `--strict` exits 1 on
any actionable hit; `--deep` adds fuzzy name-token derivation for sweeps.

## R3 — One checkout per role

One canonical clone per host per purpose (writer / exec / dev — each
declared). Dispatch work only in `dispatch-wt-*` worktrees, and a
janitor deletes merged/stale ones (>7d). Never hand-edit a served or
writer checkout. New card work from non-writer hosts goes through
board-api, not file edits.

## R4 — Secrets live in one place

All secrets in `~/.config/secrets/` mode 600, consumed via
`EnvironmentFile=` or read-at-runtime. Zero inline tokens in units,
crontab, quadlets, or scripts (precedent violations: h3 token in
`tony-dell.sh` cron, mddb inline secrets on idc01). Audit = grep units
and crontab for token-shaped strings.

## R5 — Containers as quadlets

Services run as rootless podman quadlets
(`~/.config/containers/systemd/*.container`) declared in the repo.
No ad-hoc `docker run`/`docker-compose` orphans. Images pinned to
tags, never `:latest` in declarations.

## R6 — Data tiers, declared

Three tiers: **live** (has a named backup path), **archive**
(→ idc02:~/backups or gdrive, never the system disk), **cache**
(always disposable — excludable from any clone). Nothing else gets a
home in `~/`. Stray files = the `/home/tony/-` incident.

## R7 — Identity, not floating IPs

Every host/service gets a DHCP reservation or a tailnet identity.
No floating admin IPs (repeater lesson), no static claims outside the
router's reservation table (the `.67` poach). New device = registry
entry in ssot.mac/ip registries at setup time.

## R8 — Changes via repo + restart

Live state changes only through: commit → install/sync → unit restart.
No `systemctl edit`, `docker exec` patches, or hand-edited configs that
a restart silently reverts — that class of change is how "it worked
yesterday" happens.

## R9 — Rollback is stated before destructive ops

Every destructive step (wipe, delete, cutover) names its rollback
mechanism in advance — a second disk, a verified copy, a boot entry.
The NVMe migration worked because rollback was designed in; apply that
shape everywhere.

## R10 — Home-LAN work lives on home-LAN hosts

Scans, failover checks, LAN proxies can't run on VPS hosts. Home-net
duties → mn01/omen; cloud duties → idc03 primary / idc02 edge+archive;
warm DR → idc01. Workload placement follows the
`tony-dell-drain-plan.md` destination table.

## Enforcement

- Daily `audit-hosts.py` per `ssot.audit.yml` schedule — drift lands
  as kanban cards, not chat messages.
- Session discipline: these rules are loadable into AGENTS.md as the
  host-ops section; violations get caught by the same audit loop.

## R7 — Declared capabilities, ready hosts

A host's *software* is declared-or-dead just like its services. Runtime
capability (python, venv, ML deps, ollama models, node, podman) lives in
`docs/ssot/infrastructure/ssot.host-software.yml` — a host either has a
declared capability or it does not; silently-broken installs (Omen's
half-installed sentence-transformers, 2026-11-07) are exactly the drift
this kills. Check with `scripts/host-ready-check.py` (weekly
chaba-host-ready-check.timer on idc03); fix with
`scripts/host-capability-bootstrap.sh <host> <cap>` — durable installs
only (`~/.local/share/`, never /tmp).

## R11 — Workspaces and worktrees have a declared home

Primary checkouts stay in `~/CascadeProjects/` (or the host's declared
project dir). Every *linked* git worktree lives under the host's worktree
hub, never loose in the project dir or home:

- tony-dell: `~/CascadeProjects/tony-chaba-dell/worktrees/<repo>/<name>`
  (hub README + `bin/wt-new` helper)
- other hosts: `~/CascadeProjects/worktrees/<repo>/<name>`

Non-git leftovers (salvage dumps, report dirs, stale one-off folders)
go to the hub's `archive/` — moved, not deleted, so cleanup stays
reversible. Create with `git worktree add`, move with
`git worktree move` (never plain `mv` — it breaks gitdir links and the
`chaba-role` stamp), remove clean/merged ones with `git worktree
remove`. The weekly `dispatch-wt-clean.timer` / `git-worktree-gc.sh`
janitor is path-agnostic (`git worktree list`), so hub locations are
still covered. Never move a worktree that a live agent session has as
its cwd. Applied 2026-11-16: dell hub consolidated 16 worktrees +
archive; omen moved 7 chaba worktrees + archived ~50 stray artifacts.
