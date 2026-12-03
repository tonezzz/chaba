# Secrets slot coverage audit — 2026-12-03

Card: secrets-slot-coverage-audit (found during OPS-1680 phase B).

Method: for every `secrets_slots` entry in `ansible/inventory/host_vars/*/vars.yml` (7 hosts),
live KEY NAMES were collected with `grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' ~/.config/secrets/<slot> | sort -u`
(names only — no values read or recorded) and compared against declared var names from
`secrets_config` (plaintext secrets-config.yml) + `secrets_vault` (vault.yml key names extracted on
the tony-dell controller via `ansible-vault view` piped through an in-memory parser — values never
written to disk or output). Raw-format slots carry whole-file vault `content`; key coverage does not
apply — verdict is `raw-vault` when vault content exists.

## Verdicts

| verdict | meaning |
|---|---|
| fully-declared | every live key name is declared in secrets_config ∪ secrets_vault; converge is lossless |
| partial | slot has declared backing but ≥1 live key is undeclared — secrets_apply would DROP it |
| undeclared-content | live keys exist but slot has no config/vault backing — converge skips the file (safe but unmanaged) |
| raw-vault | raw-format slot with vault `content` — fully managed |
| missing-file | declared slot absent on host |

## con01 — 6 slots: fully-declared=4, fully-declared (fixed this audit)=1, raw-vault=1

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| backup-age.key | raw | 0 | <vault-content> | — | raw-vault |
| chaba-paid.env | env | 2 | GEMINI_API_KEY,GEMINI_BASE_URL | — | fully-declared (fixed this audit) |
| cline-kanban.env | env | 4 | CLINE_LITELLM_BASE,CLINE_LITELLM_KEY,CLINE_OR_KEY,CLINE_PROXY_PASSCODE | — | fully-declared |
| doc-archive.env | env | 3 | DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_BIND,DOC_ARCHIVE_PORT | — | fully-declared |
| litellm-chaba.env | env | 4 | GEMINI_API_KEY,GEMINI_BASE_URL,LITELLM_KEY,LITELLM_URL | — | fully-declared |
| opencode-serve.env | env | 4 | LITELLM_KEY,LITELLM_URL,OPENCODE_PASSWORD,OPENCODE_SERVER_PASSWORD | — | fully-declared |

## idc02 — 28 slots: fully-declared=24, raw-vault=4

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| ada-lab.env | env | 35 | ADA_API_KEY,ADA_API_KEYS,ADA_AUDIO_ARCHIVE,ADA_BGE_SHADOW_ENABLED,ADA_BGE_SHADOW_MDDB_URL,ADA_BGE_SHADOW_RERANK_TOKEN,ADA_BGE_SHADOW_RERANK_URL,ADA_BGE_SHADOW_TIMEOUT_S,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GS_EVAL_SCRIPT,ADA_GS_IMAGE_ROOTS,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_SPEAKER_ID,ADA_SPEAKER_THRESHOLD,ADA_VISION_API_KEY,ADA_VISION_BASE_URL,ADA_VISION_MODE,ADA_VISION_MODEL,ADA_VMS_SNAP_URL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,VCAST_API | — | fully-declared |
| backup-age.key | raw | 0 | <vault-content> | — | raw-vault |
| bge-rerank.env | env | 1 | RERANK_AUTH_TOKEN | — | fully-declared |
| caddy-edge.env | env | 1 | BOARD_EDGE_KEY | — | fully-declared |
| camwall.env | env | 5 | CAMERAS_JSON,CAMWALL_DATA,CAMWALL_OWN,CAMWALL_PUSH,YTDLP | — | fully-declared |
| chaba-paid.env | env | 1 | GEMINI_API_KEY | — | fully-declared |
| cloudflare-access.env | env | 2 | CF_ACCESS_API_TOKEN,CF_API_ACCOUNT_ID | — | fully-declared |
| cloudflare.env | env | 2 | CF_API_ACCOUNT_ID,CF_API_TOKEN | — | fully-declared |
| gcp-gen-lang-client.env | env | 1 | GCP_PROJECT_ID | — | fully-declared |
| gpu-queue.env | env | 1 | DATABASE_URL | — | fully-declared |
| ha-mn-ha-dev.env | env | 2 | HASS_TOKEN,HA_LONG_LIVED_TOKEN | — | fully-declared |
| litellm-ada.env | env | 2 | LITELLM_KEY,LITELLM_URL | — | fully-declared |
| litellm-chaba.env | env | 2 | LITELLM_KEY,LITELLM_URL | — | fully-declared |
| litellm-keys.env | env | 3 | LITELLM_KEY_ADA,LITELLM_KEY_BENCH,LITELLM_KEY_CHABA | — | fully-declared |
| mddb.env | env | 1 | MDDB_REPLICATION_SECRET | — | fully-declared |
| notebooklm-rest-api.env | env | 4 | NOTEBOOKLM_KEEPALIVE_INTERVAL,NOTEBOOKLM_QUEUE_WRITES,NOTEBOOKLM_REST_API_KEYS,NOTEBOOKLM_REST_KEY_SCOPES | — | fully-declared |
| openchamber.env | env | 1 | OPENCHAMBER_UI_PASSWORD | — | fully-declared |
| opencode-serve.env | env | 4 | LITELLM_KEY,LITELLM_URL,OPENCODE_PASSWORD,OPENCODE_SERVER_PASSWORD | — | fully-declared |
| opencode-serve.password | raw | 0 | <vault-content> | — | raw-vault |
| openrouter.env | env | 1 | OPENROUTER_API_KEY | — | fully-declared |
| or-next-key | raw | 0 | <vault-content> | — | raw-vault |
| plesk-cargo-maintenance-request.md | raw | 0 | <vault-content> | — | raw-vault |
| plesk-ssh.env | env | 3 | PLESK_HOST,PLESK_PASSWORD,PLESK_USER | — | fully-declared |
| report-api.env | env | 1 | REPORT_API_TOKEN | — | fully-declared |
| restic-fleet.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| secrets-console.env | env | 3 | SECRETS_CONSOLE_API_KEY,SECRETS_LOCAL_HOST,SECRETS_VAULT_REPLICA | — | fully-declared |
| vcast-real.env | env | 1 | ADA_ADMIN_KEY | — | fully-declared |
| wp-boards.env | env | 3 | WP_APP_PASSWORD,WP_APP_USER,WP_SITE_URL | — | fully-declared |

