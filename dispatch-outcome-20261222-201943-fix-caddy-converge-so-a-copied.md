# Dispatch outcome — caddy-converge-file-bind-mount-inode-stale

## What changed

`ansible/playbooks/caddy-converge.yml` no longer validates/reloads inside the
running container after an atomic `copy`. Container targets (primary +
`caddy_extra_targets`) are now handled by the new
`ansible/playbooks/tasks/caddy-edge-target.yml` (option b from the card spec,
plus self-heal):

1. `copy` src → dest (atomic, `backup: true` — unchanged)
2. `stat -c %i` dest on host vs `podman|docker exec <ctr> stat -c %i
   /etc/caddy/Caddyfile` — **every run**, so pre-existing drift heals itself
3. if file changed OR inode DIFF: validate the NEW file in a throwaway
   `podman|docker run --rm --network none -v dest:…:ro <image> caddy validate`
   (the old in-container validate read the stale inode and could lie green)
4. inode SAME → `caddy reload`; inode DIFF → restart runtime
   (`systemctl --user restart <container>.service` for podman quadlets,
   `docker restart <container>` for tony-omen's compose `web`)
5. sha256(host dest) == sha256(container path) or the play fails

mn01 (host runtime) keeps copy→validate→reload; tony-dell stays out of scope.
`scripts/ops/converge-check.py` comment updated to match. Per-target `image`
and `caddy_path` vars added. Commit `d5552bb` on the dispatch branch (not
pushed). Trail: `docs/ssot/jobs/ops/2026-12-22-caddy-converge-inode-bind-mount.yml`.

## Live verification (ran the real playbook via tony-dell controller, /tmp staging, cleaned up)

- `--limit idc02` real run: idc02 `web` was **already stale** (container inode
  1584106 vs host 2181844 — the `web-srv-caddy-stale-bind-mount` drift). New
  playbook detected DIFF → throwaway validate ok → `restart web.service` →
  sha256 OK. Post-check: inode 2181844 == host, md5 `5e845055` == canonical,
  `web.service`+`caddy-edge.service` active, `:8099` → 200. **Drift healed.**
- Changed-path E2E: staged a test Caddyfile (= canonical + `handle
  /apps/system-report/caddy-converge-test*`) as the idc02 web-srv src; converge
  reported copy changed → DIFF → validate → restart → verify. Proof:
  `podman exec web grep` matched; `curl 127.0.0.1:8099/…` → `inode-fix-ok`;
  through the edge `curl --resolve tony-ha.surf-thailand.com:443:45.136.236.190
  https://tony-ha.surf-thailand.com/apps/system-report/caddy-converge-test` →
  `inode-fix-ok-20261222` — **no manual restart**. Canonical restored and
  re-converged afterwards (marker gone, md5 == canonical).
- `--check` clean for idc03/con01/tony-omen/mn01.

## Audit (same single-file-bind pattern)

- idc03, con01 caddy-edge; idc02 caddy-edge+web; tony-omen `web` (docker):
  **covered by this fix**.
- idc01 caddy-edge: same mount, host not in playbook (warm-DR) — noted.
- **tony-dell `web` quadlet**: mounts `chaba-tony-dell/stacks/web/Caddyfile`
  single-file; every git pull that touches it replaces the inode → same
  hazard. Currently in sync. Follow-up card filed:
  `caddy-dell-web-git-replace-stale-inode` (SYS-3069), which also covers
  camwall-edge (`~/.config/camwall-edge/Caddyfile`, in sync today, no
  converge owner).
- mn01 host caddy: unaffected (reads path at reload).
- Pre-existing unrelated drift: tony-omen `web` live Caddyfile != canonical
  (hand-edited chaba-bench file). Left alone — converge is digest-only by
  design; next manual converge will now apply it correctly (with restart).

spec_coverage:
  - item: "Fix caddy-converge so a copied Caddyfile actually reaches the running caddy-edge container (options a/b/c)"
    status: done
    note: "option (b) implemented — inode check every run + restart on DIFF; throwaway-container validate; sha256 verify; live-proven on idc02 web incl. public-edge route test"
  - item: "audit whether the same pattern affects idc03/con01 caddy-edge and tony-omen web container"
    status: done
    note: "all three covered by fix; live inode audit on all hosts; tony-dell + camwall-edge + idc01 findings filed as SYS-3069"
  - item: "DONE WHEN: after a converge that changes the Caddyfile, podman exec caddy-edge grep <new-marker> matches and a public hostname test hits the new route without a manual restart"
    status: done
    note: "proven on idc02 podman `web` (same code path as caddy-edge): grep matched, :8099 + edge vhost tony-ha.surf-thailand.com served the marker route with zero manual restarts; external hostname is Cloudflare-Access gated so edge proof used --resolve to origin IP"

lessons:
  - "Single-file bind mounts + atomic copy = container serves old inode forever; `caddy reload` inside the container validates the STALE file and lies green — always compare inodes, not just md5 of the host file."
  - "ansible --check skips command/shell tasks (no supports_check_mode) — a --check run cannot exercise the runtime half of a converge playbook; verify with a real --limit run on one host."
  - "caddy-converge is DIGEST-ONLY in converge-check (never auto-applied) — playbook changes here do NOT deploy themselves; the next manual ansible-run picks them up."
  - "Validating a new Caddyfile through the running container is meaningless when the mount is stale — use `podman|docker run --rm --network none -v <dest>:<path>:ro <image> caddy validate` instead."
  - "Restarting on inode-DIFF every run self-heals historical drift for free — the check belongs outside the `changed` gate."
