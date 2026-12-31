# Outcome: program-catalog-surfaces-spec-gap-spec-gap

Verified live endpoint on `idc03:10000` and installed/activated `programs-catalog-regen.timer` on `idc03`.

## Verification Results

1. **Live endpoint (`https://idc03.taila0626a.ts.net:10000/programs`)**:
   - `GET /programs` → HTTP 200, valid rollup JSON (`ok: true`, `programs` map, `totals`).
   - `GET /programs?program=chaba-ci` → HTTP 200, valid single-program drill-down JSON.
   - `GET /programs?format=yaml` → HTTP 200, raw YAML (`docs/ssot/generated/programs.yml`).
2. **Timer & service on `idc03`**:
   - Ran `python3 scripts/render-jobs.py --host idc03 --install` in `~/CascadeProjects/chaba-tony-dell`, writing and enabling `programs-catalog-regen.service` and `programs-catalog-regen.timer`.
   - `systemctl --user is-active programs-catalog-regen.timer` → `active`.
   - Triggered `systemctl --user start programs-catalog-regen.service` → `status=0/SUCCESS` (`wrote /home/tony/CascadeProjects/chaba-tony-dell/docs/ssot/generated/programs.yml: 22 programs, 1045 cards (tagged=146, untagged=899)`).

## How to Verify

```bash
curl -sS https://idc03.taila0626a.ts.net:10000/programs | head -n 5
ssh idc03 "systemctl --user is-active programs-catalog-regen.timer"
```

```yaml
spec_coverage:
  - item: "Live verification on idc03:10000 and programs-catalog-regen.timer active on idc03"
    status: done
    note: "GET /programs (?program=chaba-ci, ?format=yaml) returned HTTP 200 on idc03:10000; installed and activated programs-catalog-regen.timer on idc03 via render-jobs.py --install and verified one service run exited 0/SUCCESS."

lessons: []
```