## idc03 — 49 slots: fully-declared=35, raw-vault=14

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| ada-ai-kraut.env | env | 6 | ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_TEXT_MODEL,ADA_TG_SEND_URL,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL | — | fully-declared |
| ada-chaba.env | env | 48 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_API_KEYS,ADA_BANKQ_ROUTER_MODE,ADA_BANKQ_ROUTER_URL,ADA_CMS_BASE,ADA_CMS_COLLECTION,ADA_COMMAND_LANE_TIMEOUT_S,ADA_COMMAND_LLM_URL,ADA_CONTEXT_TARGET_TOKENS,ADA_CONTEXT_TRIGGER_TOKENS,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_IDENTITY_INSTRUCTIONS,ADA_INCLUDED_TOOLS,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_NOTIFY_URL,ADA_PWA_NAME,ADA_SNAP_PUBLIC_BASE,ADA_SPEAKER_SHADOW_MODEL,ADA_SPEAKER_THRESHOLD,ADA_TOOL_CALL_BUDGET,ADA_VISION_API_KEY,ADA_VISION_BASE_URL,ADA_VISION_MODE,ADA_VISION_MODEL,ADA_VMS_SNAP_URL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL,MDDB_CMS_URL,MDDB_OPS_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,REPORT_API_TOKEN,REPORT_API_URL,VCAST_API | — | fully-declared |
| ada-dev.env | env | 31 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_API_KEYS,ADA_BGE_SHADOW_ENABLED,ADA_BGE_SHADOW_MDDB_URL,ADA_BGE_SHADOW_RERANK_TOKEN,ADA_BGE_SHADOW_RERANK_URL,ADA_BGE_SHADOW_TIMEOUT_S,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_GS_EVAL_SCRIPT,ADA_GS_IMAGE_ROOTS,ADA_INPUT_POLISH,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_NOTIFY_URL,ADA_SNAP_PUBLIC_BASE,DEVTEAM_MODEL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,MDDB_BASE_URL,MDDB_CMS_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,VCAST_API | — | fully-declared |
| ada-free.env | raw | 0 | <vault-content> | — | raw-vault |
| ada-google-calendar-token.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-chaba-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-dev-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-kk-dev-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-tony.env | env | 60 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_API_KEYS,ADA_BANKQ_ROUTER_MODE,ADA_BANKQ_ROUTER_URL,ADA_BGE_SHADOW_ENABLED,ADA_BGE_SHADOW_MDDB_URL,ADA_BGE_SHADOW_RERANK_TOKEN,ADA_BGE_SHADOW_RERANK_URL,ADA_BGE_SHADOW_TIMEOUT_S,ADA_CMS_BASE,ADA_COMMAND_LANE_TIMEOUT_S,ADA_COMMAND_LLM_URL,ADA_CONTEXT_TARGET_TOKENS,ADA_CONTEXT_TRIGGER_TOKENS,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_GS_EVAL_SCRIPT,ADA_GS_IMAGE_ROOTS,ADA_IDENTITY_INSTRUCTIONS,ADA_INCLUDED_TOOLS,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_KEYS_FILE,ADA_PWA_NAME,ADA_RENDER_VIDEO_OPEN,ADA_SNAP_PUBLIC_BASE,ADA_SPEAKER_SHADOW_MODEL,ADA_SPEAKER_THRESHOLD,ADA_TEXT_MODEL,ADA_TOOL_CALL_BUDGET,ADA_VISION_API_KEY,ADA_VISION_BASE_URL,ADA_VISION_MODE,ADA_VISION_MODEL,ADA_VMS_SNAP_URL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL,MDDB_CMS_URL,MDDB_OPS_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,OPENROUTER_API_KEY,REPORT_API_TOKEN,REPORT_API_URL,TG_VOICE_TRANSCRIBE,TG_WHISPER_MODEL,TG_WHISPER_URL,VCAST_API | — | fully-declared |
| ada-kk-dev.env | env | 34 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_API_KEYS,ADA_CALENDAR_FILE,ADA_CMS_ANON_READ,ADA_CMS_BASE,ADA_CMS_CATALOG_PRIME,ADA_CMS_COLLECTION,ADA_COMMAND_LANE_TIMEOUT_S,ADA_COMMAND_LLM_URL,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_IDENTITY_INSTRUCTIONS,ADA_INCLUDED_TOOLS,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_NOTIFY_URL,ADA_PRIME_SKIP_HISTORY,ADA_SESSION_PRIME,ADA_SNAP_PUBLIC_BASE,DEVTEAM_MODEL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,MDDB_BASE_URL,MDDB_CMS_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,VCAST_API | — | fully-declared |
| ada-paid.env | raw | 0 | <vault-content> | — | raw-vault |
| ada-pi-pwa.env | env | 21 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_GS_EVAL_SCRIPT,ADA_GS_IMAGE_ROOTS,ADA_INSTANCE_ID,ADA_KEYS_FILE,ADA_SNAP_PUBLIC_BASE,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL,MDDB_CMS_URL,VCAST_API | — | fully-declared |
| backup-age.key | raw | 0 | <vault-content> | — | raw-vault |
| board-api.env | env | 1 | BOARD_API_EDGE_KEY | — | fully-declared |
| camwall.env | env | 6 | CAMWALL_DATA,CAMWALL_OWN,CAMWALL_PUSH,GO2RTC_URL,VMS_SNAP_URL,YTDLP | — | fully-declared |
| chaba-paid.env | raw | 0 | <vault-content> | — | raw-vault |
| chaba-stack.env | env | 9 | AP_ENCRYPTION_KEY,AP_JWT_SECRET,AP_POSTGRES_PASSWORD,GEMINI_API_KEY,OPENAI_API_KEY,POSTGRES_DB,POSTGRES_PASSWORD,POSTGRES_USER,YOMI_PASSWORD_HASH | — | fully-declared |
| cloudflare.env | env | 3 | CF_API_ACCOUNT_ID,CF_API_TOKEN,CF_API_WORKER_TOKEN | — | fully-declared |
| doc-archive.env | env | 4 | DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_BIND,DOC_ARCHIVE_PORT,MDDB_BASE | — | fully-declared |
| gemini-keys.env | env | 5 | GEMINI_API_KEY_FREE,GEMINI_API_KEY_KK,GEMINI_API_KEY_MICHAEL,GEMINI_API_KEY_PAID,GEMINI_API_KEY_TONY | — | fully-declared |
| groq.env | env | 1 | GROQ_API_KEY | — | fully-declared |
| ha-mn-ha-dev.env | env | 2 | HASS_TOKEN,HA_LONG_LIVED_TOKEN | — | fully-declared |
| home-assistant-token.env | env | 1 | HA_LONG_LIVED_TOKEN | — | fully-declared |
| input-bridge.env | env | 1 | ADA_ADMIN_KEY | — | fully-declared |
| kaewta-paid.env | raw | 0 | <vault-content> | — | raw-vault |
| line-bot.env | env | 19 | LINE_ALLOWED_GROUP_IDS,LINE_ALLOWED_USER_IDS,LINE_BULK_COALESCE_S,LINE_BULK_LANES,LINE_CHANNEL_ACCESS_TOKEN,LINE_CHANNEL_SECRET,LINE_DEFAULT_PERSONA,LINE_GROUP_PERSONA,LINE_IDLE_SESSION_S_NIGHT,LINE_LANE_ALLOW,LINE_LANE_DEFAULT,LINE_LANE_LOCK,LINE_NAME_BACKENDS,LINE_NAME_TH,LINE_PERSON_ALIASES,LINE_PUBLIC_IMG_BASE,LINE_TEXT_MODE,LINE_USER_CALLERS,LINE_WHISPER_URL | — | fully-declared |
| litellm-branch-pilot-key.env | raw | 0 | <vault-content> | — | raw-vault |
| litellm-chaba.env | env | 2 | LITELLM_KEY,LITELLM_URL | — | fully-declared |
| litellm-keys.env | env | 10 | LITELLM_KEY_ADA,LITELLM_KEY_ADA_DEV,LITELLM_KEY_BENCH,LITELLM_KEY_CHABA,LITELLM_KEY_CLINE,LITELLM_KEY_EVAL_JUDGE,LITELLM_KEY_KK,LITELLM_KEY_MDDB,LITELLM_KEY_MICHAEL,LITELLM_URL | — | fully-declared |
| litellm.env | env | 13 | DATABASE_URL,GENERIC_LOGGER_ENDPOINT,GENERIC_LOGGER_HEADERS,LITELLM_MASTER_KEY,LITELLM_SALT_KEY,LITELLM_UI_PASSWORD,LITELLM_UI_USERNAME,OPENROUTER_API_KEY,OPENROUTER_BENCH_API_KEY,POSTGRES_DB,POSTGRES_PASSWORD,POSTGRES_USER,SPEND_HOOK_TOKEN | — | fully-declared |
| mddb-follower.env | env | 2 | MDDB_MCP_API_KEYS,MDDB_REPLICATION_SECRET | — | fully-declared |
| mddb-gemini.env | env | 19 | EMBED_GATEWAY_BASE,EMBED_GATEWAY_MODEL,GEMINI_API_KEY_PAID,GEMINI_FREE_KEYS_01,GEMINI_FREE_KEYS_02,GEMINI_FREE_KEYS_03,GEMINI_FREE_KEYS_04,GEMINI_FREE_KEYS_05,GEMINI_FREE_KEYS_06,GEMINI_FREE_KEYS_07,GEMINI_FREE_KEYS_08,GEMINI_FREE_KEYS_09,GEMINI_FREE_KEYS_10,LITELLM_KEY,LITELLM_URL,OPENROUTER_PRIMARY,OR_FALLBACK_DAILY_CAP,PAID_GEMINI_DAILY_CAP,PAID_GEMINI_HOURLY_CAP | — | fully-declared |
| notebooklm-rest-api.env | raw | 0 | <vault-content> | — | raw-vault |
| obsidian.env | env | 5 | ADA_API_KEY,ADA_DEPLOY,ADA_MEMORY_MDDB_URL,ADA_MEMORY_VAULT,ADA_VAULT_REPO | — | fully-declared |
| opencode-serve.env | env | 4 | LITELLM_KEY,LITELLM_URL,OPENCODE_PASSWORD,OPENCODE_SERVER_PASSWORD | — | fully-declared |
| openrouter.env | env | 1 | OPENROUTER_API_KEY | — | fully-declared |
| or-management.txt | raw | 0 | <vault-content> | — | raw-vault |
| or-tony-mddb.txt | raw | 0 | <vault-content> | — | raw-vault |
| restic-fleet.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| rikacloud.env | env | 2 | RIKA_ACCOUNT,RIKA_PASSWORD | — | fully-declared |
| telegram-bot.env | env | 12 | TELEGRAM_ALLOWED_CHAT_IDS,TELEGRAM_BOT_TOKEN,TELEGRAM_CHAT_CALLERS,TELEGRAM_MODE,TELEGRAM_USER_CALLERS,TG_PERSONA_NAME,TG_SECRET_TOKEN,TG_SPEAKER_TAG,TG_VOICE_TRANSCRIBE,TG_WEBHOOK_LISTEN,TG_WHISPER_MODEL,TG_WHISPER_URL | — | fully-declared |
| telegram-devnest-bot.env | env | 9 | BOARD_API_BASE,TELEGRAM_ALLOWED_CHAT_IDS,TELEGRAM_APPROVER_IDS,TELEGRAM_BOT_TOKEN,TELEGRAM_MODE,TELEGRAM_USER_CALLERS,TG_PERSONA_NAME,TG_SPEAKER_TAG,TG_WEBHOOK_LISTEN | — | fully-declared |
| telegram-kk-bot.env | env | 14 | ADA_KEYS_FILE,ADA_WS_URL,TELEGRAM_ALLOWED_CHAT_IDS,TELEGRAM_BOT_TOKEN,TELEGRAM_MODE,TELEGRAM_STATE_FILE,TELEGRAM_USER_CALLERS,TG_PERSONA_NAME,TG_SPEAKER_TAG,TG_VOICE_TRANSCRIBE,TG_WEBHOOK_LISTEN,TG_WEBHOOK_PATH,TG_WHISPER_MODEL,TG_WHISPER_URL | — | fully-declared |
| telegram-mn-bot.env | env | 18 | ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_KEYS_FILE,ADA_WS_URL,TELEGRAM_ALLOWED_CHAT_IDS,TELEGRAM_BOT_TOKEN,TELEGRAM_MODE,TELEGRAM_STATE_FILE,TELEGRAM_USER_CALLERS,TG_PERSONA_NAME,TG_PUSH_DENY,TG_REPLY_TAG,TG_SPEAKER_TAG,TG_STT_BACKEND,TG_VOICE_TRANSCRIBE,TG_WEBHOOK_LISTEN,TG_WHISPER_PROMPT,TG_WHISPER_URL | — | fully-declared |
| usage-feed.env | env | 2 | CHABA_USAGE_FEED_TOKEN,CHABA_USAGE_FEED_URL | — | fully-declared |
| wiki-h3-gizmo.env | env | 4 | WIKI_EDUCATION_WRITE,WIKI_HOST,WIKI_PASSWORD,WIKI_USER | — | fully-declared |
| wiki-kk.txt | raw | 0 | <vault-content> | — | raw-vault |
| wp-boards-users.env | env | 2 | WP_USER_KK_PASSWORD,WP_USER_NHONG_PASSWORD | — | fully-declared |
| wp-boards.env | env | 3 | WP_APP_PASSWORD,WP_APP_USER,WP_SITE_URL | — | fully-declared |

