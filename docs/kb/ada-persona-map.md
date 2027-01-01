# Ada persona map — who exists, where they live, what they're for

Single catalog of every Ada/Chaba persona, lane, channel and memory scope.
Verified against live units/envs 2026-12-25. Sources: `docs/ssot/apps/
ssot.apps.ada-persons.yml`, `ssot.apps.ada-persona-lanes.yml`,
`ssot.apps.ada-engines.yml`, `docs/ssot/infrastructure/ssot.routes.yml`,
live `systemctl`/`tailscale serve` on idc03/omen/tony-dell,
`line-bot.env` `LINE_NAME_BACKENDS`.

**Naming model** (updated 2026-12-24/25): **Ada = Tony's personal
assistant** (:8002, full tools + all banks); **Chaba = the household /
ops brain** (:8008, LINE groups + house coordination); **Kaewta = KK**;
**Kraut = Michael**; **guest = Chaba guest mode** (:8011). The earlier
"Chaba everywhere" rebrand was partially reverted for Tony's lane —
his lane answers to Ada again.

---

## 1. Persons — the identity registry (`ssot.apps.ada-persons.yml`)

Who can be *recognized* (voice/LINE/HA aliases) and their bank/control rights.
Only `tony` and `kk` have rendered tool profiles; the rest are registry
entries used for speaker→person resolution on shared lanes.

| Key | Label | Role | banks_read | bank_write | HA control | Tool profile |
|---|---|---|---|---|---|---|
| `tony` | Tony | admin | **all** | `personal` | full | ✅ ada-ha-tony — **full surface** (no include list; only home_status/home_history excluded) |
| `kk` | KK | resident | general, home, people, purchase, personal-kk | personal-kk | light/switch/input_boolean/script/media_player | ✅ ada-kk (CMS-only pilot) |
| `testo` | Testo | user | general, home, people, purchase, personal-testo | personal-testo | same subset | — |
| `nhong` | Mr. Nhong | resident | general, home, people, personal-nhong | personal-nhong | same subset | — (kk-ha member user) |
| `guest` | Guest | guest | general, home | **null — never writes** | light, media_player only | — |
| `default` | — | restricted fallback | general, home, people, purchase | null | light/switch/input_boolean/script/media_player | n/a |
| `unknown` | — | fallback | general, home | null | — | n/a |

**Michael is NOT a registry key** — the kraut lane binds
`person.michael_nakvachara` via speaker profiles, and
`ADA_INSTANCE_ID=michael` pins his MDDB banks (kept after the
michael→mn/kraut rename, 2026-10-16).

**ACL truth:** `person_policies` in `ssot.apps.ada-memory-banks.yml`
governs bank access — `person.tony` and all his aliases are `full: true`
→ every bank, read+write (per-bank `write_policy` like `confirmed` still
applies). `banks_read`/`bank_write` in persons yml is the declarative
intent; person_policies is what the backend enforces.

## 2. Lanes — the live backends (engine = ada-1 everywhere today)

Lane = stable persona/home identity (port, env, keys, banks, tools).
Engine = versioned backend build — swappable per `ssot.apps.ada-engines.yml`.

