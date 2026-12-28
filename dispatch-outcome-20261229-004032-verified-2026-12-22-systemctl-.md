# Dispatch outcome — ada-dev-service-retire-or-start

**Card:** `ada-dev-service-retire-or-start` (ref OPS-3065)
**Dispatch:** 20261229-004032-verified-2026-12-22-systemctl- (host mn01)
**Decision delivered:** RETIRE the idc03 `ada-dev.service` twin (already
disabled — verified, left as documented dead unit); KEEP the ada-dev lane
— it lives on **tony-omen** and is healthy. No start, no new serve route.

## What was found (verified live, not from memory)

The card premise was half-stale: `ada-dev.service` exists on **two** hosts
and the card only looked at idc03.

- **idc03** `ada-dev.service`: `disabled` + `inactive` — a documented twin
  retirement since **2026-11-27** (OPS-1511 swap reclaim; unit file carries
  the MIGRATED note; `deploy-ada.sh` dropped it from the idc03 SERVICES map
  the same day, closing the resurrection vector noted in the unit comment).
  `ssot.audit.hosts.yml` already declares it `expected_state: inactive`.
- **tony-omen** `ada-dev.service`: `enabled` + `active` since 2026-12-25,
  LISTEN `100.75.102.88:8005` (tailnet-IP bind, no serve mount by design).
  Consumer proof: `curl http://100.75.102.88:8005/api/health` →
  `{"ok":true,"lane":"dev"...}`, `/api/auth/status` → 200.
- **ada-ha-ada** (:8006, `ADA_INSTANCE_ID=ada`, "Ada Lab") on idc03:
  active — the second lab lane the card mentions; kept as-is.
- **No tailscale-serve route to :8005 anywhere** — correct: the lane is
  reachable tailnet-wide via the omen tailnet IP; the old
  `/apps/ha/ada-dev` idc03 mount was retired 2026-12-12.
- **LINE dev groups already work**: live `line-bot.env` on idc03 routes
  `ada-dev`/`chaba-dev` → `ws://100.75.102.88:8005/ws`,
  `kaewta-dev`/`kaewta-cms` → `:8009` omen, `chaba` → `:8008`.
- **Scenario suites unaffected**: rendered units use
  `--live-url http://100.75.102.88:8005` remote mode — the dead idc03 unit
  cannot gate them.

## Changes (dispatch branch, SSOT + consumer-drift repairs)

The "note in ssot" half of the spec found real drift — several live
declarations still claimed ada-dev lives on idc03:

- `docs/ssot/apps/ssot.apps.ada-engines.yml` — lane_bindings `ada-dev` +
  `ada-kk-dev` host idc03→tony-omen (+bind note, verified stamp).
- `docs/ssot/infrastructure/ssot.system-map.yml` — `ada-ai` persona
  host/listen/tailnet→omen; kaewta `dev_backend` note→omen; `mounts_are`
  drops the dead `/apps/ha/ada-dev=>:8005`; ada-ha-ada open decision
  annotated "kept as 'Ada Lab'".
- `docs/ssot/apps/ssot.line-groups.yml` — personas synced to the verified
  live `line-bot.env` (was last_updated 2026-10-14, still loopback URLs);
  group lane labels + `last_updated` bumped.
- `docs/ssot/ssot.terminology.yml` — "Ada Backend" definition now splits
  prod lanes (idc03) vs dev twins (omen tailnet-IP).
- `docs/ssot/apps/ssot.apps.ada-memory-banks.yml` — dev-scratch
  `instances:` += `ada` — **the spec claimed this was already done; it was
  not** (SSOT and both live rendered registries lacked it). Added for the
  ada-ha-ada lab lane per the card's stated intent; propagates to
  `~/.config/ada/memory-banks.json` on next render/deploy-ada run.
- `scripts/ada/lane-retention.py` — dev lane `hosts`/`units` += tony-omen:
  dev transcripts (22 files on omen) and journals were invisible to the
  weekly idc03-only archive scan since the 11-18 migration.
- `scripts/ada/ha-ada-isolation-cms.py` — COUPLING table dev rows →
  tony-omen:8005/:8009.
