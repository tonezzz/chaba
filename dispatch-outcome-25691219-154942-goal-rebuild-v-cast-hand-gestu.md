# Dispatch outcome — rebuild-gesture-control-using-yolo-83cf4a (attempt: follow-up verify)

## What this session was

Follow-up dispatch after the 14:33 tony-omen run delivered and merged the
YOLO gesture rebuild (d91547a4 -> origin/master) but its unit exited
nonzero, so merge-sweep withheld "verified". Tony also answered the open
request: **client code stays in chaba** — it is the only served copy and
already contained this code pre-retirement.

## What I did

1. Confirmed the merged deliverable is in this worktree's HEAD
   (d91547a4 ancestor): ansible playbook
   `ansible/playbooks/idc02-vcast-yolo-gesture.yml`, unit file
   `ansible/files/idc02/user-units/yolo-gesture.service`, restored YOLO
   uplink in `stacks/web/public/apps/{gesture,vcast}`, converge-check
   registration, SSOT/audit/job records.
2. Verified live state on idc02 over SSH:
   - `yolo-gesture.service` — active since 14:43:06, enabled; `:8785`
     returns `{"ok":true, parked:true, counts:{hand:1}}` (parked = normal
     idle, no live camera uplink; emits on gesture-N frames).
   - `vcast-real@1.service` — active since 14:41:44, claimed screen-1
     (`attach_ms=1043`).
   - input-bridge `http://100.102.134.91:3010/frame?screen=0&meta=1` — 200.
   - Prior run's E2E (14:44): gesture frame -> detector `{type:gesture,
     src:yolo, conf:0.794}` -> vcast:auto -> screen 1.
3. Ran the declared converge path:
   `scripts/ansible-run.sh playbooks/idc02-vcast-yolo-gesture.yml
   --limit idc02 -e idc02_vcast_yolo_apply=true -e card_id=...`
   - Fixed residual drift: installed unit mode 0660 -> 0644, daemon-reload,
     enable confirmed. No service restart (enable --now on an active unit).
   - Re-ran `--check --diff`: `changed=0` — idempotent.
4. Updated `docs/ssot/jobs/vcast/2026-12-19-yolo-gesture-control.yml`
   (step 4 + processing.status -> completed with verify evidence) and
   committed it on this dispatch branch (97edabf2932).

## Result

Done-condition met: vcast-real@1.service on idc02 runs YOLO-based gesture
control (MediaPipe replaced), deployment config tracked in chaba repo and
converged via ansible. Nothing left outstanding on the card except the
merge-sweep verified gate, which this commit + comms evidence should
satisfy.

## How to verify

- `ssh idc02 'systemctl --user is-active yolo-gesture.service vcast-real@1.service'`
- `ssh idc02 'curl -s http://127.0.0.1:8785/'`
- `cd ansible && ansible-playbook --check playbooks/idc02-vcast-yolo-gesture.yml --limit idc02` → changed=0
- Live gesture: open `/apps/gesture/?engine=yolo` on a phone, point at
  screen-1 vcast room.

lessons:
- A dispatch unit exiting nonzero after a successful merge leaves the card "verified withheld" — a cheap follow-up verify+converge session is the right close-out.
- `ansible-playbook --check` catches mode drift (0660 vs declared 0644) that a manual scp install leaves behind; running the gated apply once makes converge-check clean.
- yolo-gesture.service `parked:true` with no camera uplink is healthy idle, not a failure — don't mistake it for a dead detector.