| Service | Host : port | Persona / PWA name | HA upstream | Memory/CMS | Tool profile | Status |
|---|---|---|---|---|---|---|
| `ada-ha-tony` | idc03 :8002 | **Ada** (was "Chaba AI" → renamed 2026-12-24) | tony-ha (prod) | all banks / ada-cms-pages | **full surface** — every declared tool except home_status/home_history | ✅ live |
| `ada-chaba` | idc03 :8008 | **Chaba** — household/ops brain | tony-omen :8123 | instance `chaba` | ops keep-list (kanban, docs, ada_ops, report API…) | ✅ live — PWA at `/apps/ha/ada-chaba` (added 2026-12-24). **Household-only scope (ADA-3961, 2026-01-01):** audit found zero non-household consumers — non-household traffic belongs on Ada :8002 |
| `ada-kk` | idc03 :8007 | **Kaewta** | kk-ha (virtual home) | personal-kk / ada-cms-pages-kk | persons.kk (CMS-only pilot) | ✅ live |
| `ada-ai-kraut` | idc03 :8003 | **Kraut** (was ada-ha-michael) | mn-ha | instance-default / ada-cms-pages-mn | lane env keep-list | ✅ live |
| `ada-ha-ada` | idc03 :8006 | **Ada Lab** | tony-omen :8125 | instance `ada` | lab | ✅ live |
| `ada-dev` | omen :8005 | **Ada Dev** — shared lab lane | — (HA tools excluded) | dev banks | — | ✅ live |
| `ada-kk-dev` | omen :8009 | **Kaewta dev** twin | kk-ha dev | *-dev banks (reads prod kk bank) | persons.kk | ✅ live |
| `ada-ha` | omen | lab/HA instance | — | — | — | ✅ live (verify role) |
| `ada-guest` | idc03 :8011 | **Chaba — guests** (`CHABA_MEMORY=1`) | none (zero HA token v1) | file-backed public notes — NO MDDB | guest allowlist, free-pool Gemini only | ✅ **live since 2026-12-24** (OPS-3126) |
| `chaba-guest` | tony-dell :8014 | guest alt (LAN :8126) | — | CHABA_MEMORY | — | 🚧 specced, **not deployed** (no unit, no listener) |
| `ada-stt` | idc03 | Whisper STT | — | — | — | ✅ live (dep) |
| `ada-pi-pwa` | idc03 :8001 | — | — | — | — | 🪦 retired 2026-11-17 |

Relays (not personas, but route them): `ada-line-relay` (LINE groups :8912),
`ada-tg-relay` (tony :8911 webhook), `ada-tg-relay-kk` (:8913 poll),
`ada-tg-relay-mn` (:8917 poll), `devnest-tg-relay` (:8919 poll, standalone
board-command bot — no LLM backend) — all idc03.

## 3. Channels — how each persona is reached

| Channel | Mapping |
|---|---|
| **PWA / tailnet** | `/` + `/apps/ha/ada-tony` → :8002 **Ada** · `/apps/ha/ada-chaba` → :8008 **Chaba** (household) · `/apps/ha/ada-kk` → :8007 · `/apps/ha/ada-michael`+`/ai/kraut` → :8003 · `/apps/ha/ada-ha` → :8006 lab |
| **Chaba App** (Android `dev.chaba.phone`) | home PersonaRow → ADA :8002 (Tony) · HOUSE :8008 (Chaba household) · KAELWTA :8007 (KK) · KRAUT :8003 (Michael, mn-ha) · GUEST :8011 · Triage/ADA_LAB :8006 — all `homeRow` since vc10x (2026-12-28) |
| **LINE** (`LINE_NAME_BACKENDS`, idc03 line-bot.env) | `@ada`→:8002 **Ada** · `@chaba`→:8008 **Chaba** · `@kaewta`→:8007 · `kaewta-cms`/`kaewta-dev`/`chaba-dev`/`ada-dev`→omen:8009/:8005 · default persona `kaewta` · `LINE_NAME_TH`: kaewta:แก้วตา, chaba:ชบา, ada:เอด้า (ada added 2026-12-29) |
| **LINE groups** | tony-ha group pinned `chaba` (:8008); kk-ha multihome mention-routed (unaddressed→kaewta) |
| **Telegram** | per-lane tg-relay units (main→:8002 @TONY_HA_ChabaBot webhook :8911, kk→:8007 @kk_ha_bot poll :8913, mn→:8003 @KrautMNBot poll :8917) + devnest @TonyDvnstBot poll :8919. **:8008 TG-excluded (OPS-3757 closed 2027-01-01)** — household Chaba stays LINE/PWA/app only; `setup-tg-relay-chaba.sh` + manifest remain for reversal. Orphan found 2027-01-01: **@ChabaClawBot** (`telegram-bot.env`, persona "Chaba", webhook-mode env pointing at :8911) has NO relay/unit — messages accumulate unread; Tony wants it live → Ada :8002 **without HA control** (spec pending — no per-caller tool policy exists today, see §8) |
| **Ada Hub / PWA public** | hub fronts Ada :8002, Kraut :8003, Kaewta :8007 + Navidrome/Immich tabs |

