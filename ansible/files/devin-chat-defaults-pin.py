#!/usr/bin/env python3
"""Idempotently pin chat.defaultConfiguration in Devin Desktop settings.json.

Ensures ~/.config/Devin/User/settings.json -> chat.defaultConfiguration holds
the desired session defaults so every new Devin agent session starts in the
same mode instead of whatever the picker last remembered.

Schema (verified against the installed app's configuration registry
2026-12-31, sessions.desktop.main.js):

  "chat.defaultConfiguration": {
    "mode":      enum ["interactive", "plan", "autopilot"]   (default interactive)
    "approvals": enum ["manual", "assisted", "allowAll"]    (default manual)
  }

"interactive" is the Agent mode; "allowAll" approvals is the Bypass
Permissions behaviour the fleet already runs (tony-dell sessions.db:
479 bypass vs 25 accept-edits vs 5 ask as of 2026-12-31).

Modes (ansible.builtin.script has no native check mode — the playbook
passes the flag derived from ansible_check_mode):
  --apply   write the pin (default; CHANGED / OK)
  --check   read-only plan: WOULD-CHANGE / IN-SYNC, never writes

Usage: devin-chat-defaults-pin.py [--check|--apply]
       [--mode interactive|plan|autopilot]
       [--approvals manual|assisted|allowAll] [--settings PATH]

JSON is rewritten with indent=2 (VS Code's own format); a timestamped
backup is made on change. Other chat.* keys and every other setting are
preserved.
"""
import argparse
import json
import os
import shutil
import sys
import time

MODES = ("interactive", "plan", "autopilot")
APPROVALS = ("manual", "assisted", "allowAll")

parser = argparse.ArgumentParser(description=__doc__)
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--apply", action="store_true", help="write the pin (default)")
mode.add_argument("--check", action="store_true",
                  help="read-only: report drift, write nothing")
parser.add_argument("--mode", default="interactive", choices=MODES,
                    help="session mode to pin (default: interactive)")
parser.add_argument("--approvals", default="allowAll", choices=APPROVALS,
                    help="approvals level to pin (default: allowAll)")
parser.add_argument("--settings",
                    default=os.path.expanduser("~/.config/Devin/User/settings.json"),
                    help="settings.json path")
args = parser.parse_args()


def load():
    if not os.path.exists(args.settings):
        return None
    with open(args.settings, encoding="utf-8") as fh:
        return json.load(fh)


def desired(data):
    """Return (new_data, changed_bool, notes)."""
    if not isinstance(data, dict):
        return data, False, ["settings.json is not a JSON object — skipped"]
    chat = data.setdefault("chat", {})
    if not isinstance(chat, dict):
        return data, False, ["chat is not an object — skipped"]
    cur = chat.get("defaultConfiguration")
    if cur is not None and not isinstance(cur, dict):
        return data, False, ["chat.defaultConfiguration is not an object — skipped"]
    merged = dict(cur or {})

    changed = False
    notes = []
    for key, want in (("mode", args.mode), ("approvals", args.approvals)):
        have = merged.get(key)
        if have == want:
            notes.append(f"{key}={have} in-sync")
            continue
        merged[key] = want
        changed = True
        notes.append(f"{key} {have!r} -> {want!r}")
    if changed:
        chat["defaultConfiguration"] = merged
    return data, changed, notes


def main():
    data = load()
    if data is None:
        print(f"MISSING {args.settings}")
        return 2
    new_data, changed, notes = desired(data)
    for n in notes:
        print("NOTE", n)

    if args.check:
        print("WOULD-CHANGE" if changed else "IN-SYNC")
        return 0

    if not changed:
        print("OK in-sync")
        return 0

    backup = f"{args.settings}.{time.strftime('%Y%m%d-%H%M%S')}.bak"
    shutil.copy2(args.settings, backup)
    tmp = args.settings + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(new_data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, args.settings)
    print(f"CHANGED backup={backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