## mn01 — 12 slots: fully-declared=8, raw-vault=4

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| ada-google-calendar-token.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-michael-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-michael.env | env | 18 | ADA_API_KEY,ADA_API_KEYS,ADA_CONTEXT_TARGET_TOKENS,ADA_CONTEXT_TRIGGER_TOKENS,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_INSTANCE_ID,DISABLE_GET_HOME_STATE,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL | — | fully-declared |
| ada-ha-tony-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-tony.env | env | 16 | ADA_API_KEY,ADA_API_KEYS,ADA_DASHBOARD_URL_PATH,ADA_INSTANCE_ID,ADA_SESSION_TTL_S,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,OPENROUTER_API_KEY | — | fully-declared |
| ada-vault.env | env | 1 | ADA_API_KEY | — | fully-declared |
| ha-mn-ha-dev.env | env | 2 | HASS_TOKEN,HA_LONG_LIVED_TOKEN | — | fully-declared |
| home-assistant-token.env | env | 1 | HA_LONG_LIVED_TOKEN | — | fully-declared |
| icloud-mcp.env | env | 3 | ICLOUD_APP_PASSWORD,ICLOUD_EMAIL,USE_LOCAL_MODE | — | fully-declared |
| notebooklm-rest-api.env | raw | 0 | <vault-content> | — | raw-vault |
| openrouter.env | env | 1 | OPENROUTER_API_KEY | — | fully-declared |
| restic-fleet.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |

