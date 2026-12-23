# MacBook stay-on bundle — 2026-11-27

## Before (read-only verified)
- Host: `tony-macbook` (Ubuntu 26.04, Linux 7.0.0-44-generic), AC `ADP1/online=1`, BAT0 `Charging`, ~12.7%, 29 W, capacity 100% (76.3002 Wh vs 75.24 Wh design). No `charge_control_*` in `/sys/class/power_supply/BAT0`.
- HA `automation.mac_plug_charge_band_80_60`: state `on`, last_triggered 2026-11-27T02:20Z. `switch.mac_plug`: `on`; history shows OFF from ~2026-11-26T16:10Z (23:10 +07) for hours.
- MacBook boots: previous boot ended 2026-11-26 23:27:40 +07; current boot started 2026-11-27 09:06:42 +07 (manual power button).
- `gsettings org.gnome.settings-daemon.plugins.power sleep-inactive-battery-type = 'suspend'`; `sleep-inactive-ac-type = 'nothing'`.
- `/etc/systemd/logind.conf.d/hibernate.conf`: `HandleLidSwitch=suspend-then-hibernate`.
- `/etc/systemd/sleep.conf.d/hibernate.conf`: `HibernateMode=shutdown`, `HibernateDelaySec=7200`.
- `macbook-day-awake` daemon running (07:00-23:00 window) but its block inhibitor was not visible in `systemd-inhibit --list`.

## Approved changes (1+2+3)
1. Turn OFF `automation.mac_plug_charge_band_80_60` in HA (keep plug permanently on).
2. Set GNOME `sleep-inactive-battery-type` to `nothing` (AC already `nothing`).
3. Apply `scripts/ops/macbook-disable-hibernate.sh`: `HandleLidSwitch=suspend-then-hibernate` -> `suspend` (backup created by script), so lid-close suspends with reliable resume instead of broken hibernate->cold boot.

## Applied and verified (2026-11-27)
1. HA `automation.mac_plug_charge_band_80_60` turned OFF via REST `automation.turn_off` (admin token read from `telemetry-ha-push.env`, never printed); GET confirms state `off`, last_changed 2026-11-27T03:12:34Z.
2. `gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-battery-type nothing`; verified both battery and AC now `nothing`.
3. Ran existing `scripts/ops/macbook-disable-hibernate.sh` via SSH + `sudo -S` (password supplied through the secret card). `hibernate.conf` now contains `HandleLidSwitch=suspend`; backup at `/etc/systemd/logind.conf.d/hibernate.conf.bak-20261127-101324`; logind restarted. Effective config shows `HandleLidSwitch=suspend` (later drop-in overrides `headless-crd.conf`'s `ignore`).
4. Post-check: `ADP1/online=1`, `BAT0/status=Charging`, HA automation `off`, both GNOME idle types `nothing`.

## charge_control_* assessment
- `/sys/class/power_supply/BAT0` on both `tony-macbook` and `tony-omen` has no `charge_control_*` / `charge_threshold` attributes.
- Per `docs/ssot/jobs/home-assistant/2026-11-24-omen-battery-charge-band.yml`, Omen's `hp_bioscfg` publishes only `Sure_Start` — no battery charge-limit BIOS setting exposed to Linux.
- Therefore no OS-level charge cap is available on either host; the smart plug cycle is the only hardware lever, and it conflicts with permanent uptime.

## Rollback
- HA: `automation.turn_on` with entity `automation.mac_plug_charge_band_80_60`.
- GNOME: `gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-battery-type suspend`.
- Lid: restore `hibernate.conf.bak-<timestamp>` and `sudo systemctl restart systemd-logind`.
