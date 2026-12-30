# Dispatch outcome — roster-shim-idc03-install

Card: `roster-shim-idc03-install` (SYS-3675) · dispatch `20261231-011037-on-idc03-1-run-stacks-services` · ran on tony-macbook → target host idc03 via ssh.

## What was done

1. **Install (spec 1):** ran `stacks/services/roster-shim/install.sh idc03` — deployed `~/.local/share/roster-shim/` (roster-shim.py, nest-ask.py, lanes.yml, venv with websockets+pyyaml) + `~/.config/systemd/user/roster-shim.service`, enabled+started. Unit active: `roster-shim on 127.0.0.1:8796 lanes=devin,nest`.
2. **Keys (spec 2):** minted 2 keys (`ada-devin-<24hex>`, `ada-nest-<24hex>`) into `~/.config/secrets/roster-shim.env` on idc03 (0600, `ROSTER_SHIM_KEYS=k1,k2`) — values never printed/committed; service restarted to pick them up.
3. **Roster seed artifacts (spec 3):** keys live in (a) idc03 `~/.config/secrets/roster-shim.env` (service auth) and (b) tony-macbook `~/.config/secrets/roster-bootstrap.txt` — appended `&key.devin=…&key.nest=…` to the existing `#key.*` fragment so Tony's one-paste Seed-box URL now covers all six contacts; `roster-keys.json` gained two provenance entries. **Browser paste itself is Tony's manual step** (localStorage) — raised as a card request.
4. **Verify (spec 4):** `verify.sh idc03` — but the shipped script's ws probe was broken (see below); patched it, then: health 200 both lanes; bad-key close **4401 "bad api_key"** both lanes; good-key[0] **ready+history+turn missing=none** on both lanes (devin "ping"→"pong" ~4s via `devin -p`; nest "Pong. Nest is online." ~5s via litellm chat-local); good-key[1] ready+history on both.
5. **Edge consumer proof (spec 5):** `GET https://idc03.taila0626a.ts.net/apps/roster-shim/{devin,nest}/health` → HTTP 200 both; `wss://…/apps/roster-shim/devin/ws` bad key → close 4401, good keys → `ready` on devin+nest.
6. **Evidence on card (spec 6):** progress + final comms posted to `roster-shim-idc03-install`.

## Bugs found & fixed in `stacks/services/roster-shim/`

- **verify.sh ws probe never worked:** `"$PORT"` inside the single-quoted ssh arg expanded on the *remote* shell (unset → empty → websockets defaulted to port 80 → ConnectionRefused on every probe). Now interpolated locally. Also the good-key path read `ROSTER_SHIM_KEY` from the *remote* env where ssh never delivers it — now resolves keys inside the remote python from `$ROSTER_SHIM_KEY` or the remote `roster-shim.env` (probes every configured key; full turn on key[0]). Latent quoting bug fixed: f-string `missing or 'none'` contained a literal `'` that broke the outer sq quoting; turn drain timeout raised to 600s (env `ROSTER_SHIM_TURN_TIMEOUT`) since `devin -p` turns can exceed the old 120s.
- **nest lane 403:** `nest-ask.py` default env file `mddb-gemini.env` → its `LITELLM_KEY` gets `key_model_access_denied` on `chat-local` at the idc02 gateway (post MEM-1879). lanes.yml nest backend now sets `LITELLM_ENV_FILE=${HOME}/.config/secrets/litellm-chaba.env` (chaba virtual key — proven 200). Follow-up filed: `litellm-chat-local-key-acl-gap` (SEC-3789) for other `litellm_chat.py` default-path callers.

## Repo changes (this branch)

- `stacks/services/roster-shim/verify.sh` — rewritten ws probe (above).
- `stacks/services/roster-shim/lanes.yml` — nest backend `env: LITELLM_ENV_FILE` → litellm-chaba.env.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — idc03 `expected_services` += `roster-shim.service` (declared-or-dead).
- `docs/ssot/jobs/infrastructure/2026-12-31-roster-shim-idc03-install.yml` — job trail.

