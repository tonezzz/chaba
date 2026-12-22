# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 142951)

## Summary

Third re-dispatch of the 2-item spec-gap remainder. **Item (3) re-confirmed
DONE live**: `writeAdmission{inflight:0, limit:16, refused:0}` in
`/v1/health` on the deployed `2.19.14-vectorskip` image, and 5,973
"write admission saturated" 503 fast-fails in the 24h mddb-cms journal —
backpressure is actively refusing writes instead of letting handlers
pile up for 39min.

**Verify item: partial window green, 24h auto-remeasure armed.** The
meaningful window opened ~12:20 ICT today (last wedge-watchdog restart
12:18, after all remediation landed). Measured 12:20→14:35: 67 canary
probes, 66 ok / 1 fail, all-probe p95=0.1s, queue max=13, zero watchdog
restarts, zero cms starts — PASS on all axes but only ~2.25h of the
required 24h has elapsed; the bar cannot honestly close before ~12:20
2026-12-23.

Instead of leaving the spec-gap chain to burn another measurement
dispatch every few hours, this dispatch armed a **one-shot transient
systemd timer on idc03** (`mddb-embed-verify-24h.timer`, fires
2026-12-23 13:00:00 +07) running the new
`scripts/mddb/verify-add-bar-post.py`: it re-runs
`verify-add-bar.py --host localhost --since "24 hours ago"` at fire time
and POSTs the verdict + per-axis evidence to this card via board-api
(from=`mddb-verify-timer`). Read-only (journalctl + one comment POST),
self-destructs after firing (`--collect`). Timer confirmed armed;
script dry-run validated on idc03. Canonical script copy is in this
commit; the timer calls an identical `~/.local/bin/` copy placed
directly so firing doesn't depend on merge→repo-sync timing.

Note: verify-closeout auto-close was evaluated and is NOT available —
this card's `action.lane=devin` is outside
`verify_closeout.auto_close_lanes: [free_lane]` (ssot.kanban.yml), so
even a structured `verify:` block could not self-close it. The timer
posts evidence; a dispatch/human declares spec_coverage.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-22 14:35 +07: /v1/health writeAdmission{inflight:0,limit:16,refused:0} on 2.19.14-vectorskip; 5973x503 'write admission saturated' fast-fails in 24h journal. Decision+impl+deploy trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml, 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "window 2026-12-22 12:20->14:35 +07 measured PASS (67 probes, p95=0.1s, queue max=13, 0 watchdog restarts) but only ~2.25h of required 24h elapsed — cannot declare done before ~12:20 2026-12-23. Auto-remeasure armed: transient timer mddb-embed-verify-24h on idc03 fires 2026-12-23 13:00 +07, runs scripts/mddb/verify-add-bar-post.py, posts verdict to this card. Trail: docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-24h-auto-remeasure.yml"

## Files changed

- `scripts/mddb/verify-add-bar-post.py` — new: runs verify-add-bar.py
  and posts the verdict to a kanban card (timer payload; reusable for
  any future time-gated verify window)
- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-24h-auto-remeasure.yml`
  — trail doc: partial-window numbers, armed-timer details, limits,
  next steps
- `dispatch-outcome-25691222-142951-remainder-of-mddb-embed-throug.md`
  — this doc

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  → NEXT 2026-12-23 13:00:00 +07.
- `ssh idc03 'curl -s http://100.102.134.91:11027/v1/health'` →
  `writeAdmission` block present (note: service binds the tailscale IP,
  not 127.0.0.1).
- After the timer fires: card comms carries a `[verify-bar]
  auto-remeasure` entry with VERDICT=PASS|FAIL and per-axis evidence.
- Manual re-measure any time:
  `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"`.

lessons:
- "mddb-cms on idc03 binds 100.102.134.91:11027 (tailscale IP), not 127.0.0.1 — curl to localhost returns 000; journal-based tools are unaffected but HTTP probes must use the tailscale addr."
- "Time-gated verify bars ('sustained X over 24h') shouldn't burn re-dispatch cycles: arm a one-shot transient systemd-run --user --on-calendar timer whose payload re-measures and posts evidence to the card; verify-closeout can't substitute when action.lane is outside auto_close_lanes."
- "Transient timers don't survive host reboot — for a 24h window on a host that rebooted twice this week, note the re-arm recipe in the trail doc so a re-carded dispatch can re-arm in one command."
- "verify-add-bar-post.py resolves verify-add-bar.py via VERIFY_ADD_BAR env -> sibling -> canonical exec-checkout path, so a ~/.local/bin timer payload still finds the repo script without depending on merge timing."
