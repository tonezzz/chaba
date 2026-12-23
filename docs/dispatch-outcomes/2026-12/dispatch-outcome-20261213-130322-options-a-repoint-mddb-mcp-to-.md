# dispatch 20261213-130322 — mddb :11023 parked-residue re-delete verification (card mddb-mcp-9000-fronts-primary-11023-chaba-569c59)

## What changed

- `scripts/ops/mddb-plane-residue-cleanup.py` — added `"ssot"` to `CMS_EXACT` so the migrate-then-delete residue tool routes the `ssot` collection to the :11027 content plane (matches `scripts/report-ada-debug.py`).
- `docs/ssot/jobs/infrastructure/2026-12-13-mddb-11023-parked-residue-redelete.yml` — verification trail: live census, husk-delete attempt, ada-cms-pages writer-leak finding, follow-ups.
- Board: created follow-up card `node-red-cms-live-report-11027-plane` (MEM-2295, backlog) for the deployed Node-RED flow + cms-audit.py `--publish` path that still write `ada-cms-pages` to :11023; posted progress comms on the dispatch card.

## What was found / done (verified live, 2026-12-13)

- **Approved re-delete target was already satisfied.** `POST :11023/v1/search` returns 0 hits for `chaba-lessons`, `chaba-glossary`, `kb-operations`, `kb-features`, `kb-development`, `kb-system`, `ssot`; `:11023/v1/stats` no longer lists them. `:11027` holds the live corpus (chaba-lessons 311, kb-* 29–295, ssot 1). The 10:39 residue sweep had already removed the regrown collections; no new chaba-*/kb-*/ssot writes landed since.
- **Empty content-plane husks remain and cannot be dropped via delete-collection.** `documents`, `infrastructure-ssot`, `ada-cms-pages-kk-dev` have documentCount 0 on :11023 (live copies on :11027: 275 / 19,284 / 18). `POST /v1/delete-collection` returned `{"status":"deleted","deletedCount":0}` for each, but the next FRESH `/v1/stats` (statsComputedAt 2026-12-13T06:11:57Z) still lists all three with unchanged revisionCount — the endpoint is a no-op at documentCount=0, so the husks keep shadowing MCP reads with empty results. Documented as an mddb finding; not hacked around in prod.
- **`ada-cms-pages` on :11023 was deliberately left in place.** It has 2 live docs — `nodred-live-demo` (updated 2026-12-13T06:07:22Z, written_by node-red) and `cms-audit-report` (updated 04:23:14Z, a poisoned 0-pass/0-fail run against the parked collection). Both are newer than their :11027 twins, and live writers still pin :11023: the deployed Node-RED flow POSTs every 5 min (repo copy `stacks/tony-dell/node-red/flows-cms-live-report.json` is already :11027 but was never re-imported) and at least one `cms-audit.py --publish` path resolves `MDDB_BASE_URL=:11023`. Deleting now would just recreate the trap; carded as MEM-2295. The :11023 cms-audit-report must NOT be migrated over the healthy :11027 report.
- Out of scope but noted: `:11023` also still lists ops-plane residue `ada-ha-scenario-reports` (24 docs; live writes on :11025) — the answered request covered content-plane chaba-*/kb-*/ssot only.

## Result / decision state

No chaba-*/kb-*/ssot residue remains on :11023 — the wrong-plane trap for the card's named collections is gone (MCP now returns empty rather than stale docs; agents still use :11027 REST per ssot.mcp.yml). Remaining content-plane shadow is `ada-cms-pages` (live writers — MEM-2295) plus three empty husks that need an mddb delete-collection fix or sentinel workaround. `ssot` is now covered by the residue-cleanup tool.

## How to verify

- `python3 - <<'PY'` style check: `POST :11023/v1/search {"collection":"chaba-lessons","query":"","limit":500}` → 0 hits vs `:11027` → 311; same for kb-*/ssot.
- `GET :11023/v1/stats` → no `chaba-*`/`kb-*`/`ssot` names; `ada-cms-pages` documentCount 2; husks `documents`/`infrastructure-ssot`/`ada-cms-pages-kk-dev` documentCount 0.
- `python3 -m py_compile scripts/ops/mddb-plane-residue-cleanup.py`; `python3 scripts/ssot-validate-refs.py` → OK (10045 files).
- Card MEM-2295 tracks the Node-RED/cms-audit writer repoint before `:11023/ada-cms-pages` can be deleted.

lessons:
- mddb `/v1/delete-collection` is a no-op on documentCount=0 collections — returns `status:deleted, deletedCount:0` but the empty collection entry stays in stats and keeps shadowing MCP reads; needs an mddb fix or sentinel add+delete workaround.
- mddb `/v1/stats` is cached (`statsComputedAt`/`statsAgeSeconds`, ~7min) — verify collection removal on a fresh statsComputedAt, not the cached payload.
- Deleting a parked collection while a live writer still pins :11023 just resets the trap clock — check `updatedAt`/`written_by` first (`nodred-live-demo` was updated minutes before the census).
- A parked-plane audit report can itself be poisoned: the :11023 `cms-audit-report` was a 0-pass/0-fail run against the 2-doc parked collection — diff content/provenance before migrating CMS docs across planes.
