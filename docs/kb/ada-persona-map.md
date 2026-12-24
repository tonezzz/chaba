# Ada persona map — who exists, where they live, what they're for

Single catalog of every Ada/Chaba persona, lane, channel and memory scope.
Verified against live units/envs 2026-12-24. Sources: `docs/ssot/apps/
ssot.apps.ada-persons.yml`, `ssot.apps.ada-persona-lanes.yml`,
`ssot.apps.ada-engines.yml`, `ssot.apps.ada-hub.yml`, live `systemctl`
on idc03/omen/tony-dell, `line-bot.env` `LINE_NAME_BACKENDS`.

**Naming model** (card ada-rebrand-chaba): there is no "Ada vs Chaba"
product split — *Chaba* is the persona name, `@ada` is a routing alias.
But there ARE two different "Chaba" **lanes** (see Naming gotchas).

---

## 1. Persons — the identity registry (`ssot.apps.ada-persons.yml`)

Who can be *recognized* (voice/LINE/HA aliases) and their bank/control rights.
Only `tony` and `kk` have rendered tool profiles; the rest are registry
entries used for speaker→person resolution on shared lanes.

| Key | Label | Role | banks_read | bank_write | HA control | Tool profile |
|---|---|---|---|---|---|---|
| `tony` | Tony | admin | **all** | `personal` | full | ✅ ada-ha-tony |
| `kk` | KK | resident | general, home, people, purchase, personal-kk | personal-kk | light/switch/input_boolean/script/media_player | ✅ ada-kk |
| `testo` | Testo | user | general, home, people, purchase, personal-testo | personal-testo | same subset | — |
| `nhong` | Mr. Nhong | resident | general, home, people, personal-nhong | personal-nhong | same subset | — (kk-ha member user) |
| `guest` | Guest | guest | general, home | **null — never writes** | light, media_player only | — |
| `default` | — | restricted fallback | general, home, people, purchase | null | light/switch/input_boolean/script/media_player | n/a |
| `unknown` | — | fallback | general, home | null | — | n/a |

**Michael is NOT a registry key** — the kraut lane binds
`person.michael_nakvachara` via speaker profiles, and
`ADA_INSTANCE_ID=michael` pins his MDDB banks (kept after the
michael→mn/kraut rename, 2026-10-16).

## 2. Lanes — the live backends (engine = ada-1 everywhere today)

Lane = stable persona/home identity (port, env, keys, banks, tools).
Engine = versioned backend build — swappable per `ssot.apps.ada-engines.yml`.

| Service | Host : port | Persona / PWA name | HA upstream | Memory/CMS | Tool profile | Status |
|---|---|---|---|---|---|---|
| `ada-ha-tony` | idc03 :8002 | **Chaba** ("Chaba AI") — Tony personal | tony-ha (prod) | bank-personal-tony / ada-cms-pages | persons.tony (full + voice-status reads) | ✅ live |
| `ada-chaba` | idc03 :8008 | **Chaba** — house/ops brain for LINE groups | tony-omen :8123 | instance `chaba` | ops surface (kanban, docs, ada_ops, report API) | ✅ live |
| `ada-kk` | idc03 :8007 | **Kaewta** | kk-ha (virtual home) | personal-kk / ada-cms-pages-kk | persons.kk (CMS-only pilot) | ✅ live |
| `ada-ai-kraut` | idc03 :8003 | **Kraut** (was ada-ha-michael) | mn-ha | instance-default / ada-cms-pages-mn | lane env (no rendered profile) | ✅ live |
| `ada-ha-ada` | idc03 :8006 | **Ada Lab** | tony-omen :8125 | instance `ada` | lab | ✅ live |
| `ada-dev` | omen :8005 | **Ada Dev** — shared lab lane | — (HA tools excluded) | dev banks | — | ✅ live |
| `ada-kk-dev` | omen :8009 | **Kaewta dev** twin | kk-ha dev | *-dev banks (reads prod kk bank) | persons.kk | ✅ live |
| `ada-ha` | omen | lab/HA instance | — | — | — | ✅ live (verify role) |
| `ada-stt` | idc03 | Whisper STT | — | — | — | ✅ live (dep) |
| `ada-guest` | idc03 ~:8010 | **Chaba guest mode** (`CHABA_MEMORY=1`) | tony-ha svc-chaba-guest | file-backed chaba store — PUBLIC notes only | guest allowlist | 🚧 planned |
| `chaba-guest` | tony-dell :8014 | guest alt (LAN :8126) | — | CHABA_MEMORY | — | 🚧 specced, **not deployed** (no unit, no listener) |
| `ada-pi-pwa` | idc03 :8001 | — | — | — | — | 🪦 retired 2026-11-17 |

