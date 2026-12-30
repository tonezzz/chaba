#!/usr/bin/env bash
# setup-tg-relay-chaba.sh — wire ada-tg-relay-chaba, the Telegram lane for
# household Chaba (:8008, ada-chaba.service on idc03).
#
# Run ON idc03 as user tony (or: ssh idc03 'bash -s' < this-file). Every
# format below was verified live 2026-12-30 against ada-tg-relay-kk/-mn,
# ada-chaba.service and ~/.config/secrets/ada-ha-chaba-keys.json.
#
# Prereq (Tony manual step — BotFather, one bot = one relay):
#   ~/.config/secrets/telegram-chaba-bot.env exists, mode 0600, containing
#   at least:  TELEGRAM_BOT_TOKEN=<botfather token>
#   (any other vars in the file are preserved; this script owns the
#   non-secret managed set listed in MANAGED_VARS below.)
#
# Usage:
#   setup-tg-relay-chaba.sh                 dry-run: checks + discovery + plan
#   TG_CALLERS="<tg_uid>:tg-tony,<tg_uid>:tg-kk" \
#   CHAT_ID=-100xxxxxxxxxx \
#   setup-tg-relay-chaba.sh --apply         execute the wiring
#
# TG_CALLERS maps Telegram user ids to caller key names; each name is
# minted into ada-ha-chaba-keys.json via :8008 /api/auth/keys (admin).
# Naming convention follows kk-ha/keys.json tg-* entries (tg-tony admin,
# tg-kk, tg-nhong — the same persons as the existing user-* LINE pool).
# CHAT_ID overrides discovery (needed when getUpdates is empty, e.g. the
# bot has no pending updates yet — post once in the group first).
#
# After --apply the script restarts ada-chaba.service so the backend picks
# up ADA_TG_SEND_URL (chat_send telegram posts lane-locally to :8915).
# Repo follow-ups are printed at the end — they are NOT done by this script.

set -euo pipefail

APPLY=0
[ "${1:-}" = "--apply" ] && APPLY=1

SECRETS="$HOME/.config/secrets"
STATE_DIR="$HOME/.local/state"
UNIT_DIR="$HOME/.config/systemd/user"
ENV_FILE="$SECRETS/telegram-chaba-bot.env"
BACKEND_ENV="$SECRETS/ada-chaba.env"
KEYS_FILE="$SECRETS/ada-ha-chaba-keys.json"
UNIT="$UNIT_DIR/ada-tg-relay-chaba.service"
LISTEN="127.0.0.1:8915"
SEND_URL="http://127.0.0.1:8915/send"
WS_URL="ws://127.0.0.1:8008/ws"
STATE_FILE="$STATE_DIR/ada-tg-relay-chaba.json"
WHISPER_URL="http://127.0.0.1:8914/v1/audio/transcriptions"  # ada-stt, same as kk/mn

# Vars this script owns — everything else in the env file is preserved.
MANAGED_VARS="TELEGRAM_MODE TELEGRAM_STATE_FILE TELEGRAM_ALLOWED_CHAT_IDS TELEGRAM_USER_CALLERS TG_PERSONA_NAME TG_SPEAKER_TAG TG_REPLY_TAG TG_VOICE_TRANSCRIBE TG_WHISPER_MODEL TG_WHISPER_URL TG_WEBHOOK_LISTEN TG_WEBHOOK_PATH ADA_WS_URL ADA_KEYS_FILE"