## tony-dell — 58 slots: fully-declared=43, raw-vault=15

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| ada-google-calendar-token.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-management.txt | raw | 0 | <vault-content> | — | raw-vault |
| ada-pi-pwa.env | env | 8 | ADA_API_KEY,ADA_INSTANCE_ID,GEMINI_API_KEY,HOME_ASSISTANT_HOME_PLUGS,HOME_ASSISTANT_PERSON,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL,MDDB_BASE_URL | — | fully-declared |
| ai-hub-extension.pem | raw | 0 | <vault-content> | — | raw-vault |
| asus-router.env | env | 3 | ASUS_ROUTER_HOST,ASUS_ROUTER_PASS,ASUS_ROUTER_USER | — | fully-declared |
| backup-age.key | raw | 0 | <vault-content> | — | raw-vault |
| chaba-guest.env | env | 12 | ADA_API_KEY,ADA_NOTIFY_KEY,ADA_SPEAKER_ID,CHABA_DIR,CHABA_GUEST_PASSWORD,CHABA_GUEST_USER,CHABA_HA_ORIGIN,CHABA_MEMORY,CHABA_RENDER_CMD,GEMINI_API_KEY,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL | — | fully-declared |
| claw-channel.env | env | 1 | CLAW_INGEST_KEY | — | fully-declared |
| cloudflare.env | env | 2 | CF_API_ACCOUNT_ID,CF_API_TOKEN | — | fully-declared |
| devnest-branch-code-fable-202611.txt | raw | 0 | <vault-content> | — | raw-vault |
| gemini-mic-test.env | env | 1 | GEMINI_API_KEY | — | fully-declared |
| gev-google-maps.env | env | 1 | GOOGLE_MAPS_API_KEY | — | fully-declared |
| github-mcp.env | env | 1 | GITHUB_ACCESS_TOKEN | — | fully-declared |
| google_credentials.json | raw | 0 | <vault-content> | — | raw-vault |
| gpu-queue.env | env | 1 | DATABASE_URL | — | fully-declared |
| ha-michael-live.env | env | 1 | HASS_TOKEN | — | fully-declared |
| ha-mn-ha-dev.env | env | 2 | HASS_TOKEN,HA_LONG_LIVED_TOKEN | — | fully-declared |
| home-assistant-token.env | env | 1 | HA_LONG_LIVED_TOKEN | — | fully-declared |
| ipcam65.env | env | 2 | IPCAM65_PASS,IPCAM65_USER | — | fully-declared |
| kk-ha-bootstrap.env | raw | 0 | <vault-content> | — | raw-vault |
| kk-mac-password.txt | raw | 0 | <vault-content> | — | raw-vault |
| langsmith-open-swe-ada-test.env | env | 4 | LANGSMITH_API_KEY,LANGSMITH_ENDPOINT,LANGSMITH_PROJECT,LANGSMITH_TRACING | — | fully-declared |
| litellm-ada.env | env | 2 | LITELLM_KEY,LITELLM_URL | — | fully-declared |
| litellm-chaba.env | env | 2 | LITELLM_KEY,LITELLM_URL | — | fully-declared |
| litellm-key.txt | raw | 0 | <vault-content> | — | raw-vault |
| litellm-keys.env | env | 3 | LITELLM_KEY_BENCH,LITELLM_KEY_CHABA,LITELLM_KEY_EVAL_JUDGE | — | fully-declared |
| mddb-gemini.env | env | 19 | EMBED_GATEWAY_BASE,EMBED_GATEWAY_MODEL,GEMINI_API_KEY_PAID,GEMINI_FREE_KEYS_01,GEMINI_FREE_KEYS_02,GEMINI_FREE_KEYS_03,GEMINI_FREE_KEYS_04,GEMINI_FREE_KEYS_05,GEMINI_FREE_KEYS_06,GEMINI_FREE_KEYS_07,GEMINI_FREE_KEYS_08,GEMINI_FREE_KEYS_09,GEMINI_FREE_KEYS_10,LITELLM_KEY,LITELLM_URL,OPENROUTER_PRIMARY,OR_FALLBACK_DAILY_CAP,PAID_GEMINI_DAILY_CAP,PAID_GEMINI_HOURLY_CAP | — | fully-declared |
| nodered-credential-secret.txt | raw | 0 | <vault-content> | — | raw-vault |
| nodered-ha.env | env | 2 | HASS_TOKEN,NODE_RED_CREDENTIAL_SECRET | — | fully-declared |
| notebooklm-rest-api.env | env | 4 | NOTEBOOKLM_KEEPALIVE_INTERVAL,NOTEBOOKLM_QUEUE_WRITES,NOTEBOOKLM_REST_API_KEYS,NOTEBOOKLM_REST_KEY_SCOPES | — | fully-declared |
| open-notebook.env | env | 3 | GOOGLE_API_KEY,OPEN_NOTEBOOK_ENCRYPTION_KEY,OPEN_NOTEBOOK_PASSWORD | — | fully-declared |
| openchamber.env | env | 1 | OPENCHAMBER_UI_PASSWORD | — | fully-declared |
| opencode-serve.env | env | 4 | LITELLM_KEY,LITELLM_URL,OPENCODE_PASSWORD,OPENCODE_SERVER_PASSWORD | — | fully-declared |
| openrouter.env | raw | 0 | <vault-content> | — | raw-vault |
| or-management.txt | raw | 0 | <vault-content> | — | raw-vault |
| or-next-key | raw | 0 | <vault-content> | — | raw-vault |
| or-tony-mddb.txt | raw | 0 | <vault-content> | — | raw-vault |
| oswe-eval.env | env | 1 | OPEN_SWE_API_KEY | — | fully-declared |
| postgres-mcp.env | env | 1 | DATABASE_URL | — | fully-declared |
| report-api.env | env | 1 | REPORT_API_TOKEN | — | fully-declared |
| restic-dell.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| restic-fleet-idc02.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| restic-fleet-idc03.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| restic-fleet-mn01.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| restic-fleet-tony-macbook.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| restic-fleet-tony-omen.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| restic-offsite.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| secrets-console.env | env | 3 | SECRETS_CONSOLE_API_KEY,SECRETS_LOCAL_HOST,SECRETS_VAULT_REPLICA | — | fully-declared |
| telegram-bot.env | env | 1 | TG_SPEAKER_TAG | — | fully-declared |
| telegram-devnest-bot.env | env | 7 | TELEGRAM_ALLOWED_CHAT_IDS,TELEGRAM_BOT_TOKEN,TELEGRAM_MODE,TELEGRAM_USER_CALLERS,TG_PERSONA_NAME,TG_SPEAKER_TAG,TG_WEBHOOK_LISTEN | — | fully-declared |
| telegram-kk-bot.env | env | 1 | TG_SPEAKER_TAG | — | fully-declared |
| tony-groq.txt | raw | 0 | <vault-content> | — | raw-vault |
| tony-or-devnest-fable.env | env | 1 | LITELLM_KEY_BRANCH_CODE_FABLE | — | fully-declared |
| wiki-h3-gizmo.env | env | 9 | WIKI_FTP_HOST,WIKI_FTP_PASSWORD,WIKI_FTP_USER,WIKI_HOST,WIKI_PASSWORD,WIKI_SSH_HOST,WIKI_SSH_PASSWORD,WIKI_SSH_USER,WIKI_USER | — | fully-declared |
| wp-boards.env | env | 3 | WP_APP_PASSWORD,WP_APP_USER,WP_SITE_URL | — | fully-declared |
| xiaomi-c100-token.env | env | 1 | XIAOMI_C100_TOKEN | — | fully-declared |
| xiaomi-miot.env | env | 3 | MIOT_PASSWORD,MIOT_SERVER,MIOT_USERNAME | — | fully-declared |
| xmeye-dvr.env | env | 6 | XMEYE_DVR_NOBLE_A_CLOUD_ID,XMEYE_DVR_NOBLE_A_PASS,XMEYE_DVR_NOBLE_A_USER,XMEYE_DVR_NOBLE_CLUB_CLOUD_ID,XMEYE_DVR_NOBLE_CLUB_PASS,XMEYE_DVR_NOBLE_CLUB_USER | — | fully-declared |