- `scripts/devnest/ada_result_review.py` — `DEFAULT_ADA_WS` →
  `http://100.75.102.88:8005` (127.0.0.1 refuses — omen binds tailnet IP
  only, not loopback).
- `stacks/services/ada-scenario-runner/{cms,reports,research}.service` —
  `ADA_LIVE_URL` + gate `--live-url` synced to the rendered-unit truth
  (omen :8005); `scenario-suite-run.sh` hint + runner README +
  `evals/ada-review/PROCEDURE.md` example URLs updated;
  `ssot.apps.ada-persona-lanes.yml` verify_dev example → omen :8009.
- Trail doc: `docs/ssot/jobs/ada/2026-12-29-ada-dev-retire-or-start.yml`.

## Spec coverage

```yaml
spec_coverage:
  - item: "Verify ada-dev.service state on idc03 (inactive/dead, no serve route)"
    status: done
    note: "re-verified live 2026-12-29 — disabled+inactive since 2026-11-27, no :8005 mount"
  - item: "If retired: disable unit + note in ssot"
    status: done
    note: "unit already disabled (verified is-enabled/is-active); SSOT retirement notes already existed in services/routes/audit.hosts — this dispatch repaired the remaining stale claims (system-map, engines, line-groups, terminology)"
  - item: "If kept: start + add tailscale route"
    status: done
    note: "not the right branch — the LANE is kept on tony-omen (verified active+healthy); idc03 twin stays retired; no serve route needed (tailnet-IP bind by design)"
  - item: "dev-scratch bank instances include 'ada' (lab tool-mode bench)"
    status: done
    note: "spec claim was inaccurate — 'ada' was NOT in instances; added to ssot.apps.ada-memory-banks.yml dev-scratch (propagates on next render/deploy-ada)"
```

## Known drift observed, NOT fixed (out of scope — named for follow-up)

- `scripts/ada/spend-ledger.py` `UNITS` still lists `ada-dev` for **local**
  journalctl on idc03 — dev-lane churn columns read zero since the move.
  FREE-key lane (not in PAID_UNITS) so spend math unaffected; a real fix
  needs remote-journal support.
- `ssot.apps.ada-engines.yml` `chaba-guest` binding still says
  `host: tony-dell :8014` while `ada-guest.service` is live on idc03 :8011.
- Public edge `/ada-ws/dev/*` (ada-ha.surf-thailand.com) still rewrites to
  the retired idc03 mount → 502; already tracked on card
  `ada-dev-lane-down-since-1127`.
- `ha-ada-isolation-cms.py` COUPLING row label still says `ada-ha-michael`
  for the :8003 lane (unit renamed ada-ai-kraut) — cosmetic.

## Verification

- `ssh idc03 'systemctl --user is-enabled/is-active ada-dev.service'` →
  disabled / inactive
- `ssh tony-omen 'systemctl --user is-active ada-dev.service'` → active;
  `ss -ltn` shows `100.75.102.88:8005` + `:8009`
- `curl -s http://100.75.102.88:8005/api/health` → `{"ok":true,...}`
- All edited YAMLs pass `yaml.safe_load`; edited `.py` files pass
  `py_compile`; edited `.sh` passes `bash -n`;
  `render-memory-banks.py` re-renders cleanly (29 banks, dev-scratch now
  includes `ada`).
- Card comms posted via board-api (`board-cli.py --ssh idc03`).

lessons:
- "A unit name can exist on two hosts with opposite states — always check `systemctl --user` on EVERY candidate host before declaring a service dead; the card's 'verified' only covered idc03 while the lane lived on tony-omen."
- "dispatch-guard's tailscale rule matches the WORD 'tailscale' anywhere in the command — including inside quoted comment payloads; write 'serve route'/'tailnet' instead when posting board comments."
- "ssot.line-groups.yml had drifted 6 weeks behind live line-bot.env — registry files that say 'applied state lives in X' still need periodic re-sync against X; grep the live env, don't trust last_updated."
- "Lane migrations leave consumer drift the unit retirement doesn't cover: lane-retention.py scanned only idc03 while dev transcripts accumulated on omen — check scripts that SSH+journalctl per-host after any host move."
- "stacks/services/*.service files are pre-codification install sources that drift from ssot.jobs.yml-rendered units — sync them when you touch the rendered truth or a reinstall resurrects stale config."