## 4. Client apps — where the persona tiles live

**Chaba App** (`dev.chaba.phone`, Android, Compose):

- **Canonical repo: `tony-omen:~/chaba-phone`** (git, remote
  `dell/merge/multipath`; `app/src/main/java/dev/chaba/phone/`).
  NOT in the chaba repo — don't look in `.dispatch-scratch/`.
- ~15 git worktrees on omen (`~/chaba-phone-<name>`) carry active
  dispatch branches (persona-icon-menu-v2, store-forward, outbox,
  dcim, kws…). **Check `git -C ~/chaba-phone worktree list` + branch
  dates before editing — main lags the newest worktrees.**
- `.dispatch-scratch/chaba-phone/*.kt` flat copies in chaba checkouts
  are **stale snapshots** — several are missing GUEST/ADA_LAB,
  `homeRow`, `claimants`, `wsUrls` rotation. Never build from them.
- `/tmp/*.kt` on tony-dell also holds a newer flat snapshot (5
  personas + wsUrls) — staging area, not canonical.
- Personas (consolidated 2026-12-25, merged to `main` @ `9a1e2cb`,
  released as vc98 `0.9.98+9a1e2cb` via publish-apk.sh): **ada**→:8002
  (Tony personal, label "Ada"), **house**→:8008 (household Chaba —
  NEW tile, key = :8008 `ADA_API_KEY`), **kaewta**→:8007, **guest**→:8011
  (key baked, device-scoped to `chaba-phone`), **kraut**→:8003
  `/apps/ha/ada-michael` (mn-ha upstream, `person.michael_nakvachara`;
  claimants tony/michael — added 2026-12-28, `ADA_API_KEY_KRAUT` baked
  on omen gradle.properties). **ada_lab dropped from the app
  2026-12-28** (:8006 triage removed — legacy id maps to ADA).
  ADA_DEV folded into ADA_LAB; retired ids `chaba`/`ada_dev`/`ada_lab`
  migrate via `Persona.byId` LEGACY_IDS. All keys baked on omen
  `~/.gradle/gradle.properties` (hash-matched against the lane key
  stores on idc03). Latest release: vc114 `0.9.114+47a4aad`
  (2026-12-28) — consolidation + kraut + BT-SCO + publish guard.
- Voice icons: monogram avatars — colored circle + first letter,
  `avatarColor` ARGB on the `Persona` enum (single source for the
  home PersonaRow AND the voice-chat avatar; the old duplicated
  `personaAvatarColor`/`chatAvatarColor` when-blocks are gone).
- Two claim-gated selectors: home `PersonaRow` (5 tiles: ada/house/
  kaewta/guest/kraut — kraut+guest icon-row-only on modules) and
  module tiles `voice-ada|voice-house|voice-kaewta` — both go
  through `IdentityGate.claimFor` → `PersonaBus.arm` (`voice_armed`
  pref; persona tap is the ONLY voice-on gesture).