## tony-macbook — 37 slots: fully-declared=13, raw-vault=24

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| TonyDvnstBot tg-tony-devnest-bot.env | env | 3 | DEVNEST_TG_BOT,DEVNEST_TG_GROUP,DEVNEST_TG_TOKEN | — | fully-declared |
| ada-ha-token.env | env | 1 | HA_LONG_LIVED_TOKEN | — | fully-declared |
| ada-ha-token.txt | raw | 0 | <vault-content> | — | raw-vault |
| ada-keys.env | raw | 0 | <vault-content> | — | raw-vault |
| all-ha-bot-tokens.env | env | 5 | ADA_HA_AdaBot_TOKEN,DevNest_HA_DevNestBot,KK_HA_KaewtaBot_TOKEN,MN_HA_KrautBot_TOKEN,TONY_HA_AdaBot_TOKEN | — | fully-declared |
| cline-or-key.txt | raw | 0 | <vault-content> | — | raw-vault |
| con01-host-contabo.txt | raw | 0 | <vault-content> | — | raw-vault |
| contabo-backup-code.txt | raw | 0 | <vault-content> | — | raw-vault |
| devnest-branch-code-fable-202611.txt | raw | 0 | <vault-content> | — | raw-vault |
| gem-ada-paid.env | raw | 0 | <vault-content> | — | raw-vault |
| gem_kaewta-paid.env | raw | 0 | <vault-content> | — | raw-vault |
| gemini-keys.template.env | env | 11 | ADA_VISION_API_KEY,GEMINI_API_KEY,GEMINI_API_KEYS,GEMINI_API_KEY_2,GEMINI_API_KEY_FREE,GEMINI_API_KEY_KK,GEMINI_API_KEY_MICHAEL,GEMINI_API_KEY_PAID,GEMINI_API_KEY_TONY,GEMINI_API_KEY_TONY_FALLBACK,OPENROUTER_API_KEY | — | fully-declared |
| jack-opencode.env | env | 1 | APIToken | — | fully-declared |
| kk-gem-kaewta-free_mfA.env | raw | 0 | <vault-content> | — | raw-vault |
| kk-mac-password.txt | raw | 0 | <vault-content> | — | raw-vault |
| langsmith-open-swe-ada-test.env | env | 4 | LANGSMITH_API_KEY,LANGSMITH_ENDPOINT,LANGSMITH_PROJECT,LANGSMITH_TRACING | — | fully-declared |
| litellm-keys.env | env | 7 | LITELLM_KEY_ADA,LITELLM_KEY_BENCH,LITELLM_KEY_CHABA,LITELLM_KEY_KK,LITELLM_KEY_MDDB,LITELLM_KEY_MICHAEL,LITELLM_URL | — | fully-declared |
| opencode-serve.env | env | 4 | LITELLM_KEY,LITELLM_URL,OPENCODE_PASSWORD,OPENCODE_SERVER_PASSWORD | — | fully-declared |
| openrouter.env | env | 1 | OPENROUTER_API_KEY | — | fully-declared |
| or-chaba-daily.env | raw | 0 | <vault-content> | — | raw-vault |
| restic-fleet.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| roster-bootstrap.txt | raw | 0 | <vault-content> | — | raw-vault |
| roster-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| telegram-devnest-bot.env | env | 5 | TELEGRAM_BOT_TOKEN,TELEGRAM_MODE,TG_PERSONA_NAME,TG_SPEAKER_TAG,TG_WEBHOOK_LISTEN | — | fully-declared |
| tony-gem-ada-free-UCiA.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-gem-chaba-paid-0MDA.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-gem-kaewta-paid-bheg.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-gem-michael-free-VPnw.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-gem-ops-paid-F6Pg.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-gem-pool-paid-B7MQ.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-gem-yomi-free-TsXA.env | raw | 0 | <vault-content> | — | raw-vault |
| tony-groq.txt | raw | 0 | <vault-content> | — | raw-vault |
| tony-pass.env | raw | 0 | <vault-content> | — | raw-vault |
| vcast-real-macbook.env | env | 1 | ADA_ADMIN_KEY | — | fully-declared |
| wifi-repeater.txt | raw | 0 | <vault-content> | — | raw-vault |
| wiki-h3-gizmo.env | env | 3 | WIKI_HOST,WIKI_PASSWORD,WIKI_USER | — | fully-declared |
| zte-password.txt | raw | 0 | <vault-content> | — | raw-vault |

