# Dispatch Outcome: program-catalog-surfaces-spec-gap

## What was found
- In this worktree (branched from `master`), `scripts/board/board-api.py` already has `GET /programs` (lines 10624-11651) and `systemd/generated/idc03/programs-catalog-regen.{service,timer}` already exist.
- Live verification on `idc03` showed the deployment has not landed on `idc03` yet:
  - `curl -sS -w "\nHTTP_CODE:%{http_code}\n" "https://idc03.taila0626a.ts.net:10000/programs"` returned `HTTP_CODE:404` (`{"error": "not found"}`); `grep -n '/programs' scripts/board/board-api.py` in `~/CascadeProjects/chaba-tony-dell` on `idc03` returned no matches.
  - `systemctl --user is-active programs-catalog-regen.timer` on `idc03` returned `inactive`, and `~/.config/systemd/user/programs-catalog-regen.*` does not exist yet.
- Per dispatch rails (do not touch `~/CascadeProjects/chaba-tony-dell` or deploy), no changes were made in the worktree (`no-op` posted to card comms).

## How to verify (once idc03 pulls & converges)
1. `curl -sS "https://idc03.taila0626a.ts.net:10000/programs" | head -n 20` -> HTTP 200 JSON rollup.
2. `ssh idc03 "systemctl --user is-active programs-catalog-regen.timer"` -> `active`.

```yaml
spec_coverage:
  - item: "Live verification on idc03:10000 and programs-catalog-regen.timer active on idc03"
    status: not-done
    note: "idc03 served checkout has not pulled/restarted board-api yet (GET /programs -> 404) and programs-catalog-regen.timer is not yet installed/active on idc03 (inactive)."

lessons: []
```