- Voice lifecycle model on main: `voice_armed` + `STOP_VOICE` action
  (origin's), plus ported extras — `UpdateAgent` self-update,
  persisted `earpiece` pref, specialUse FGS fallback, task-removed
  voice hangup.
- Tests: 49 JVM unit tests (`./gradlew :app:testDebugUnitTest`) —
  lane contract, claim logic, module personaId guard (ModulesTest).
  TESTING.md §F = TC-F1..F6. publish-apk.sh refuses non-main
  publishes (OPS-3362 guard, cdf5de3).

**phoneapp control surface**: Termux `phoneapp.py` (:8000 → edge
`/apps/phoneapp/`) now serves an MCP endpoint at `POST /mcp`
(JSON-RPC 2.0, plain JSON — no SSE). Tools: `phone_status`,
`board_attention`, `board_cards`, `board_comment`, `board_card`,
`board_action`, `board_request`, `board_respond`, `inbox_add`,
`compose_status` — OpenChamber/Antigravity point their MCP client at
`https://tony-dell.taila0626a.ts.net/apps/phoneapp/mcp` (deploy via
`phone-node.yml phone_action=deploy-app`, gated on card_id).

**Ada Hub / PWA**: hub fronts :8002/:8003/:8007 — no :8008 tab yet.

## 5. Naming gotchas (read before debugging "wrong name")

- **Resolved 2026-12-24:** the old split had BOTH :8002 and :8008 named
  "Chaba". Now: **:8002 = Ada** (Tony's personal, `ADA_PWA_NAME=Ada`,
  identity "Your name is Ada — Tony's personal assistant"), **:8008 =
  Chaba** (household/ops brain, `ADA_PWA_NAME=Chaba`).
- `@ada` on LINE → :8002 Ada; `@chaba` → :8008 household Chaba.
  `LINE_NAME_TH` has no `ada:` entry yet — @ada shows the raw account
  name in Thai contexts (add `ada:เอด้า` if wanted).
- The **Chaba phone app CHABA tile was fixed 2026-12-25** — lanes are
  now ada/house/kaewta/guest/kraut (see §4); :8002 answers as Ada.
- `ada-ha-michael` → renamed `ada-ai-kraut` (done 2026-10-16); old route
  kept as legacy alias. `ADA_INSTANCE_ID=michael` kept to pin banks.
- `ada-kk-dev` persona-lanes yml says host idc03 — **live unit runs on
  omen :8009** (LINE dev names point at omen tailnet IP).
- **SSOT↔live drift found 2026-12-25:** `idc03-serve` declares
  `/apps/ha/ada-guest` (:8011) and `/apps/roster-shim` (:8796) mounts
  that are NOT in live `tailscale serve status` — the serve config
  predates/lost those mounts. check-serve-config watchdog should flag;
  verify whether it runs on idc03.

## 6. Memory model

- **Banks**: 26 configured on the tony lane (`/api/health
  memory_banks.bank_count`). `person.tony` = `full: true` → every bank
  read+write; shared `general/home/people/purchase/trip` + person-scoped
  `personal-<person>` + instance banks (tony-projects, devin, github,
  cms, kb-*, chaba-docs…). Per-bank `write_policy` (e.g., `confirmed`
  for general) still gates writes.
- **KK**: shared + personal-kk read; personal-kk write. **CMS-only
  pilot** (card kk-cms-only-memory-pilot-acceptance, 2026-11-26):
  bank tools + web_search excluded on ada-kk — revert = restore to
  `include:`.
- **Guests** (:8011): file-backed chaba store, PUBLIC notes only —
  never MDDB, never private writes, free-pool Gemini only.
- **Recall path**: `ada_memory_search` (fts-first), `ada_session_recall`,
  `conv_journal`. Voice-status reads on BOTH tony+kk lanes since
  2026-12-24: `ada_fleet_jobs` + `nest_status` + `host_status`.
- **Tony's tool surface**: full since 2026-12-24 — every declared tool
  (~72 seats) except `home_status`/`home_history` (habit/camera tools,
  no pose pipeline on this lane). The old keep-list had silently dead
  alias entries — `wp_*`/`cpt_post`/`place_report`→`wp` seat and
  `ada_persona`/`ada_resolve_action`→`ada_info` seat were OFF despite
  appearing included; full surface fixed that.

## 7. Authority tiers

| Tier | Who | Lane | Memory | Tools |
|---|---|---|---|---|
| owner | Tony | ada-ha-tony :8002 **Ada** | all banks, full:true | full surface |
| member | KK, Michael(kraut), nhong, testo | own/shared lanes | person-scoped banks | per-person profile |
| household | shared brain | ada-chaba :8008 **Chaba** | instance `chaba` + shared ops | ops keep-list |
| guest | visitors | ada-guest :8011 | public notes only | allowlist, no private writes |

Actuation fence for guests is **HA credential scoping** (zero HA token
v1 on :8011), not code — the real boundary.

## 8. Tool-policy catalog (env-managed; verified live 2027-01-01)

Tool policy is **per backend service**, not per channel or caller: each
lane's `backend.env` sets `ADA_INCLUDED_TOOLS` (allowlist — everything not
named is excluded, including late-merged decls) and/or
`ADA_EXCLUDED_TOOLS` (denylist). Read per session in
`realtime_provider._session_config`. Text channels additionally drop
voice-only decls via generated `tool-surfaces/ada-voice/channel-decls.yml`.
Env files live at `~/.config/secrets/<lane>.env` on idc03 — **the env file
is the live truth; this table is a dated snapshot.**

