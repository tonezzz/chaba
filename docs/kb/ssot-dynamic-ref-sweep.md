---
category: operations
---

# SSOT dynamic-reference sweep

Audit tool: `scripts/ops/ssot-ref-sweep.py` (added 2026-12-30).

## What it does

Scans every `docs/ssot/**/*.yml` for the three dynamic-reference forms
defined in `docs/ssot/infrastructure/ssot.dynamic-references.yml`
(`${ssot("path","key")}` interpolation, `__ref__` objects, `!ssot_ref`
tags) and resolves each through `mcp_debug.ssot`'s own code path —
the same resolution `mcp_query_ssot`/`mcp_ssot_get` perform for real
consumers. Also reports YAML files that fail to parse (invisible to
`yaml.safe_load` consumers and to the SSOT search index).

```bash
python3 scripts/ops/ssot-ref-sweep.py          # human report
python3 scripts/ops/ssot-ref-sweep.py --json   # machine-readable
# exit 1 on any BROKEN ref or YAML load failure
```

`${ssot(...)}` literal placeholders in prose are classified
`placeholder`, not broken.

## First run — 2026-12-30 findings

- 11,864 files scanned, 38 ref expressions, **zero real dangling refs**.
  All production refs (ssot.home-assistant*.yml, ssot.services.yml)
  resolve against `ssot.values.yml`.
- 1 tracked malformed YAML fixed in the same change:
  `docs/ssot/jobs/trading/2026-12-30-settrade-api-productize.yml` —
  five narrative list items contained `: ` inside plain scalars
  (`- client lib: eval_js transport` etc.); converted to `>-` folded
  scalars. Content unchanged.
- Doc trap fixed: `ssot.mcp-debug.yml` tool_examples note used the
  bare `${ssot("ssot.values.yml", ...)}` shorthand, which does NOT
  resolve — refs need the full repo-relative path. Corrected to
  `docs/ssot/infrastructure/ssot.values.yml`.
- Remaining "broken" rows are intentional: `${ssot(...)}` placeholders
  and the documented anti-pattern example in
  `ssot.dynamic-references.yml` (`bad:` self-reference).

## Caveats

- Untracked local files under `docs/ssot/jobs/` are scanned too —
  three stray untracked job files in the tony-dell mirror were found
  malformed (left alone; they're not repo content).
- Narrative `${ssot(...)}` in job write-ups is expected; only refs in
  live consumer SSOTs (infrastructure/, jobs/ specs) are actionable.
- Candidate follow-up: wire into conformance-frontier or a periodic
  job if ref count grows (currently ~30 real refs — manual runs suffice).
