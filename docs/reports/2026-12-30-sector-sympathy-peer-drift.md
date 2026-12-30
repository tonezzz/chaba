# Sector-sympathy peer drift after single-name jumps

Card `sector-sympathy-lag-peer-drift-after-sin-1ac82f` (OPS-3661). Generated 2026-12-30 by `experiments/gold-thb-usd-causality/research/sector_sympathy_peer_drift.py`.

## Design

- Event: scored name realizes |ret| > 2% (set_jump_risk_scores.csv): 41705 events on 29 symbols.
- Peers: same-sector members from set_pit_sectors.csv with set_pit_stocks_tr total-return panels (188 panels loaded); event name and same-day-event peers excluded.
- Forward peer returns at h=[1, 2, 3, 5] trading days from close of event day; equal-weight basket per event, aggregated to sector-day observations (29299 event / 38080 baseline sector-days).
- sym_ret = sign(event ret) x peer fwd ret; positive = sympathy (peers drift the same direction as the shock).

## Pooled results (sector-day obs)

excess = event peer raw ret minus baseline mean; matched = baseline restricted to non-event days whose peer basket already moved >=+0.5% in the shock direction on day d (sector-momentum control).

| h | up sym_ret | dn sym_ret | all sym_ret | baseline raw peer ret | up xs base | dn xs base | up xs matched | dn xs matched |
|---|---|---|---|---|---|---|---|---|
| 1 | n=15242 mean=+24.5bp se=4.2bp t=+5.81 | n=14057 mean=-2.7bp se=5.2bp t=-0.52 | n=29299 mean=+11.5bp se=3.3bp t=+3.44 | n=38080 mean=+14.0bp se=2.3bp t=+6.12 | +10.5bp | -11.3bp | +3.7bp | -5.7bp |
| 2 | n=15241 mean=+40.2bp se=4.9bp t=+8.24 | n=14057 mean=-4.9bp se=5.7bp t=-0.86 | n=29298 mean=+18.6bp se=3.7bp t=+4.98 | n=38071 mean=+22.9bp se=2.7bp t=+8.58 | +17.4bp | -18.0bp | +2.0bp | -7.9bp |
| 3 | n=15239 mean=+55.3bp se=6.0bp t=+9.23 | n=14057 mean=-11.4bp se=6.5bp t=-1.75 | n=29296 mean=+23.3bp se=4.4bp t=+5.28 | n=38063 mean=+32.5bp se=3.3bp t=+9.83 | +22.8bp | -21.1bp | +1.5bp | -11.4bp |
| 5 | n=15236 mean=+81.5bp se=7.4bp t=+11.03 | n=14055 mean=-27.4bp se=7.7bp t=-3.57 | n=29291 mean=+29.2bp se=5.3bp t=+5.48 | n=38048 mean=+51.7bp se=4.0bp t=+12.83 | +29.8bp | -24.3bp | -0.2bp | -9.7bp |

## Yearly stability (all sectors, sym_ret)

- h=1: 25/27 years positive (frac=0.9259259259259259), mean-of-year-means=+11.5bp
- h=5: 23/27 years positive (frac=0.8518518518518519), mean-of-year-means=+28.0bp

## Per-sector sym_ret (all signs pooled)

| sector | h=1 | h=2 | h=3 | h=5 |
|---|---|---|---|---|
| BANK | +17.0bp (n=3759) | +19.4bp (n=3759) | +24.3bp (n=3759) | +28.7bp (n=3758) |
| COMM | +18.9bp (n=1736) | +22.1bp (n=1736) | +25.1bp (n=1736) | +28.7bp (n=1736) |
| ENERG | +9.0bp (n=4752) | +17.1bp (n=4752) | +17.7bp (n=4751) | +25.7bp (n=4750) |
| ETRON | +14.5bp (n=4588) | +27.9bp (n=4587) | +41.7bp (n=4586) | +40.2bp (n=4586) |
| FIN | +5.3bp (n=1344) | +15.4bp (n=1344) | +20.8bp (n=1344) | +23.8bp (n=1344) |
| FOOD | +6.5bp (n=1673) | +6.4bp (n=1673) | +9.6bp (n=1673) | +17.9bp (n=1673) |
| HELTH | -11.8bp (n=2043) | -7.0bp (n=2043) | -3.7bp (n=2043) | +21.2bp (n=2043) |
| ICT | +13.1bp (n=3149) | +24.8bp (n=3149) | +27.1bp (n=3149) | +34.9bp (n=3149) |
| PROP | +17.0bp (n=4222) | +22.7bp (n=4222) | +26.0bp (n=4222) | +29.1bp (n=4220) |
| TRANS | +11.2bp (n=2033) | +16.3bp (n=2033) | +20.3bp (n=2033) | +26.5bp (n=2032) |

## Co-move split (mechanism check)

Peer basket day-d return aligned to shock direction; 'same' = peers already moved >=+0.5% with the shock on day d, 'flat_opp' = flat or opposite. sym_ret pooled across signs.

| group | h=1 | h=2 | h=3 | h=5 |
|---|---|---|---|---|
| same | +13.8bp (n=16870, t=+8.4) | +26.4bp (n=16869, t=+10.8) | +34.0bp (n=16868, t=+10.1) | +39.5bp (n=16866, t=+8.3) |
| flat_opp | +8.3bp (n=12429, t=+1.1) | +8.0bp (n=12429, t=+1.0) | +8.9bp (n=12428, t=+0.9) | +15.3bp (n=12425, t=+1.4) |

## Episode-collapse robustness (>5d gap per symbol)

- h=1: n=6962 mean=+8.2bp se=8.0bp t=+1.02
- h=2: n=6962 mean=+13.1bp se=8.4bp t=+1.55
- h=3: n=6962 mean=+15.9bp se=10.2bp t=+1.56
- h=5: n=6960 mean=+18.5bp se=12.3bp t=+1.50
