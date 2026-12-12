# Dispatch outcome — netdata-alert-email-flood-idc02-cpu (OPS-2224)

## What was done

Root-caused and fixed the Netdata-Cloud email flood at the alarm layer
(card option a — hysteresis/duration tuning).

Verified live before changing anything:

- idc02 runs **native** netdata v2.13.0 (`/usr/sbin/netdata`,
  `/etc/netdata/health.d/` empty before this change) streaming metrics to
  the tony-omen parent (docker `netdata/netdata:stable`, state at
  `~/netdata/{etc,lib,cache}`).
- Both share ONE Netdata Cloud claim (`claim_id
  b56743a2-486d-47d4-99a9-ad7d12f7e47c`) — parent claims the room, all 8
  streaming children inherit it, so each child's own alarm transitions
  generate the `no-reply@netdata.cloud` mails.
- The flapping alarm is stock `template: 10min_cpu_usage` on
  `system.cpu`: warn>85 / crit>95, exit deadband only 75/85,
  `delay_up_duration=0`, down-only 15m debounce. idc02's 10-min CPU avg
  oscillates 73–96% → **17 warn/crit/clear transitions in 7d** (idc03:
  ~47). Every transition = one email.
- The tony-omen parent does **not** re-evaluate child alarms
  (`health enabled = auto`; its alarm_log holds only
  `hostname=tony-omen` entries) — each child's own `health.d` is the only
  evaluation point, so the fix had to land on the children.

## Changes (commit 7850e2373b5 on dispatch branch)

- `ansible/playbooks/netdata-alarm-tuning.yml` (new) — installs
  `/etc/netdata/health.d/chaba-cpu-usage.conf` (root:root 0644), a
  same-name `template: 10min_cpu_usage` override (user health.d beats
  stock), then `netdatacli reload-health` via handler. Idempotent;
  `--check --diff` clean; targets default to
  `netdata_alarm_tuning_hosts=[idc02,idc03]`, overridable with `-e`.
- `ansible/README.md` — playbook listed.
- `docs/ssot/jobs/monitoring/2026-12-12-netdata-alert-email-flood-idc02.yml`
  — full decision record, method, verify + rollback.

Tuned values: warn enter 88 / exit 65, crit enter 97 / exit 80,
`delay: up 1h down 1h multiplier 2 max 8h`, `to: sysadmin` kept.

## Deployed + verified live

- `ansible-playbook playbooks/netdata-alarm-tuning.yml --limit idc02` —
  changed=1, handler ok. API verify: `source=` now
  `/etc/netdata/health.d/chaba-cpu-usage.conf`, `delay_up_duration=3600`,
  `delay_down_duration=3600`, `delay_multiplier=2.0`,
  `delay_max_duration=28800`, warn/crit exprs updated. Value 96.4% —
  latches WARNING silently instead of flapping.
- Same for `--limit idc03` (verified flapping worse, same class) —
  verified via API (`source=` override, delays live, value 89.2%).
- Recheck `--check --limit 'idc02,idc03'` → changed=0 both (idempotent).

## Expected effect / how to verify

Transitions should drop from ~2–15/day/host to only genuine state
changes (1h sustained-breach entry, 1h recovery, 2×→8h backoff). Watch
the gmail `Netdata-Alerts` label over coming days; if residual flapping
persists, widen the deadband further or use Netdata Cloud UI silencing
rules (option b — no agent-side knob reroutes cloud mail).

Verify:

```
ssh idc02 'curl -s "http://127.0.0.1:19999/api/v1/alarms?alarm=10min_cpu_usage"'
# source=/etc/netdata/health.d/chaba-cpu-usage.conf, delay_up=3600
ssh idc02 'curl -s "http://127.0.0.1:19999/api/v1/alarm_log?after=-604800&points=100000"' \
  | count name=10min_cpu_usage status in WARNING/CRITICAL/CLEAR
```

Rollback: `rm /etc/netdata/health.d/chaba-cpu-usage.conf` on the host +
`sudo netdatacli reload-health`.

## Notes

- Card option (b) was rejected: cloud email is driven by Netdata
  Cloud's shared claim + notification routing, not the agent's
  `health_alarm_notify.conf`; hysteresis achieves the goal while keeping
  the alert signal.
- `to: silent` was rejected — it would hide genuine pegged-CPU events.
- Root-cause CPU saturation on idc02/idc03 is tracked by separate cards
  (idc02-memory-swap-pressure-investigation, idc03-cpu-saturation) —
  this change only stops the mail noise, not the pressure.
- Also observed (not in scope): idc02 has a broken user-scope
  `netdata.service` crash-looping (status=203/EXEC, ~27k restarts) —
  already noted as card-worthy cleanup in
  docs/ssot/jobs/infrastructure/2026-12-05-idc02-memory-pressure.yml.

## lessons:

- ssh + ansible become (vault) both work from dispatch worktrees on
  tony-macbook — live verification and converge are possible
  unattended; always `--check --diff` first.
- Netdata streaming fleet: parent does NOT re-evaluate child alarms
  (`health enabled = auto`); each child's own `/etc/netdata/health.d`
  is the only tuning point. All children share the parent's cloud
  claim_id → child transitions = cloud emails.
- Same-name `template:`/`alarm:` in user `health.d/` overrides stock —
  verified via `/api/v1/alarms?alarm=<name>` `source=` field.
- `netdatacli reload-health` needs root on native installs
  (`/run/netdata/netdata.pipe` is root-only); ansible `become` handler
  handles it.
- ssh `grep -v` display filters can silently eat evidence — the deployed
  file's `warn:` line contains the literal `$WARNING` and vanished from
  filtered output; verify via the API fields, not eyeballed file dumps.
