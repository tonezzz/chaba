# Report-request ledger — capture rule + index

Card: `lab-report-request-ledger`. Tony's question (2026-12-18): "do we
have a catalog for all my report requests? is it a good idea to catalog
everything so we don't miss anything?"

**Answer:** there was no catalog — asks lived scattered across card
comms, focus-inbox, ada-cms-pages, and docs/reports/. The fix is NOT a
hand-maintained registry (that drifts and dies); it is (a) a capture
rule applied at request time, and (b) a generated index over the sinks
that already exist.

## Capture rule (applies at request time, not session end)

Any request of the form **"make me a report / analyze X / assess Y /
evaluate Z / status of … / did we miss …"** MUST be made durable
immediately, by whichever agent hears it (Devin, Ada, dispatch):

1. **Card it** — `POST /card` (or comment on the owning card) — OR drop
   a **focus-inbox entry** (`docs/ssot/focus-inbox/<ts>-<slug>.yml`).
2. Tag it **`report-request`** (card `tags:` list, or focus-inbox
   `focus.tags`) so the ledger picks it up deterministically instead of
   relying on text heuristics.
3. Record in the ask/spec: requester (`tony`), the ask text verbatim,
   and the date.

Chaba's open-ask capture duty already requires carding work; this rule
adds the *tag* so report asks are countable. Untagged historical asks
are still discovered by `scripts/report-ledger.py` heuristics (flagged
`match: heuristic`) — the tag is what makes new asks first-class.

## The ledger (generated, never hand-edited)

```
python3 scripts/report-ledger.py            # writes docs/ssot/generated/report-ledger.yml
python3 scripts/report-ledger.py --query status=open --min-age 14
python3 scripts/report-ledger.py --days 30 --json
python3 scripts/report-ledger.py --no-mddb --no-api   # repo files only
```

Row shape: `{request_id, source_sink, match, ask, requester,
requested_at, age_days, artifact_link, status, column_or_status}`.

- `source_sink`: `kanban-card` | `focus-inbox` (untagged focus entries
  are counted as `untagged_candidates`, not emitted — inbox predates
  the tag and is mostly automated producer output).
- `artifact_link`: `docs/reports/<file>` | `cms:<slug>` (ada-cms-pages)
  | `wp:<slug>` (WP report CPT) | direct link from the card's
  `report:` field or comms.
- `status`: `open` → `produced` (artifact resolved, request not
  closed) → `delivered` (card column done / focus status done-ish).
- `match`: `tagged` (explicit report-request tag) vs `heuristic*`
  (text-matched — treat as candidates, verify before quoting counts).

Sources aggregated: kanban cards (tag or brief/spec heuristic),
focus-inbox tagged entries, `docs/reports/*.md`, ada-cms-pages via MDDB
`/v1/search` pagination, WP report CPT via board-api `/report
{mode:wp-list}`.

## Read surface

`GET https://idc03.taila0626a.ts.net:10000/report-ledger` on board-api
(read-only; serves the generated yml from the served checkout).

- "Did we miss anything?" → `?status=open&min_age=14`
- "What's still undelivered?" → `?status=produced`
- filters: `status`, `source`, `min_age`, `limit`

The endpoint goes live once this branch merges and the served checkout
pulls; until then read the generated yml directly or run the script.

## Cadence

Manual/on-demand for now (card spec: "start manual/on-demand"). A
nightly timer is a follow-up — if added it must go through
`docs/kb/host-hygiene-rules.md` (declared unit in ssot.jobs.yml +
systemd/generated + install evidence on the card).

## Delivery digest + event coverage (added 2026-12-20)

`report-ledger-nightly` (ssot.jobs.yml, idc03 07:45) runs three steps:
`event-coverage.py` regenerates `docs/ssot/generated/event-coverage.yml`
nightly (previously on-demand only), `report-ledger.py` regenerates the
ledger, then `report-delivery-digest.py` diffs ledger state and posts
ONE `/publish` milestone on new produced/delivered transitions **or**
an event-coverage count move. Every digest carries a standing
coverage table — stage split, verdict split, cataloged-not-studied
backlog — built fresh each run by `event-coverage.py --json` (the
digest never recomputes counts). State (`coverage_sig`) lives in
`data/report-ledger-digest-state.json` next to the delivery baseline.

## Known limits (honest ones)

- Heuristic matches over-count broad analysis asks (any card whose
  brief says "assess/evaluate/study" + report-ish noun). `match:`
  separates tagged from heuristic so consumers can filter.
- Request→artifact linking is token-overlap; wrong links are possible —
  `artifact_match: direct` rows (card `report:` field / comms link)
  are the reliable subset.
- WP report CPT list caps at 100 posts (board-api wp-list); ada-cms-pages
  paginates fully.
- A report produced entirely in chat with no card/focus entry and no
  durable artifact is invisible to the ledger — the capture rule is
  what closes that hole.
