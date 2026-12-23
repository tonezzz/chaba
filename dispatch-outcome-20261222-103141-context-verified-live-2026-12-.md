# Dispatch outcome — postboot-verify-stale-expectations-tony-dell

Date: 2026-12-22 · Card: postboot-verify-stale-expectations-tony-dell · Branch: dispatch/20261222-103141-context-verified-live-2026-12- (1 commit, dea110c6fc6)

## What changed

**Repo (commit dea110c6fc6):**
- `docs/ssot/infrastructure/ssot.operations.yml` — tony_dell `post_restart_checks` repointed to declared reality:
  - `podman-core` containers `[redis, postgres, weaviate, raceman]` → `[redis, postgres, raceman]` (weaviate lives on idc02 since 2026-10-19).
  - `podman-mddb` (podman check, warn) → `mddb-plane` http check `http://idc03.taila0626a.ts.net:11023/v1/health` (warn) — dell keeps only a dormant seeded standby.
  - `yomi-api` repointed `127.0.0.1:3000` → `http://idc03.taila0626a.ts.net:3000/api/yomi/health`, severity must→warn (remote dep; dell :3000 is now openchamber, not yomi).
  - `ha-live` repointed `tony-dell:8444` → `https://tony-omen.taila0626a.ts.net:8444` (ha-live bridge + serve moved to omen; mn-ha-dev lives on mn01:8124).
  - `post_restart` checklist text + mddb `known_issues` updated to match.
- `docs/ssot/infrastructure/ssot.services.yml` — mddb `standby_follower` status notes the 2026-12-22 cleanup.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — tony-dell `mddb.service` expected_state inactive→absent (masked); idc03 `trade-api.service` → expected_state absent (retired OPS-2197; was stale-declared active while crash-looping).
- `docs/ssot/jobs/infrastructure/2026-12-22-postboot-verify-stale-expectations.yml` — trail doc (key finding + verification + residuals).

**Live host changes (verified via ssh):**
- tony-dell: `rm ~/.config/systemd/user/weaviate.service.parked`; `rm -rf ~/.config/systemd/user/mddb.service.d`; masked `mddb.service` (`/dev/null` symlink) + `daemon-reload`.
- idc03: masked retired `trade-api.service` (was auto-restarting, NRestarts=480, image `trade-trade-api:latest` denied on docker.io) + `daemon-reload` + stop.

**Key finding:** the podman quadlet generator *recurses* into `~/.config/containers/systemd/migrated-off/` — files moved there keep generating live units. "migrated-off" is not inert; dead quadlets need a `/dev/null` mask (the mn-ha-dev/kk-ha convention) or removal from the scanned tree. This is why dell's retired mddb follower kept appearing as a generated unit (and logging `Unknown section Install-disabled`) — every other migrated-off quadlet on dell already had a mask; mddb.service was the exception.

## Result / verification

- `post-restart-verify.py --host tony-dell --force --exit-code --ops <new ssot.operations.yml>` on tony-dell: **overall=warn, must_failed=0, rc=0** (report `~/var/chaba/health/post-restart-verify-tony_dell-9c0efe34.json`).
- `ansible-playbook playbooks/host-postboot.yml --limit tony-dell` run **on tony-dell** with the updated ssot.operations.yml temporarily installed in its exec checkout (restored afterward): **PLAY RECAP ok=11 failed=0 — "tony-dell postboot OK", ssot_verify_rc=0**. Fleet checkout goes green after this merges + chaba-repo-sync.
- Other-hosts audit: tony_omen checks verified live (all pass); `checks_common` unchanged; no idc01 references in postboot expectations. Migrated-off sweep: idc02/omen/mn01 clean, idc03 had the trade-api leak (fixed), con01 unreachable from dispatch (pubkey denied — noted in trail doc).
- Residual warn-level items are pre-existing and already carded: `db-freshness-watchdog`/`flood-alert` job failures (flood-alert fix is PR #400 pending merge), seat/display variance warns.

## Follow-ups filed

- OPS-2991 `dell-systemd-user-unit-parked-bak-gravey-c13d5f` — ~117 `.parked`/`.bak` files under dell `~/.config/systemd/user/` violate declared-or-dead at scale; per-unit delete-vs-declare sweep (plus idc03=1, omen=3).

## How to verify

- `ssh tony-dell 'cat ~/var/chaba/health/post-restart-verify-latest.json'` → overall=warn after next timer fire / merge+sync.
- `ssh tony-dell 'systemctl --user is-enabled mddb.service weaviate.service'` → masked / not-found.
- `ssh idc03 'systemctl --user is-enabled trade-api.service'` → masked.
- Re-run: `ssh tony-dell 'cd ~/CascadeProjects/chaba/ansible && ansible-playbook playbooks/host-postboot.yml --limit tony-dell'` after merge + repo-sync.

spec_coverage:
  - item: "(1) Update post-restart-verify per-host check definitions to declared reality (weaviate warn/skip, mddb removed/migrated, ha-live -> real HA host)"
    status: done
    note: ssot.operations.yml tony_dell checks repointed; weaviate dropped, mddb->idc03 health warn, ha-live->tony-omen:8444, yomi->idc03:3000; checklist text updated.
  - item: "(2) Clean dead config: mddb.service + drop-ins on dell; resolve weaviate.service.parked per declared-or-dead"
    status: done
    note: weaviate.service.parked deleted; mddb.service.d removed; mddb.service masked (generated unit can't be disabled — mask is the convention); audit.hosts expected_state updated.
  - item: "(3) Re-run host-postboot.yml --limit tony-dell, confirm must-checks pass"
    status: done
    note: ran on dell with updated ops file: ok=11 failed=0, postboot OK, ssot_verify_rc=0; permanent green lands after merge+repo-sync.
  - item: "(4) Audit OTHER hosts' postboot expectations for same drift class (idc01 refs, migrated-off containers)"
    status: done
    note: only tony_omen+tony_dell are configured_hosts — omen verified live-clean; migrated-off recursion audited on idc02/idc03/omen/mn01/dell — found+fixed idc03 trade-api crash-loop; con01 unreachable (noted).
  - item: "DONE WHEN: postboot verify green on dell, dead units resolved per hygiene rules, PR merged"
    status: partial
    note: verify green demonstrated live; dead units resolved; "PR merged" is the dispatch close-out/merge-sweep step — worktree commit ready, not pushed per dispatch rails.

lessons:
  - "podman quadlet generator recurses into ~/.config/containers/systemd/migrated-off/ — 'migrated-off' is NOT inert; retired quadlets there keep emitting units until masked (/dev/null symlink) or moved outside the scanned tree."
  - "Generated systemd units have no [Install] to disable — 'systemctl disable' can't park them; mask is the only dead-state that survives daemon-reload."
  - "ssot.audit.hosts.yml expected_services entries go stale across migrations and perpetuate dead units (idc03 trade-api declared active while OPS-2197-retired and crash-looping) — audit the declaration when masking."
  - "post-restart-verify remote-dependency checks (mddb/yomi/ha-live) belong at warn severity — a remote flake must not red-card an unrelated host's boot verification."
  - "dell :3000 is now openchamber (401), not yomi — port reuse after a service migration silently breaks localhost http checks; repoint to the canonical host:port."