| Lane | Env file | Mode | HA control? | Notes |
|---|---|---|---|---|
| ada-ha-tony :8002 **Ada** | `tony-ha/backend.env` | INCLUDED (48-name keep-list ≈ full surface) + EXCLUDED `home_status,home_history` | ✅ yes (`control_entity`, `home_search`, `get_home_state`, `ada_ha_*`…) | Tony's personal lane; only habit/camera-history tools stripped |
| ada-chaba :8008 **Chaba** | `ada-chaba.env` | INCLUDED ops keep-list (30 names) + EXCLUDED (24 names) | ⚠️ partial — `control_entity`/`home_search`/`get_home_state` ARE in the keep-list; excluded are media/camera/devin/drive/youtube tools | Household/ops brain; HA upstream tony-omen :8123 |
| ada-kk :8007 **Kaewta** | `kk-ha/backend.env` | INCLUDED (24 names) + EXCLUDED (35 names) | ❌ no — `control_entity`, `home_search`, `home_status`, `ada_ha_*`, `get_rk600_weather` all excluded | CMS-only memory pilot; banks excluded too |
| ada-ai-kraut :8003 **Kraut** | `michael-ha/backend.env` | EXCLUDED only (10 names: calendar/tasks/habits) | ✅ yes — no HA tools in the exclude list; HA upstream mn-ha | **Model lane currently broken** — ADA-3975 |
| ada-ha-ada :8006 **Ada Lab** | `ada-ha/backend.env` | EXCLUDED only (21 names) | ❌ no — every HA control/read tool excluded (`control_*`, `ada_ha_*`, `home_search`, cameras, vcast) | Lab lane on tony-omen :8125 upstream |
| ada-guest :8011 **Chaba guests** | `ada-guest.env` | **no tool env vars** → full decls | ⚠️ de facto no — zero HA token v1, calls would fail; fence is credentials not decls | `CHABA_MEMORY=1`, file-backed public notes only, free-pool Gemini |
| ada-dev (omen :8005, idle) | `ada-dev.env` | EXCLUDED (empty on idc03 copy) | n/a | shared lab lane |

**Exact lists** (snapshot, comma-joined in env files):

- **:8002 INCLUDED**: `ada_memory_search, ada_remember, ada_forget,
  ada_session_recall, cms_read, cms_publish_page, cms_edit, conv_journal,
  chat_send, calendar_read, calendar_write, plan_day, tasks, web_search,
  ada_persona, speaker_profiles, voice_fx, set_facial_expression,
  ada_market_quote, ada_render_video, ada_render_image, page_snapshot,
  trip_calendar, doc_read, place_report, map_embed, wp_post, cpt_post,
  wp_read, wp_update, get_rk600_weather, get_home_state, home_search,
  control_entity, ada_resolve_action, ha_confidence, cast_to_screen,
  cctv_wall, ada_camera_snapshot, vcast_snapshot, vcast_gesture, tv_action,
  gev_command, docs, drive, kanban, devin, devin_read, ada_device_acl,
  ada_member_keys, ada_enroll_speaker, ada_ops, percussion, yt, ada_look,
  ada_track_device`