Relays (not personas, but route them): `ada-line-relay` (LINE groups),
`ada-tg-relay` + `-kk` + `-mn` (Telegram), `ada-relay-fwd` — all idc03.

## 3. Channels — how each persona is reached

| Channel | Mapping |
|---|---|
| **Chaba App** (Android `dev.chaba.phone`) | persona picker → CHABA :8002 · KAELWTA :8007 · GUEST :8010 (disabled until key baked) · ADA_DEV omen:8005 |
| **LINE** (`LINE_NAME_BACKENDS`, idc03 line-bot.env) | `@ada`→:8002 · `@chaba`→**:8008** · `@kaewta`→:8007 · `kaewta-cms`/`kaewta-dev`/`chaba-dev`/`ada-dev`→omen:8009/:8005 · default persona `kaewta` |
| **LINE groups** | tony-ha group pinned `chaba`; kk-ha multihome mention-routed (unaddressed→kaewta) |
| **Telegram** | per-lane tg-relay units (kk, mn, main) |
| **PWA / Ada Hub** | hub fronts Chaba :8002, Kraut :8003, Kaewta :8007 + Navidrome/Immich tabs |
| **Edge/tailnet** | `/apps/ha/ada-tony`, `/apps/ha/ada-kk`, `/apps/ha/ada-michael` (legacy→kraut), `/ai/kraut`, member/guest root via tailscale-serve on :8002 |

## 4. Naming gotchas (read before debugging "wrong Chaba")

- **`@chaba` on LINE → :8008 (house/ops brain)**, but **Chaba in the app /
  PWA "Chaba AI" → :8002 (Tony's personal lane)**. Two lanes, same display
  name, different memory and authority. `ssot.apps.ada-persona-lanes.yml`
  still says "routes both to :8002" — **stale**, live env routes
  `chaba:`→:8008.
- `@ada` = alias to the owner/personal lane (:8002), not a separate persona.
- `ada-ha-michael` → renamed `ada-ai-kraut` (done 2026-10-16); old route
  kept as legacy alias. `ADA_INSTANCE_ID=michael` kept to pin banks.
- `ada-kk-dev` persona-lanes yml says host idc03 — **live unit runs on
  omen :8009** (LINE dev names point at omen tailnet IP).

## 5. Memory model

- **Banks**: `ada-ha-bank-personal-{instance}` private + shared
  `general/home/people/purchase` + person-scoped `personal-<person>`.
  Scope expands per `ssot.apps.ada-memory-banks.yml`.
- **Tony**: reads all banks, writes personal. **KK**: shared +
  personal-kk. **Guests**: file-backed chaba store, public notes only —
  never MDDB, never writes private.
- **kk CMS-only pilot** (card kk-cms-only-memory-pilot-acceptance,
  2026-11-26, 3–7d): all four bank-recall tools + web_search excluded on
  ada-kk — she misses honestly rather than recall; revert = restore to
  `include:`.
- **Recall path**: `ada_memory_search` (fts-first), `ada_session_recall`,
  `conv_journal` (LINE→CMS recall). Voice-status reads added 2026-12-24:
  `ada_fleet_jobs` + `nest_status` + `host_status` on BOTH tony and kk
  lanes (policy:read, secondary_allowed).

## 6. Authority tiers (guest doc `docs/kb/chaba-guest-service.md`)

| Tier | Who | Lane | Memory | Tools |
|---|---|---|---|---|
| owner | Tony | ada-ha-tony :8002 | personal bank | full surface |
| member | KK, Michael(kraut), nhong, testo | own/shared lanes | person-scoped banks | per-person profile |
| guest | visitors | guest lane (planned) | public notes only | allowlist, no actuation beyond light/media |

Actuation fence for guests is **HA credential scoping**, not code — the
real boundary.
