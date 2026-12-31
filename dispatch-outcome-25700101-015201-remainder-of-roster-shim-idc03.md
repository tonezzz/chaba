# Dispatch outcome — roster-shim-idc03-install-spec-gap (remainder: item 3)

Card: `roster-shim-idc03-install-spec-gap` (gen-1 remainder of
`roster-shim-idc03-install`, SYS-3675) · dispatch
`25700101-015201-remainder-of-roster-shim-idc03` · ran on tony-dell.

## Verdict: already covered by later merged work — no re-run needed

This spec-gap card was auto-carded 2026-12-31 01:31 from the FIRST
dispatch's (`20261231-011037`) spec_coverage declaration that item (3)
was partial. Before this remainder ran, a re-dispatch
(`20270101-005141-on-idc03-1-run-stacks-services`, merged `456a224b`)
re-verified the FULL parent spec live and confirmed item (3) closed —
the parent card `roster-shim-idc03-install` is `column: done`,
`verified: true`, auto-closed by merge-sweep 2027-01-01 01:03. This is
the known spec-gap-staleness pattern: the gap card outlived the gap.

## Item (3) evidence chain

Spec item: "seed roster page keys — Tony pastes ada-* keys in Seed box;
record where keys live, never commit."

1. **Tony did the manual step.** Card request
   `roster-shim-is-installed-verified-on-idc-6ba0fd` on the parent card
   was answered by Tony 2026-12-31: **"Seeded — devin/nest lanes
   connect"** (status: answered, visible in parent card YAML).
2. **Key locations recorded (no values committed):**
   - idc03 `~/.config/secrets/roster-shim.env` — service auth,
     `ROSTER_SHIM_KEYS` (0600).
   - tony-macbook `~/.config/secrets/roster-bootstrap.txt` — Seed-box
     URL fragment carrying `key.devin=`/`key.nest=`.
   - tony-macbook `~/.config/secrets/roster-keys.json` — provenance
     entries.
   - Browser localStorage on the roster page holds the pasted keys —
     not agent-verifiable; Tony's answered request is the evidence.
3. **Live re-verification this run (2027-01-01 ~02:00 +07, from
   tony-dell):**
   - `ssh idc03 systemctl --user is-active/is-enabled
     roster-shim.service` → `active` / `enabled`.
   - idc03 `~/.config/secrets/roster-shim.env` → mode 0600, exactly 2
     distinct `ada-*` keys (counted via regex, values never printed).
   - `GET https://idc03.taila0626a.ts.net/apps/roster-shim/devin/health`
     → **200**; `.../nest/health` → **200** (edge mount consumer
     proof).
   - `GET https://idc02.taila0626a.ts.net/apps/roster/` → **200**
     (roster page live; carries devin/nest contacts).
4. **Prior full verification:** re-dispatch outcome doc
   `dispatch-outcome-20270101-005141-on-idc03-1-run-stacks-services.md`
   (merged `456a224b`) ran `verify.sh idc03` all-green — health 200 x2,
   bad-key close 4401 x2, good-key ready+history+turn missing=none x2 —
   plus wss edge probes. Job trail:
   `docs/ssot/jobs/infrastructure/2026-01-01-roster-shim-idc03-reverify.yml`.

## Repo changes (this branch)

- `dispatch-outcome-25700101-015201-remainder-of-roster-shim-idc03.md`
  — this doc. No service/config/code changes; item was already done.

## Verify

```
ssh idc03 'systemctl --user is-active roster-shim.service'   # active
curl -s -o /dev/null -w '%{http_code}' \
  https://idc03.taila0626a.ts.net/apps/roster-shim/devin/health  # 200
# parent card roster-shim-idc03-install: column=done, verified=true
```

spec_coverage:
  - item: "(3) seed roster page keys — Tony pastes ada-* keys in Seed box; record where keys live, never commit"
    status: done
    note: "Tony answered board request 'Seeded — devin/nest lanes connect' 2026-12-31; locations recorded (idc03 roster-shim.env + tony-macbook roster-bootstrap.txt/roster-keys.json); re-verified live 2027-01-01 — service active, env 0600 w/ 2 ada-* keys, edge health 200 both lanes; evidence: dispatch-outcome-20270101-005141-on-idc03-1-run-stacks-services.md + docs/ssot/jobs/infrastructure/2026-01-01-roster-shim-idc03-reverify.yml"

lessons:
  - "Spec-gap remainder cards go stale fast — always check the parent card's LATER comms + auto_close before re-doing work; this one was already verified+merged (gen-1 gap of merged work)."
  - "Browser-localStorage seeding is agent-unverifiable — evidence chain = Tony's answered board request + contract probes (health/verify.sh), not DOM inspection."
  - "roster-shim.env holds keys as one ROSTER_SHIM_KEYS=ada-x,ada-y line — grep '^ada-' misses; count with a regex over the value instead."