- **:8008 INCLUDED**: `ada_memory_search, ada_remember, ada_forget,
  ada_session_recall, cms_read, cms_publish_page, cms_edit, conv_journal,
  chat_send, calendar_read, calendar_write, plan_day, tasks, web_search,
  ada_persona, speaker_profiles, ada_render_image, page_snapshot, doc_read,
  place_report, trip_calendar, wp_post, cpt_post, get_rk600_weather,
  get_home_state, home_search, control_entity, ha_confidence, docs,
  kanban, devin_read, ada_ops`
- **:8008 EXCLUDED**: `ada_market_quote, ada_render_video,
  ada_resolve_action, cast_to_screen, cctv_wall, ada_camera_snapshot,
  vcast_snapshot, vcast_gesture, tv_action, gev_command, drive, devin,
  ada_device_acl, ada_member_keys, ada_enroll_speaker, percussion, yt,
  ada_look, ada_track_device, voice_fx, set_facial_expression,
  home_status, home_history`
- **:8007 INCLUDED**: `cms_read, conv_journal, wp_post, cpt_post, wp_read,
  wp_update, chat_send, calendar_read, calendar_write, plan_day, tasks,
  ada_persona, speaker_profiles, voice_fx, set_facial_expression,
  ada_market_quote, ada_render_image, page_snapshot, trip_calendar,
  doc_read, place_report, kk_places`
- **:8007 EXCLUDED**: `ada_memory_search, ada_remember, ada_forget,
  ada_session_recall, web_search, cms_publish_page, cms_edit,
  ada_render_video, ada_resolve_action, vcast_snapshot, vcast_gesture,
  devin, devin_read, kanban, docs, drive, yt, cast_to_screen, cctv_wall,
  tv_action, gev_command, control_entity, get_home_state, home_search,
  home_status, home_history, ha_confidence, get_rk600_weather,
  ada_camera_snapshot, ada_look, ada_track_device, ada_member_keys,
  ada_device_acl, ada_enroll_speaker, ada_ops, percussion`
- **:8003 EXCLUDED**: `calendar_list_calendars, calendar_list_events,
  calendar_freebusy, plan_day, calendar_create_event, calendar_delete_event,
  tasks_list, tasks_add, tasks_complete, get_habit_status,
  report_habit_observation`
- **:8006 EXCLUDED**: `vcast_say, get_habit_status, report_habit_observation,
  control_entity, control_cover, press_button, control_media_player,
  tv_action, gev_command, cctv_snapshot, cctv_wall, ada_camera_snapshot,
  get_home_state, list_home_devices, search_home_devices, ada_ha_get_state,
  ada_ha_search_devices, ada_ha_search_sensors, ada_ha_recall,
  ada_ha_history, ada_ha_get_device_confidence, ada_ha_set_device_confidence,
  home_search`

**Open spec — "Ada without HA control" (2026-01-01):** Tony wants
@ChabaClawBot TG lane and the Chaba-phone `voice-ada` tile (:8002) to get
Ada's persona/tools **minus HA control**. No mechanism exists today:
`ADA_INCLUDED/EXCLUDED_TOOLS` are process env (whole backend), and
`channel-decls.yml` only strips voice-only decls per channel. Options:
(a) new restricted backend instance cloning `tony-ha/backend.env` minus
CONTROL/HA decls (clean, matches per-persona pattern, costs ~500MB on
idc03); (b) per-caller tool policy keyed on the WS api_key caller (needs
backend change); (c) new channel value in `ssot.tools.yml` vocab +
regen channel-decls.yml (decl-strip only, lighter). Decision pending.