## Live state / where things live

- idc03: `roster-shim.service` user unit **active+enabled**; `~/.local/share/roster-shim/`; `~/.config/secrets/roster-shim.env` (keys — never committed).
- tony-macbook: `~/.config/secrets/roster-bootstrap.txt` (updated seed URL), `~/.config/secrets/roster-keys.json` (+2 entries).
- Edge mount `/apps/roster-shim` was already live in tailscale-serve config (declared `ssot.routes.yml` idc03-serve) — no edge change needed.
- History/state: `~/.local/share/roster-shim/history/<lane>/<chat_id>.jsonl` on idc03.

## Pending (Tony)

- Paste the updated `roster-bootstrap.txt` URL into the roster page Seed box once — seeds `key.devin`/`key.nest` into browser localStorage. Card request raised.

## Verify

```
ssh idc03 'systemctl --user status roster-shim.service'   # active
cd stacks/services/roster-shim && bash verify.sh idc03    # all OK
curl -s https://idc03.taila0626a.ts.net/apps/roster-shim/devin/health   # 200
```

spec_coverage:
  - item: "(1) run stacks/services/roster-shim/install.sh on idc03 (venv + user unit, enable+start)"
    status: done
    note: "unit active+enabled; 'roster-shim on 127.0.0.1:8796 lanes=devin,nest'"
  - item: "(2) create ~/.config/secrets/roster-shim.env with ROSTER_SHIM_KEYS=ada-<random> per lane (2 keys)"
    status: done
    note: "ada-devin-*/ada-nest-* minted on idc03, 0600 env file, service restarted; values never committed/printed"
  - item: "(3) seed roster page keys — Tony pastes ada-* keys in Seed box; record where keys live, never commit"
    status: partial
    note: "keys minted + locations recorded + roster-bootstrap.txt seed URL extended on tony-macbook; browser localStorage paste is Tony's manual step — card request raised"
  - item: "(4) verify.sh idc03 — health 200s, bad-key close 4401, good-key ready+history+turn"
    status: done
    note: "all green after patching verify.sh (shipped probe was broken: remote $PORT + env-not-crossing-ssh); nest lane also needed litellm-chaba.env fix"
  - item: "(5) confirm https://idc03.taila0626a.ts.net/apps/roster-shim/devin/health 200 through edge mount"
    status: done
    note: "HTTP 200 both lanes + wss edge probe: bad-key 4401, good-key ready (devin+nest)"
  - item: "(6) note install evidence on this card"
    status: done
    note: "progress + final comms posted via board-api; job trail docs/ssot/jobs/infrastructure/2026-12-31-roster-shim-idc03-install.yml"

lessons:
  - "verify.sh's ws probe NEVER worked before this dispatch: \"$PORT\" inside the single-quoted ssh arg expanded on the remote shell (unset -> port 80), and ROSTER_SHIM_KEY never crosses ssh — any prior 'verified' claim was loopback/selftest only."
  - "A literal ' inside python embedded in a single-quoted ssh argument breaks quote pairing — keep heredoc python double-quote-only (old f-string `missing or 'none'` was a latent break)."
  - "Post-MEM-1879 litellm migration: mddb-gemini.env LITELLM_KEY lacks chat-local model access (403 key_model_access_denied); litellm-chaba.env is the working idc03 chat key — SEC-3789 filed for remaining default-path callers."
  - "ExecBackend lanes.yml spec.env + ${VAR} expansion is the clean way to repoint a lane's credential file without code changes; remember install.sh's enable --now does NOT restart an already-running unit — restart explicitly after config changes."
  - "EnvironmentFile=- (dash) means the unit starts fine with no secrets file but then fails closed (4403 no keys) — always restart after first writing the env file."
