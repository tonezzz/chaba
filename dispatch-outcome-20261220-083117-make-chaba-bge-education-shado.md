# dispatch outcome — chaba-bge-education-shadow timeout fix

Card: chaba-bge-education-shadow-times-out-dai-e44272
Date: 2026-12-20 · Host: mn01 (worktree) · Branch: dispatch/20261220-083117-make-chaba-bge-education-shado

## What changed

`scripts/ada/bge-lessons-shadow.py` (the unit's step 1) — root cause was
369 sequential `POST /lesson op=get` calls; each get rescans the whole
Education: wiki namespace server-side (~8s each ≈ 48min > 1800s
TimeoutStartSec), so steps 2 (`bge-hybrid-recall.py --build`) and 3
(`bge-education-shadow.py`) never ran.

- `sync()` now makes ONE `POST /lesson {op:"list", content:1}` call —
  the board-api wiki read path already bulk-returns wikitext body +
  meta per row (feature added for lesson-audit-scheduled; verified
  live on idc03). ~9s for all 369 lessons / 3.8MB.
- Added `meta.shadow_rev` = wiki revision timestamp (`row.modified`) on
  every `/v1/add`; a paged `/v1/search` of the shadow collection
  (1000/page cap, seen-set offset guard per embed-lane.py) builds
  key→rev once per run and skips re-embedding unchanged lessons.
- wp-source fallback kept: list rows without `content` (the wp branch
  ignores content:1) fall back to per-slug `op=get` — the old slow
  path, taken only when the bulk read can't supply a body.
- Drive-by (separate commit): repaired
  `docs/ssot/jobs/ops/2026-12-20-opencode-lane-con01-s0-s1.yml` —
  markdown-as-yml failing ssot-validate-all (the sweep's only error);
  prose preserved under `report: |` with jobs-doc front-matter.
- Trail doc: `docs/ssot/jobs/education/2026-12-20-bge-education-shadow-timeout-fix.yml`

## Verified live (mn01 → idc03 board-api + idc02 mddb-embed :11028)

- `op:list content:1` full corpus: 9.3s, 369 lessons, 3.8MB.
- First full `--sync` (all docs lacked shadow_rev): 366 writes,
  **2m50s** — worst case, ~6x under the 30min budget.
- Second `--sync` (steady state): 0 writes, 369 unchanged, **11.5s**.
- `bge-hybrid-recall.py --build`: 40.7s (24 collections, 6348 docs).
- `bge-education-shadow.py` (real args, 53 due lessons): 87.8s wall,
  0 vector errors.
- Projected unit total ≈ 3–5min vs TimeoutStartSec=1800.
- The shadow collection was fully re-synced during verification
  (idempotent upserts — same writes the 07:00 job would do).

## How to verify done-when

Next scheduled run 2026-12-21 07:00 ICT: after this branch merges,
idc03's `chaba-repo-sync.timer` (hourly) pulls it into
`~/CascadeProjects/chaba`; the unit then runs the new script.
`systemctl --user status chaba-bge-education-shadow.service` should
show `result=success` and `~/.local/share/bge-hybrid/docs.json` mtime
refreshes. Journal will show the sync line
`{"lessons": <changed>, "unchanged": ~369, ...}`.

## spec_coverage

- item: "Make chaba-bge-education-shadow.service finish within TimeoutStartSec=1800 on idc03"
  status: done
  note: "all three ExecStart steps measured live at ~3-5min total; unit-level proof lands on the 07:00 ICT run post-merge"
- item: "fetch lessons in bulk (add op=mget to board-api /lesson, or return content in op=list)"
  status: done
  note: "used existing op=list content:1 bulk read — no board-api change needed; verified 9.3s/369 lessons"
- item: "and/or parallelize with a small thread pool"
  status: done
  note: "not needed — bulk fetch removed the bottleneck; adds stay sequential (~0.6s each, embed-queue friendly)"
- item: "optionally skip unchanged lessons via meta.revision"
  status: done
  note: "meta.shadow_rev = wiki modified timestamp; steady-state sync 11.5s with 0 writes"
- item: "Done-when: next scheduled run (07:00 ICT) completes result=success and docs.json mtime refreshes"
  status: partial
  note: "cannot fire in-session — requires branch merge + idc03 repo-sync + timer; every step verified by direct execution instead"

lessons:
- "/lesson op=list content:1 already returns full wikitext body+meta in one call — per-slug op=get rescans the whole Education: namespace every time (~8s); never loop op=get for bulk reads."
- "mddb-embed /v1/search caps pages at 1000, ignores include_content (always returns contentMd), and may ignore offset — guard pagination with a seen-set (embed-lane.py pattern)."
- "Stamping a source-revision (wiki modified ts) into doc meta turns a full re-embed sync into a cheap diff — huge for units with embed-write budgets."
- "jobs/*.yml docs must be real YAML (title/card/date + block scalars for prose) — markdown-as-yml passes eyeball review but fails ssot-validate-all."
