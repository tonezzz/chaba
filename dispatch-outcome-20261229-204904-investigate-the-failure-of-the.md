# Dispatch outcome — timer-alert-idc03-llm-usage-digest

## Root cause (identified — three stacked defects)

`llm-usage-digest.service` on idc03 failed every recorded run
(job-runs.jsonl: 12-23 → 12-29, all rc=1 exit-code; daily 07:20 +07):

1. **PRIMARY — DB moved.** `podman exec litellm-db psql` assumed a
   local container. The LiteLLM backend moved idc03 → idc02 on
   2026-12-06 (MEM-1879); idc03's litellm/litellm-db units are masked,
   no container exists → `RuntimeError: no container with name or ID
   "litellm-db"`.
2. **Fallback was dead on arrival.** The LITELLM_MASTER_KEY fallback
   called `GET /global/spend/report` — LiteLLM-Enterprise-gated;
   live probe returns HTTP 400 "You must be a LiteLLM Enterprise
   user". It could never have worked → unhandled HTTPError → exit 1.
3. **Publish path also broken.** `post_report` sent `{slug, note}` to
   board-api `/report` → mode=note requires an existing page (400
   "no such page ada-cms-pages/llm-usage-digest") AND collapses
   markdown to a single session-log bullet anyway. The dossier page
   never existed, so publish would have failed even with data.

## Fix applied (branch `dispatch/20261229-204904-...`)

`scripts/litellm/usage-digest.py`:
- `psql()` — local `podman exec` first, ssh fallback to
  `$LITELLM_DB_SSH_HOST` (default `idc02`) via `shlex.join` (SQL
  quoting survives the remote shell). Covers all three psql callers.
- spend API fallback → `/global/spend/models` (verified 200; lifetime
  per-model totals — degraded but honest, source string says so).
- `post_report()` → `/report` create-mode `{slug,title,content_md}`:
  reads prior dossier via MDDB `/v1/get`, appends the dated section,
  trims oldest sections past 150KB, upserts. Writes still go through
  board-api (no MDDB creds held).

`docs/ssot/infrastructure/ssot.jobs.yml` — `env.LITELLM_DB_SSH_HOST:
idc02` declared on llm-usage-digest; note updated. Job stays
`host: idc03` — `auto_done_when: job_green:llm-usage-digest@idc03`
pins the host, and the board-api post is tailnet-adjacent either way.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-29-llm-usage-digest-idc02-db-move.yml`.

## Verification (live on idc03, patched script via /tmp)

- `--dry-run`: `source=postgres:LiteLLM_SpendLogs` via ssh→idc02 —
  69 spend rows / $0.901 trailing-1d, 24 budget rows, 10 key probes.
- Real run ×2: rc=0, `{"ok":true,"message":"created report page
  llm-usage-digest"}`; ada-cms-pages/llm-usage-digest verified via
  MDDB get — `# LLM Usage Digest` + 2 accumulated dated sections
  (append-merge confirmed, 4188→8358 bytes).
- `python3 -m py_compile` + `--selftest` clean; ssot.jobs.yml parses.

## What remains

Deployed unit runs the old script until merge → chaba-repo-sync
(idc03 ~15min cadence). Next timer elapse **2026-12-30 07:23 +07**
emits the first green envelope; `job_green` needs 3 trailing
non-failure runs → card realistically auto-closes ~12-31/01-01.

Sibling observation (already carded, not this scope):
`litellm-ledger.service` on idc02 also rc=1 (MDDB publish timeouts,
card `timer-alert-idc02-litellm-ledger`); its `spend_via_api` carries
the same Enterprise-gated fallback — dormant while psql works there.

spec_coverage:
  - item: "root cause of the service failure identified and documented"
    status: done
    note: three stacked defects documented above + trail doc
    docs/ssot/jobs/infrastructure/2026-12-29-llm-usage-digest-idc02-db-move.yml
  - item: "either a fix applied or a clear handoff note added to the card comms"
    status: done
    note: fix committed on dispatch branch (psql ssh-fallback +
    OSS spend endpoint + /report create-mode publish); verified live
    end-to-end on idc03 incl. real CMS publish; handoff in card comms.

lessons:
  - job_green:<job>@<host> pins the host — retargeting a job to fix
    it silently fails auto_done_when; fix in place.
  - /global/spend/report is LiteLLM-Enterprise-gated (400 on OSS);
    /global/spend/models is the working OSS spend endpoint.
  - board-api /report note-mode collapses text to one session-log
    bullet and 400s on missing pages — markdown payloads need
    create-mode {slug,title,content_md}.
  - podman-exec-local assumptions break on host migration — grep
    dispatch-outcomes for "moved idc0X->idc0Y" before assuming.
