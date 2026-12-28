# evals/opencode-lane/out/opencode-doc-draft-pool-proof-20261228-b.md

## Opencode Staged-Dispatch Lane Pool Report

This document provides a repo-grounded overview of the opencode staged-dispatch lane pool, as cataloged in `docs/ssot/infrastructure/ssot.devnest-lanes.yml`.

### Pool Overview & Status

Per `docs/ssot/infrastructure/ssot.devnest-lanes.yml` (under the `free-opencode` lane entry, lines 220–227), runners with opencode installed and `OPENCODE_LANES=1` form the staged-dispatch lane pool. As of **2026-12-28**, all four designated pool hosts—**idc02**, **con01**, **mn01**, and **tony-omen**—operate at lane stage **S3** (with mn01 and tony-omen fast-tracked under **OPS-3530**):

- **idc02**: Proven staged-pool member at lane stage **S3**.
- **con01**: Pool member fast-tracked to lane stage **S3** on **2026-12-23**.
- **mn01**: Enabled with `OPENCODE_LANES=1` since **2026-12-20** (`ops-opencode-lanes-mn01-omen`) and compiled staged-pool members since **2026-12-28** (**OPS-3530**), reaching lane stage **S3**.
- **tony-omen**: Enabled with `OPENCODE_LANES=1` since **2026-12-20** (`ops-opencode-lanes-mn01-omen`) and compiled staged-pool members since **2026-12-28** (**OPS-3530**), reaching lane stage **S3**.

### Citations & References
- **SSOT Catalog**: `docs/ssot/infrastructure/ssot.devnest-lanes.yml` (`free-opencode` target host specification, lines 220–227).
- **Associated Operations**: `OPS-3530` (staged-pool compilation and fast-track for mn01 and tony-omen as of 2026-12-28).