## tony-omen — 51 slots: fully-declared=39, raw-vault=12

| slot | fmt | live keys | declared | missing-live | verdict |
|---|---|---|---|---|---|
| ada-dev.env | env | 32 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_API_KEYS,ADA_BGE_SHADOW_ENABLED,ADA_BGE_SHADOW_MDDB_URL,ADA_BGE_SHADOW_RERANK_TOKEN,ADA_BGE_SHADOW_RERANK_URL,ADA_BGE_SHADOW_TIMEOUT_S,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_GS_EVAL_SCRIPT,ADA_GS_IMAGE_ROOTS,ADA_INPUT_POLISH,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_NOTIFY_URL,ADA_SNAP_PUBLIC_BASE,ADA_TEXT_MODEL,DEVTEAM_MODEL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,MDDB_BASE_URL,MDDB_CMS_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,VCAST_API | — | fully-declared |
| ada-free | raw | 0 | <vault-content> | — | raw-vault |
| ada-google-calendar-token.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-dev-keys.json | raw | 0 | <vault-content> | — | raw-vault |
| ada-ha-token.env | env | 1 | HA_LONG_LIVED_TOKEN | — | fully-declared |
| ada-kk-dev.env | env | 32 | ADA_ADMIN_PERSON,ADA_API_KEY,ADA_API_KEYS,ADA_CALENDAR_FILE,ADA_CMS_ANON_READ,ADA_CMS_BASE,ADA_CMS_CATALOG_PRIME,ADA_CMS_COLLECTION,ADA_COMMAND_LANE_TIMEOUT_S,ADA_COMMAND_LLM_URL,ADA_DASHBOARD_URL_PATH,ADA_EXCLUDED_TOOLS,ADA_GEMINI_REST_API_KEY,ADA_GEMINI_REST_BASE_URL,ADA_IDENTITY_INSTRUCTIONS,ADA_INCLUDED_TOOLS,ADA_INSTANCE_ID,ADA_JEV_URL,ADA_NOTIFY_URL,ADA_SNAP_PUBLIC_BASE,DEVTEAM_MODEL,DOC_ARCHIVE_API_KEY,DOC_ARCHIVE_URL,DOC_PRINT_SSH,GEMINI_API_KEY,MDDB_BASE_URL,MDDB_CMS_URL,NOTEBOOKLM_NOTEBOOK_ID,NOTEBOOKLM_NOTEBOOK_IDS_JSON,NOTEBOOKLM_REST_API_KEY,NOTEBOOKLM_REST_BASE_URL,VCAST_API | — | fully-declared |
| ada-paid | raw | 0 | <vault-content> | — | raw-vault |
| ada-pi-pwa.env | env | 1 | GEMINI_API_KEY | — | fully-declared |
| asus-router.env | env | 3 | ASUS_ROUTER_HOST,ASUS_ROUTER_PASS,ASUS_ROUTER_USER | — | fully-declared |
| backup-age.key | raw | 0 | <vault-content> | — | raw-vault |
| bge-rerank.env | env | 1 | RERANK_AUTH_TOKEN | — | fully-declared |
| boards-surf-thailand-com-wp-admin-credential | raw | 0 | <vault-content> | — | raw-vault |
| chaba-backup.env | env | 1 | CHABA_BACKUP_DB_PASSWORD | — | fully-declared |
| chaba-guest.env | env | 12 | ADA_API_KEY,ADA_NOTIFY_KEY,ADA_SPEAKER_ID,CHABA_DIR,CHABA_GUEST_PASSWORD,CHABA_GUEST_USER,CHABA_HA_ORIGIN,CHABA_MEMORY,CHABA_RENDER_CMD,GEMINI_API_KEY,HOME_ASSISTANT_TOKEN,HOME_ASSISTANT_URL | — | fully-declared |
| cloudflare.env | env | 3 | CF_API_ACCOUNT_ID,CF_API_TOKEN,CF_API_WORKER_TOKEN | — | fully-declared |
| devnest-branch-code-fable-202611.txt | raw | 0 | <vault-content> | — | raw-vault |
| doc-archive.env | env | 1 | DOC_ARCHIVE_API_KEY | — | fully-declared |
| github-mcp-new.env | env | 1 | GITHUB_PERSONAL_ACCESS_TOKEN | — | fully-declared |
| github-mcp.env | env | 1 | GITHUB_ACCESS_TOKEN | — | fully-declared |
| github-models.env | env | 1 | GITHUB_PERSONAL_ACCESS_TOKEN | — | fully-declared |
| github-pat.env | env | 1 | GITHUB_PERSONAL_ACCESS_TOKEN | — | fully-declared |
| google_credentials.json | raw | 0 | <vault-content> | — | raw-vault |
| ha-michael-live.env | env | 1 | HASS_TOKEN | — | fully-declared |
| ha-mn-ha-dev.env | env | 1 | HASS_TOKEN | — | fully-declared |
| home-assistant-token.env | env | 1 | HA_LONG_LIVED_TOKEN | — | fully-declared |
| ipcam65.env | env | 2 | IPCAM65_PASS,IPCAM65_USER | — | fully-declared |
| kk-mac-password.txt | raw | 0 | <vault-content> | — | raw-vault |
| langsmith-open-swe-ada-test.env | env | 4 | LANGSMITH_API_KEY,LANGSMITH_ENDPOINT,LANGSMITH_PROJECT,LANGSMITH_TRACING | — | fully-declared |
| line-bot.env | env | 4 | LINE_ALLOWED_USER_IDS,LINE_CHANNEL_ACCESS_TOKEN,LINE_CHANNEL_SECRET,LINE_USER_CALLERS | — | fully-declared |
| line-channel-secret | raw | 0 | <vault-content> | — | raw-vault |
| litellm-chaba.env | env | 2 | LITELLM_KEY,LITELLM_URL | — | fully-declared |
| nest-brains-gcrypt.env | env | 1 | NEST_GCRYPT_PASS | — | fully-declared |
| nodered-ha.env | env | 2 | HASS_TOKEN,NODE_RED_CREDENTIAL_SECRET | — | fully-declared |
| notebooklm-rest-api.env | raw | 0 | <vault-content> | — | raw-vault |
| open-notebook.env | env | 3 | GOOGLE_API_KEY,OPEN_NOTEBOOK_ENCRYPTION_KEY,OPEN_NOTEBOOK_PASSWORD | — | fully-declared |
| opencode-serve.env | env | 4 | LITELLM_KEY,LITELLM_URL,OPENCODE_PASSWORD,OPENCODE_SERVER_PASSWORD | — | fully-declared |
| opennb-mcp.env | env | 1 | ONB_PASSWORD | — | fully-declared |
| openrouter.env | env | 1 | OPENROUTER_API_KEY | — | fully-declared |
| or-next-key | raw | 0 | <vault-content> | — | raw-vault |
| postgres-mcp.env | env | 1 | DATABASE_URL | — | fully-declared |
| restic-fleet.env | env | 2 | RESTIC_PASSWORD,RESTIC_REPOSITORY | — | fully-declared |
| rikacloud.env | env | 2 | RIKA_ACCOUNT,RIKA_PASSWORD | — | fully-declared |
| router-192.168.1.1.env | env | 3 | ROUTER_IP,ROUTER_PASS,ROUTER_USER | — | fully-declared |
| telegram-bot.env | env | 6 | TELEGRAM_ALLOWED_CHAT_IDS,TELEGRAM_BOT_TOKEN,TELEGRAM_CHAT_CALLERS,TELEGRAM_MODE,TG_SECRET_TOKEN,TG_WEBHOOK_LISTEN | — | fully-declared |
| telemetry-ha-push.env | env | 2 | HA_LONG_LIVED_TOKEN,HA_TOKEN_FILE | — | fully-declared |
| tp-link-admin.env | env | 3 | TP_LINK_ADMIN_PASSWORD,TP_LINK_ADMIN_URL,TP_LINK_ADMIN_USER | — | fully-declared |
| tp-link-wifi.env | env | 2 | TP_LINK_SSID,TP_LINK_WIFI_PASSWORD | — | fully-declared |
| xiaomi-c100-token.env | env | 1 | XIAOMI_C100_TOKEN | — | fully-declared |
| xiaomi-miot.env | env | 3 | MIOT_PASSWORD,MIOT_SERVER,MIOT_USERNAME | — | fully-declared |
| yomi-api.env | env | 1 | POSTGRES_PASSWORD | — | fully-declared |
| yomi-process.env | env | 1 | GEMINI_API_KEY | — | fully-declared |

