# dispatch-outcome — rebuild-gesture-control-using-yolo-83cf4a

## What changed

Rebuilt the V-Cast hand-gesture lane on YOLO, replacing the retired
browser-side MediaPipe path, with deployment tracked in chaba and client
code in the unlisted vcast surface (`stacks/web/public/apps/{gesture,vcast}`).

**Client (worktree, committed):**
- `stacks/web/public/apps/gesture/index.html` — restored pre-retirement YOLO
  uplink: bare camera -> POST `/api/input-bridge/frame` `{screen:0,
  token:"gesture-<N>"}`; `?engine=yolo` no longer redirects to MediaPipe.
- `stacks/web/public/apps/gesture/screen.html` — dwell-click (700 ms,
  1.2 s cooldown) for `src:"yolo"` pointers; clears dwell on `gone`.
- `stacks/web/public/apps/vcast/index.html` + `sw.js` — restored hand-pointer
  plumbing (`ptrFrame`, cursor, dwell-click, `onGestureMsg`).

**Detector + deploy (chaba, committed):**
- `ansible/files/idc02/user-units/yolo-gesture.service` — user unit running
  `experiments/ultralytics-yolo-ha/run.sh`; `YOLO_FRAME_URL` pulls newest
  screen-0 bridge frame, `POINTER_SINK=vcast:auto` maps `gesture-N` token to
  vcast screen N.
- `ansible/playbooks/idc02-vcast-yolo-gesture.yml` — apply-gated
  (`idc02_vcast_yolo_apply`), registered in `scripts/ops/converge-check.py`.
- `experiments/ultralytics-yolo-ha/run.sh` / `requirements.txt` — added
  `opencv-python-headless` (idc02 has no apt python3-cv2).
- SSOT: `ssot.audit.hosts.yml` (idc02 expects `vcast-real@1` +
  `yolo-gesture` active), `ssot.apps.vcast.yml` (gesture modes
  `off|room|hand`), KB revival note in
  `docs/kb/retired-apps/computer-vision-yolo.md`, job trail
  `docs/ssot/jobs/vcast/2026-12-19-yolo-gesture-control.yml`.

## Live verification (idc02)

- `vcast-real@1.service`: enabled + active; claims screen-1
  (`vcast-real-1`, state nav) on input-bridge :3010.
- `yolo-gesture.service`: enabled + active; serving :8785.
- E2E: POSTed a hand photo as `{screen:0, token:"gesture-1"}` to the bridge;
  detector emitted `{type:"gesture", src:"yolo", x:0.47, y:0.52, hands:1,
  conf:0.794}` and `vcast:auto` delivered it to screen 1 (`last_error:null`).
- Detector parks (`parked:true`) when no gesture uplink is fresh — by design.

## Caveats

- Live idc03 serves `~/CascadeProjects/chaba-tony-dell` — client changes go
  live after merge + repo sync; the live page already carried the YOLO path.
- Headless `vcast-real@1` has no camera: hand mode uses the remote-cam
  fallback (phone `/apps/gesture/?engine=yolo` uplinks frames).
- Ansible playbook is apply-gated and syntax-checked; live install was done
  manually per the card's done-condition.

lessons:
- idc02 lacks apt python3-cv2 — the yolo venv needs opencv-python-headless from pip.
- The detector's `parked:true` + `source:xiaomi_c201` label is normal idle state, not a camera dependency.
- vcast-real@N instances are headless: gesture input must arrive via bridge uplink (gesture-N token), never a local camera.
