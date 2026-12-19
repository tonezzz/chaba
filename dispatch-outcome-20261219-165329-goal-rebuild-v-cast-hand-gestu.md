# Dispatch outcome — rebuild-gesture-control-using-yolo-83cf4a (attempt: con01 verify pass)

## Result: already delivered — live re-verified, no repo changes needed

This card's done-condition was already met by two prior dispatches today
and merge-sweep auto-closed it at 16:05 (`verified — auto-closed
(column -> done)`). Tony re-queued the card at 16:05; this run claimed it
at 16:52. Rather than re-implement, this session re-verified the live
state and the tracked deployment config.

## Evidence

### Live on idc02 (ssh idc02, 2026-12-19 ~16:55 +07)

- `yolo-gesture.service` — **active** (user unit, `:8785`)
- `vcast-real@1.service` — **active** (screen-1); `@6`/`@7` also active
- `GET http://127.0.0.1:8785/` → detector up; `parked: true`
  (idle-healthy between frame polls), last counts `{"hand": 1}`
- `GET http://127.0.0.1:8785/pointer` → `enabled: true`,
  `sinks: ["vcast:auto"]`, `last_msg: {type: gesture, src: yolo,
  conf: 0.794, hands: 1}`, `last_error: null`

### Tracked in chaba (all present in this worktree HEAD)

- `ansible/playbooks/idc02-vcast-yolo-gesture.yml` — gated apply playbook
  (apply flag + converge-check registered; ran clean rc=0 from tony-dell
  at 15:50, re-check changed=0)
- `ansible/files/idc02/user-units/yolo-gesture.service` — unit with
  `YOLO_MODEL=hand_yolov8n.pt`, frame pull from idc03 input-bridge
  `100.102.134.91:3010`, `POINTER_SINK=vcast:auto`
- Client restore: `stacks/web/public/apps/{gesture,vcast}/` YOLO uplink +
  hand mode (commits merged via d91547a4, follow-up 158dea19 — both
  ancestors of this worktree HEAD)
- Job record: `docs/ssot/jobs/vcast/2026-12-19-yolo-gesture-control.yml`
  — `processing.status: completed` with live verify evidence
- Prior outcome docs: `dispatch-outcome-20261219-143319-…` (tony-omen
  build+E2E) and `dispatch-outcome-25691219-154942-…` (tony-dell
  follow-up verify + ansible converge)

## What changed in this session

Nothing in the repo — verification only. The single commit on this
branch is this outcome doc.

## How to verify

```
ssh idc02 'systemctl --user is-active yolo-gesture.service vcast-real@1.service;
           curl -s http://127.0.0.1:8785/pointer'
# expect: active / active; sinks ["vcast:auto"], last_msg.src == "yolo"
```

Repo side: `ansible/playbooks/idc02-vcast-yolo-gesture.yml` and
`docs/ssot/jobs/vcast/2026-12-19-yolo-gesture-control.yml` on master.

lessons:
- Re-queued kanban cards can be pure re-verification asks: check card
  comms for a prior verified/auto-closed trail before rebuilding —
  merge-sweep already landed d91547a4 + 158dea19 and closed the card at
  16:05 today.
- yolo-gesture.service binds 127.0.0.1:8785 on idc02 — live checks need
  ssh idc02 + localhost curl, not a tailscale fetch.
- `parked: true` + a stale frame-fetch `error` in `/` is the idle-healthy
  state (YOLO_IDLE_POLL_MS=3000), not a fault — check `/pointer`
  `last_error` for real emit failures.
