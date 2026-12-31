# Dispatch outcome — roster-shim-idc03-install (re-verification run)

Card: `roster-shim-idc03-install` (SYS-3675) · dispatch `20270101-005141-on-idc03-1-run-stacks-services` · ran on tony-macbook → target host idc03 via ssh.

## Context

Prior dispatch `20261231-011037` installed + verified everything and
minted the keys, but declared spec item (3) partial (browser Seed-box
paste is Tony's manual step) — merge-sweep auto-carded the remainder as
`roster-shim-idc03-install-spec-gap`. This re-dispatch re-verified the
full spec live and confirmed item (3) closed: Tony answered the card
request `roster-shim-is-installed-verified-on-idc-6ba0fd` on
2026-12-31 01:18 with **"Seeded — devin/nest lanes connect"**.

## What was verified this run (all live, 2027-01-01 ~00:50–01:00 +07)

1. **install.sh (spec 1):** `roster-shim.service` user unit on idc03
   `active`/`enabled`, listening `127.0.0.1:8796`, lanes `devin,nest`;
   `EnvironmentFiles=~/.config/secrets/roster-shim.env`.
2. **Keys (spec 2):** env file present, mode 0600, exactly 2
   `ada-`-prefixed keys in `ROSTER_SHIM_KEYS` (values never printed or
   committed).
3. **Roster seed (spec 3):** DONE — Tony confirmed seeded via board
   answer. Key locations recorded: idc03
   `~/.config/secrets/roster-shim.env` (service auth), tony-macbook
   `~/.config/secrets/roster-bootstrap.txt` (Seed-box URL fragment
   `key.devin`/`key.nest`) + `roster-keys.json` provenance entries.
   No `web-tony` history yet — seeding stores keys; first turn happens
   on first chat message.
4. **verify.sh idc03 (spec 4):** fully green — health 200 both lanes;
   bad-key close **4401 "bad api_key"** both lanes; good-key[0]
   **ready+history+turn missing=none** on BOTH lanes (devin `ping`→
   `pong` via `devin -p`; nest via litellm `chat-local`); good-key[1]
   ready+history both lanes.
5. **Edge consumer proof (spec 5):** from tony-macbook,
   `GET https://idc03.taila0626a.ts.net/apps/roster-shim/{devin,nest}/health`
   → **200** both. Plus wss edge probe (roster-shim venv on idc03
   against the tailnet name): bad key → close 4401, good key → `ready`,
   both lanes. Roster page itself live:
   `https://idc02.taila0626a.ts.net/apps/roster/` → 200 and carries the
   devin/nest contacts (public edge `tony-ha.surf-thailand.com` sits
   behind Cloudflare Access as designed).
6. **Evidence on card (spec 6):** progress + this summary posted via
   board-api; trail at
   `docs/ssot/jobs/infrastructure/2026-01-01-roster-shim-idc03-reverify.yml`.

## Incident noted (self-healed, no action needed)

During the first verify pass (~00:23–00:55 +07) the nest lane's
`chat-local` leg timed out: `llm-admission-shim` on idc03 (:11451/:11452)
was returning 503 for all local ollama upstreams (tony-dell tunnel,
tony-omen) under load/temp gates. Gates reopened; direct `nest-ask.py`
retry answered in 8s and the second `verify.sh` run was fully green.
Admission control worked as designed — the free local pool can saturate
for ~30 min windows; worth knowing before reading a single timeout as a
roster-shim regression.

## Repo changes (this branch)

- `docs/ssot/jobs/infrastructure/2026-01-01-roster-shim-idc03-reverify.yml` — verification trail (new).
- `dispatch-outcome-20270101-005141-on-idc03-1-run-stacks-services.md` — this doc.

No service/config changes were needed — prior dispatch's fixes
(verify.sh probe, lanes.yml `LITELLM_ENV_FILE`, audit declaration) are
live and holding.

## Where things live

- idc03: `roster-shim.service` (user unit, active+enabled);
  `~/.local/share/roster-shim/`; `~/.config/secrets/roster-shim.env`
  (keys — never committed); history `history/<lane>/<chat_id>.jsonl`.
- tony-macbook: `~/.config/secrets/roster-bootstrap.txt` (seed URL),
  `~/.config/secrets/roster-keys.json` (provenance).
- Roster page: `https://idc02.taila0626a.ts.net/apps/roster/`
  (idc02 web origin :8099) / `tony-ha.surf-thailand.com/apps/roster/`
  behind CF Access.

## Verify

```
ssh idc03 'systemctl --user is-active roster-shim.service'      # active
bash stacks/services/roster-shim/verify.sh idc03                # all OK
curl -s https://idc03.taila0626a.ts.net/apps/roster-shim/devin/health   # 200
```

spec_coverage:
  - item: "(1) run stacks/services/roster-shim/install.sh on idc03 (venv + user unit, enable+start)"
    status: done
    note: "prior dispatch installed; re-verified today — unit active+enabled, 127.0.0.1:8796 lanes=devin,nest"
  - item: "(2) create ~/.config/secrets/roster-shim.env with ROSTER_SHIM_KEYS=ada-<random> per lane (2 keys)"
    status: done
    note: "re-verified: 0600 env file on idc03, exactly 2 ada-* keys; values never printed/committed"
  - item: "(3) seed roster page keys — Tony pastes ada-* keys in Seed box; record where keys live, never commit"
    status: done
    note: "Tony answered card request 2026-12-31 01:18: 'Seeded — devin/nest lanes connect'; locations recorded in job trail + roster-bootstrap.txt"
  - item: "(4) verify.sh idc03 — health 200s, bad-key close 4401, good-key ready+history+turn"
    status: done
    note: "2027-01-01 run all green: 4401 bad-key x2 lanes, ready+history+turn missing=none x2 lanes"
  - item: "(5) confirm https://idc03.taila0626a.ts.net/apps/roster-shim/devin/health 200 through edge mount"
    status: done
    note: "200 both lanes from tony-macbook + wss edge probe 4401/ready both lanes"
  - item: "(6) note install evidence on this card"
    status: done
    note: "progress + final comms via board-api; trail docs/ssot/jobs/infrastructure/2026-01-01-roster-shim-idc03-reverify.yml"

lessons:
  - "roster-shim ROSTER_SHIM_KEYS are global — allowed_keys() unions them for every lane; 'per lane' in specs means one minted key per roster contact, not per-lane scoping."
  - "chat-local timeouts: check llm-admission-shim /health on idc03:11451/:11452 first — 503 windows = upstream saturation (tony-dell tunnel/omen gates), self-heals in ~30min; don't read one timeout as a roster-shim regression."
  - "nest-ask.py outside the service needs LITELLM_ENV_FILE=~/.config/secrets/litellm-chaba.env — its default mddb-gemini.env key 403s on chat-local (post-MEM-1879); lanes.yml sets it via backend env."
  - "Browser-localStorage seeding can't be agent-verified — the board request answer ('Seeded') plus contract probes is the evidence chain; first real turn shows up as a web-tony history file on idc03."
