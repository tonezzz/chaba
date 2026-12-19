# Computer-vision YOLO — retirement in progress (2026-12-02)

## Live retirement status

As of 2026-12-04, retirement is **partial, not complete**. User units were
stopped and removed on `tony-omen`, `idc03`, and `mn01`. The mirrors on
`idc02` and `mn01` reappeared after an older scheduled sync restored them;
`tony-dell`'s mirror remains absent. The active idc02 `web` container still
serves the old `/apps/yolo/` route with HTTP 200. A prior reload targeted the
separate `caddy-edge` container, so it did not load the updated `web` config.
HA removal stopped on a reported `configuration.yaml` backup mismatch, though
the current source and backup hashes now match. Reconcile the source sync and
re-run the governed cleanup before treating retirement as verified.
Timestamped copies remain under each host's
`~/.local/share/chaba/retired/yolo/` directory; inspect before rollback.

## Decision and scope

YOLO computer-vision inference is retired until Tony explicitly reopens
development. This is an archive, not data deletion: source, model weights,
camera thumbnails, historical detection logs, and configuration backups are
retained for a later revival.

Retired paths include the camera detector (`yolo-xiaomi`, `yolo-detect`),
YOLO hand-pointer (`yolo-gesture`, `yolo-ipad-*`), `/apps/yolo` and its API,
the Home Assistant YOLO sensors/automation/dashboard view, the VCast hand
mode, the Ada chat-card live-detection overlay, and the Camwall YOLO effect.
Ordinary go2rtc/VMS/traffic thumbnail capture and MediaPipe gesture control
remain separate and must not be retired as part of this change.

The Coffee Corner fan remains manually controllable; the former person-detect
automation is retired. The VCast `room` wake-on-motion mode remains. The
Camwall puller keeps normal thumbnail effects and strips/logs stale YOLO
settings; the CMS no longer publishes detection history.

## Affected hosts and surfaces

| Host | Retired units / surface |
| --- | --- |
| `mn01` | `yolo-xiaomi.service`, `yolo-ipad-1.service`, `yolo-ipad-2.service`; tailnet detector listeners on `8780`-`8782` |
| `tony-omen` | `yolo-detect.service`, `yolo-gesture.service`, `yolo-xiaomi.service`; Home Assistant consumer YAML |
| `idc03` | `yolo-gesture.service` |
| `idc02` | `/apps/yolo` and `/apps/yolo/api` return HTTP `410` |
| `tony-dell` | public app mirror and Ada/tony HA chat-card YOLO overlay removed |

The `/apps/yolo` 410 response is deliberate: it makes retirement visible and
prevents clients from silently reaching a stale detector. App mirrors were
removed only after backup. Camwall image/manifest paths remain in service.

## Preserved material

- Source and vendored model weights remain under
  `experiments/ultralytics-yolo-ha/`; former public app files are under
  `experiments/ultralytics-yolo-ha/retired-web-app/`.
- Former host unit files are retained in
  `experiments/ultralytics-yolo-ha/retired-units/<host>/`.
- Camwall's model, zones, and historical detection files are preserved under
  `~/.local/share/camwall/` on the hosts where they existed.
- Private, permission-restricted pre-change copies are kept on each affected
  host under `~/.local/share/chaba/retired/yolo/<stamp>/` (`units/`, `ha/`,
  `apps/`, plus the idc02 Caddyfile). The observed initial stamp is
  `20261202-175726`; verify the exact per-host directory before restoring.
- Home Assistant YAML backups contain pre-retirement configuration. No
  secrets are copied into this repository.

## Partial revival — vcast gesture lane (2026-12-19)

Card `rebuild-gesture-control-using-yolo-83cf4a` reopened development for the
VCast hand-gesture lane only. Restored: `/apps/gesture/?engine=yolo` bare
camera uplink, vcast display `gesture {mode:"hand"}` cursor, and
`/apps/gesture/screen.html` dwell-click for `src:"yolo"` pointers. New live
unit: `yolo-gesture.service` on idc02 (codified in
`ansible/playbooks/idc02-vcast-yolo-gesture.yml`), pulling screen-0 frames
from the idc03 input-bridge relay and posting pointer msgs via
`POINTER_SINK=vcast:auto`. Everything else in this document — camwall YOLO
effect, `/apps/yolo` API, HA sensors/automation, yolo-xiaomi/ipad/detect
units — remains retired.

## Restore procedure

Do not restore only the model or a unit in isolation. A revival must first
reopen a Kanban development card and review the old consumers and security
exposure.

1. On each affected host, inspect the private `retired/yolo/<stamp>/` backup.
   Copy only the needed unit/config/app artifacts back; retain the backup.
2. Restore and review the source from `experiments/ultralytics-yolo-ha/`.
   Revalidate model paths, network binds, credentials, and the current host
   placement before enabling any unit.
3. Restore Home Assistant blocks from the private `ha/` backup only after
   checking entity IDs and consumers. Re-run HA config validation and verify
   the fan automation decision separately.
4. Restore the route and app declarations in `ssot.routes.yml` and
   `stacks/web/Caddyfile`, regenerate `stacks/web/public/apps/routes.json`,
   validate Caddy, and deploy through the governed Ansible path.
5. Restore app/UI consumers only if still wanted. Recheck VCast and Ada
   surfaces; do not assume old browser code or dashboard snapshots are still
   compatible.
6. Enable and start one service at a time; verify the producer, the API, and
   the actual consumer surface. Update `ssot.audit.hosts.yml` and this record
   only after verification.

## Registry and authoritative references

The retirement structure is intentionally split: this directory stores the
recovery narrative, `docs/ssot/infrastructure/ssot.audit.hosts.yml` declares
retired units as expected absent, route/app SSOT describes active public
surfaces, and host-local private backups provide rollback. The index is
`docs/kb/retired-apps/README.md`; there is not yet a single retired-host
registry.

Related source and declarations:

- `experiments/ultralytics-yolo-ha/`
- `ansible/playbooks/retire-cv-yolo.yml`
- `scripts/home-assistant/retire-yolo-config.py`
- `docs/ssot/infrastructure/ssot.ip-camera.yml`
- `docs/ssot/infrastructure/ssot.audit.hosts.yml`
- `docs/ssot/infrastructure/ssot.routes.yml`