## Fleet summary

- Slots audited: 241 across 7 hosts (kk-mac has no secrets_slots; idc01 retired).
- Verdicts (post-fix): {'raw-vault': 74, 'fully-declared (fixed this audit)': 1, 'fully-declared': 166}
- At audit time the ONLY non-clean slot was con01 `chaba-paid.env` (partial, `GEMINI_BASE_URL` undeclared);
  fixed in this dispatch — see below. Every other slot was already fully declared or raw-vault.
- Mode drift: none — every existing slot file is mode 0600.
- Missing files: none — every declared slot exists on its host.
- `declared_not_live` (converge would ADD keys): zero fleet-wide — live key sets are an exact
  1:1 match with declared vars on every env slot. secrets_apply would be a content no-op everywhere
  (modulo ordering/comments), i.e. the fleet is already fully converge-safe.


## Gaps found & fixed

1. **con01 `chaba-paid.env`** — live file carried `GEMINI_BASE_URL` (non-secret URL,
   `http://100.102.134.91:4000` = idc03 litellm, same value as the host's `litellm-chaba.env`) which was
   not declared anywhere. Added to `ansible/inventory/host_vars/con01/secrets-config.yml`.
   Before the fix this was the ONLY partial slot fleet-wide; a `secrets-converge -e secrets_apply=true
   --limit con01` would have dropped the key.

2. **Card premise stale** — the verified tony-omen `ada-dev.env` case (~30 live keys vs ~9 declared)
   was resolved before this audit ran: commit 9730db0f734 (2026-11) vaulted tony-omen's active secrets
   and 73e7ee77719 (2026-12-03, SEC-1658) split non-secret vars into secrets-config.yml. Live file now
   has 32 keys, ALL declared (7 config + 25 vault). `ADA_JEV_URL` repoint is vaulted.


## Hand-managed / intentionally-unmanaged

None remaining. Every env-format slot is fully declared; every raw slot is vault-backed.
Files under `~/.config/secrets/` that are NOT declared secrets_slots (e.g. subdirectory trees such as
`tony-ha/`, per card secrets-subdir-env-vault-gap) are outside this audit's scope — they are not
converge targets and cannot be truncated by secrets_apply.


## Verification

- Re-run: `bash` the key-name probe per host (`grep -oE '^[A-Za-z_][A-Za-z0-9_]*='`) and diff against
  `secrets_config`+`secrets_vault` var names; or run `secrets-converge.yml --check --diff --limit <host>`
  on the tony-dell controller — audit mode prints per-slot vault_backed/config_backed metadata.
- secrets_apply was NOT run (card scope: audit + declaration only).