say()  { printf '%s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- preflight

[ -f "$ENV_FILE" ] || fail "$ENV_FILE missing — Tony drops the BotFather token first (runbook docs/ssot/jobs/ada/2026-12-29-chaba-tg-relay.yml)"
[ "$(stat -c %a "$ENV_FILE")" = "600" ] || say "WARN: $ENV_FILE mode $(stat -c %a "$ENV_FILE") — should be 600"
grep -q '^TELEGRAM_BOT_TOKEN=.' "$ENV_FILE" || fail "$ENV_FILE has no TELEGRAM_BOT_TOKEN=<value>"

systemctl --user is-active --quiet ada-chaba.service || fail "ada-chaba.service (:8008) not active"
curl -sf -o /dev/null "http://127.0.0.1:8008/api/auth/status" || fail ":8008 /api/auth/status not answering"

if ss -tln | grep -qE "(^| )${LISTEN#127.0.0.1:}:"; then
  fail "port ${LISTEN#127.0.0.1:} already bound — pick another and update LISTEN/SEND_URL"
fi

TOKEN="$(grep '^TELEGRAM_BOT_TOKEN=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '"'"'"' \r')"
API="https://api.telegram.org/bot${TOKEN}"

# bot identity sanity (never prints the token)
BOT_NAME="$(curl -sf "$API/getMe" | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["username"])' 2>/dev/null || true)"
[ -n "$BOT_NAME" ] || fail "getMe failed — bad token or no network"
say "bot: @$BOT_NAME"

# ------------------------------------------------------- chat/user discovery
# getUpdates without offset does NOT consume pending updates — the relay
# will see them once it starts polling.

DISCOVERY="$(mktemp)"
trap 'rm -f "$DISCOVERY" "$DISCOVERY.parsed"' EXIT
curl -sf "${API}/getUpdates?timeout=0&limit=100" > "$DISCOVERY" || fail "getUpdates failed"

python3 - "$DISCOVERY" <<'PY' > "$DISCOVERY.parsed"
import json, sys
d = json.load(open(sys.argv[1]))
chats, users = {}, {}
for u in d.get("result", []):
    m = u.get("message") or u.get("edited_message") or {}
    c = m.get("chat") or {}
    if c.get("type") in ("group", "supergroup"):
        chats[c["id"]] = c.get("title", "?")
    f = m.get("from") or {}
    if f.get("id"):
        users[f["id"]] = " ".join(x for x in (f.get("first_name"), f.get("last_name"), f.get("username")) if x) or "?"
print("CHATS=" + ",".join(str(i) for i in chats))
print("CHAT_TITLES=" + json.dumps(chats))
print("USERS=" + ",".join(f"{i}:{n}" for i, n in users.items()))
PY

CHAT_IDS="${CHAT_ID:-$(grep '^CHATS=' "$DISCOVERY.parsed" | cut -d= -f2)}"
DISCOVERED_USERS="$(grep '^USERS=' "$DISCOVERY.parsed" | cut -d= -f2-)"
say "discovered group chats: ${CHAT_IDS:-<none — post once in the group, or pass CHAT_ID=>}"
[ -n "$DISCOVERED_USERS" ] && say "discovered users: $DISCOVERED_USERS"

# caller mapping — explicit, never guessed
if [ -z "${TG_CALLERS:-}" ]; then
  say ""
  say "TG_CALLERS not set. Map each member's tg user id to a caller key"
  say "name (kk-ha precedent: tg-tony admin, tg-kk, tg-nhong):"
  say "  TG_CALLERS=\"<uid>:tg-tony,<uid>:tg-kk\" ./$(basename "$0") --apply"
fi

# ------------------------------------------------------------------- apply

if [ "$APPLY" != 1 ]; then
  say ""
  say "dry-run complete. Re-run with --apply and TG_CALLERS/CHAT_ID set to wire it."
  exit 0
fi

[ -n "$CHAT_IDS" ] || fail "no group chat_id — pass CHAT_ID= or post in the group and re-run"
[ -n "${TG_CALLERS:-}" ] || fail "TG_CALLERS required for --apply (uid:tg-name pairs)"

# 1) merge managed vars into telegram-chaba-bot.env (token + extras preserved)
python3 - "$ENV_FILE" "$MANAGED_VARS" <<PY
import re, sys
path, managed = sys.argv[1], set(sys.argv[2].split())
lines = open(path).read().splitlines()
keep = [l for l in lines if l.split("=", 1)[0].strip() not in managed and l.strip()]
new = {
  "TELEGRAM_MODE": "poll",
  "TELEGRAM_STATE_FILE": "$STATE_FILE",
  "TELEGRAM_ALLOWED_CHAT_IDS": "$CHAT_IDS",
  "TELEGRAM_USER_CALLERS": "$TG_CALLERS",
  "TG_PERSONA_NAME": "Chaba",
  "TG_SPEAKER_TAG": "chaba",
  "TG_REPLY_TAG": "[chaba-ha] Chaba",
  "TG_VOICE_TRANSCRIBE": "1",
  "TG_WHISPER_MODEL": "medium",
  "TG_WHISPER_URL": "$WHISPER_URL",
  "TG_WEBHOOK_LISTEN": "$LISTEN",
  "TG_WEBHOOK_PATH": "/webhook/tg-chaba",
  "ADA_WS_URL": "$WS_URL",
  "ADA_KEYS_FILE": "$KEYS_FILE",
}
with open(path, "w") as f:
    f.write("\n".join(keep + [f"{k}={v}" for k, v in new.items()]) + "\n")
PY
chmod 600 "$ENV_FILE"
say "env: merged managed vars into $ENV_FILE"

# 2) mint tg-* caller keys via the lane's own admin API (canonical issuer)
ADMIN_KEY="$(grep '^ADA_API_KEYS=' "$BACKEND_ENV" | head -1 | cut -d= -f2- | tr ',' '\n' | sed -n 's/^admin://p' | head -1)"
[ -n "$ADMIN_KEY" ] || fail "no admin: entry in ADA_API_KEYS ($BACKEND_ENV)"

python3 - "$BACKEND_ENV" "$KEYS_FILE" "$TG_CALLERS" "$ADMIN_KEY" <<'PY'
import json, sys, urllib.request
backend_env, keys_file, callers, admin = sys.argv[1:5]
base = "http://127.0.0.1:8008"
for pair in callers.split(","):
    uid, name = pair.split(":", 1)
    name = name.strip()
    store = json.load(open(keys_file))
    if name in store:
        print(f"key {name}: already in {keys_file}")
        continue
    req = urllib.request.Request(
        base + "/api/auth/keys",
        data=json.dumps({"name": name, "apps": ["voice", "chat"]}).encode(),
        headers={"Content-Type": "application/json", "X-Api-Key": admin},
        method="POST")
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        sys.exit(f"FAIL: /api/auth/keys {name}: {e}")
    store = json.load(open(keys_file))
    if name not in store:
        sys.exit(f"FAIL: {name} minted via API but absent from {keys_file}")
    print(f"key {name}: minted -> {keys_file}")
PY

# 3) unit file (clone ada-tg-relay-kk shape; chaba has no lane-store dir,
#    so it reads the flat ada-chaba.env + notebooklm-rest-api.env exactly
#    like ada-chaba.service itself)
cat > "$UNIT" <<EOF
[Unit]
Description=Ada Telegram two-way relay — chaba household lane (:8008)
After=network.target ada-chaba.service
[Service]
Type=simple
WorkingDirectory=%h/CascadeProjects/ada-voice
EnvironmentFile=%h/.config/secrets/ada-chaba.env
EnvironmentFile=%h/.config/secrets/notebooklm-rest-api.env
EnvironmentFile=%h/.config/secrets/telegram-chaba-bot.env
ExecStart=%h/CascadeProjects/ada-voice/.venv/bin/python -m backend.tg_relay
Restart=on-failure
RestartSec=10
[Install]
WantedBy=default.target
EOF

mkdir -p "$UNIT.d"
cat > "$UNIT.d/isolation.conf" <<'EOF'
# ha-ada-isolation Phase A pattern (same as ada-tg-relay-kk.service.d)
[Service]
MemoryMax=2G
CPUQuota=150%
LogRateLimitIntervalSec=30s
LogRateLimitBurst=1000
EOF
say "unit: wrote $UNIT (+ isolation.conf drop-in)"

# 4) ADA_TG_SEND_URL in the lane backend env — without it chat_send posts
#    to the ada default :8911 (silent cross-lane miss; OPS-0744)
python3 - "$BACKEND_ENV" "$SEND_URL" <<'PY'
import sys, re
path, url = sys.argv[1], sys.argv[2]
lines = open(path).read().splitlines()
out, done = [], False
for l in lines:
    if l.startswith("ADA_TG_SEND_URL="):
        out.append(f"ADA_TG_SEND_URL={url}")
        done = True
    else:
        out.append(l)
if not done:
    out.append(f"ADA_TG_SEND_URL={url}")
open(path, "w").write("\n".join(out) + "\n")
print(f"ADA_TG_SEND_URL={url} ensured in {path}")
PY
chmod 600 "$BACKEND_ENV"

# 5) enable + restart. ada-chaba.service restart is REQUIRED — env files are
#    read at process start (same as the kk/mn ADA_TG_SEND_URL rollout).
systemctl --user daemon-reload
systemctl --user enable --now ada-tg-relay-chaba.service
systemctl --user restart ada-chaba.service
sleep 3

# ------------------------------------------------------------------ verify

systemctl --user is-active --quiet ada-tg-relay-chaba.service || fail "ada-tg-relay-chaba not active — journalctl --user -u ada-tg-relay-chaba -n 30"
ss -tln | grep -q "127.0.0.1:8915" || say "WARN: :8915 not listening yet — check journal"
systemctl --user is-active --quiet ada-chaba.service || fail "ada-chaba.service failed to come back after restart"

say ""
say "wired: ada-tg-relay-chaba -> $WS_URL (listen $LISTEN, send $SEND_URL)"
say "consumer test: member posts in the TG group -> Chaba :8008 answers;"
say "  outbound check: curl -X POST $SEND_URL -H 'content-type: application/json' -d '{\"text\":\"[chaba] relay check\"}'"
say ""
say "REPO FOLLOW-UPS (not done by this script):"
say "  - stacks/idc03/ada-tg-relay-chaba/stack.yml: status blocked-prereq -> deployed"
say "  - ansible/inventory/host_vars/idc03/vars.yml: + telegram-chaba-bot.env slot"
say "    (consumers: ada-tg-relay-chaba.service); ada-chaba.env +"
say "    notebooklm-rest-api.env consumers += ada-tg-relay-chaba.service;"
say "    secrets-config.yml: telegram-chaba-bot.env non-secret vars"
say "  - docs/kb/msg-lane-standard.md: chaba row state pending -> live"
say "  - docs/kb/ada-persona-map.md Telegram row + runbook status -> deployed"
