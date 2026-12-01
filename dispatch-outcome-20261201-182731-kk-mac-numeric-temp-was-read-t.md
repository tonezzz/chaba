# dispatch-outcome — device-telemetry-smctemp-darwin

## Result: DONE — no code change required; verified live

The card spec described `scripts/device-telemetry/agent.py` `_temps()` as
only trying `/opt/homebrew/bin/osx-cpu-temp` on Darwin. That was true when
the card was filed, but the smctemp probe order was already merged to
master in commit `ad9ffa2702` ("thermal policy: Ansible-managed 60C gate,
80C HA warning, hottest-zone reporting", 2026-11-26) — before this dispatch
ran. This worktree's `agent.py` is identical to `origin/master` (clean
diff), and it already implements exactly the requested probe order:

- `_smctemp_zones()` tries `~/.local/bin/smctemp -c` / `-g` then bare
  `smctemp` (launchd PATH misses `~/.local/bin`, so absolute first),
  `/opt/homebrew/bin/osx-cpu-temp` kept as CPU-only fallback,
  `_thermal_pressure()` (powermetrics Nominal/Moderate) unchanged.
- Plausibility gate `0 < t < 150` rejects the 0.0C Apple Silicon reading;
  `.temp-cache.json` TTL cache covers transient SMC misses.

## Live verification (done-when)

- MDDB `device-telemetry/kk-mac/latest` (mdbl :11026 `/v1/get`):
  `temp_c=43.3`, `temp_zones={cpu:40.0, gpu:43.3}`,
  `temp_source=live`, `thermal_pressure=Nominal`, doc age ~4min.
- HA `https://tony-omen.taila0626a.ts.net:8123` (long-lived token):
  - `sensor.kk_mac_temp` = `42.2` °C (numeric, state_class measurement,
    `temps` attr `{cpu:40.0, gpu:42.2}`)
  - `sensor.kk_mac_temp_cpu` = `40.0`, `sensor.kk_mac_temp_gpu` = `42.2`
  - `sensor.kk_mac_temps` = `gpu:42.2°,cpu:40°`
  - `binary_sensor.kk_mac_temp_high` = `off`
- The presence of a `gpu` zone proves the deployed kk-mac beacon runs the
  smctemp code path (gpu is only read via `smctemp -g`).

## Files changed

None — worktree diff vs origin/master is empty. Deliverable is the
verification + card comms entry.

## How to verify

```
# MDDB latest doc
curl -s -X POST http://100.102.134.91:11026/v1/get \
  -H 'content-type: application/json' \
  -d '{"collection":"device-telemetry","key":"kk-mac/latest","lang":"en"}'

# HA sensor
curl -s -H "Authorization: Bearer $HA_LONG_LIVED_TOKEN" \
  https://tony-omen.taila0626a.ts.net:8123/api/states/sensor.kk_mac_temp
```

## Lessons

- Card specs can go stale between filing and dispatch — always diff the
  worktree against origin/master before writing code; this card's entire
  ask was already merged two days prior.
- `smctemp` exposes both cpu (`-c`) and gpu (`-g`); per-zone
  `sensor.<dev>_temp_<zone>` entities are emitted automatically by
  `telemetry-ha-push.py` from `temp_zones`.
- MDDB `/v1/get` requires `lang` in the body; omitting it returns HTTP 400.
