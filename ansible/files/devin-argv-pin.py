#!/usr/bin/env python3
"""Idempotently enable software rendering in Devin Desktop's argv.json.

Path is derived from product.json dataFolderName ('.devin'), NOT the
user-data dir (~/.config/Devin). Preserves all other keys/comments and
makes a timestamped backup when it changes.

Modes (ansible.builtin.script has no native check mode — the playbook
passes the flag derived from ansible_check_mode):
  --apply   write the pin (default; CHANGED / OK)
  --check   read-only plan: WOULD-CHANGE / IN-SYNC, never writes and
            never creates ~/.devin/
"""
import argparse
import os
import re
import shutil
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--apply", action="store_true",
                  help="write the pin (default)")
mode.add_argument("--check", action="store_true",
                  help="read-only: report drift, write nothing")
args = parser.parse_args()

path = os.path.expanduser("~/.devin/argv.json")
exists = os.path.exists(path)
original = open(path, encoding="utf-8").read() if exists else ""

uncommented = re.compile(
    r'(?m)^([ \t]*)//[ \t]*"disable-hardware-acceleration"[ \t]*:'
    r'[ \t]*true[ \t]*,?[ \t]*$')
valued = re.compile(
    r'(?m)^([ \t]*)"disable-hardware-acceleration"[ \t]*:'
    r'[ \t]*[^\n,}]+')


def compute_updated(text):
    """Return the pinned content, or None when no closing brace exists."""
    if not text.strip():
        return '{\n\t"disable-hardware-acceleration": true\n}\n'
    if uncommented.search(text):
        return uncommented.sub(
            r'\1"disable-hardware-acceleration": true,', text)
    if valued.search(text):
        return valued.sub(r'\1"disable-hardware-acceleration": true', text)
    idx = text.rfind('}')
    if idx < 0:
        return None
    # Append before the last '}'. The new last entry must not carry a
    # trailing comma, and needs a leading ',' only when the previous
    # significant line is a real entry (not '{' and not already ',').
    # Trailing // comment lines are skipped so the comma never lands
    # inside a comment.
    lines = text[:idx].splitlines(keepends=True)
    insert_at = len(lines)
    need_comma = False
    for n in range(len(lines) - 1, -1, -1):
        s = lines[n].strip()
        if not s or s.startswith('//'):
            continue
        insert_at = n + 1
        need_comma = s != '{' and not s.endswith(',')
        break
    if need_comma:
        prev = lines[insert_at - 1]
        lines[insert_at - 1] = (
            prev.rstrip('\n').rstrip() + ',\n'
            if prev.endswith('\n') else prev.rstrip() + ',\n')
    entry = '\t"disable-hardware-acceleration": true\n'
    return ''.join(lines[:insert_at]) + entry + ''.join(lines[insert_at:]) + text[idx:]


updated = compute_updated(original)
if updated is None:
    print("ERROR: no closing brace in argv.json", file=sys.stderr)
    sys.exit(2)

changed = updated != original

if args.check:
    print("WOULD-CHANGE" if changed else "IN-SYNC")
    sys.exit(0)

if not changed:
    print("OK")
    sys.exit(0)

os.makedirs(os.path.dirname(path), exist_ok=True)
if exists:
    shutil.copy2(path, path + ".bak." + time.strftime("%Y%m%dT%H%M%S"))
with open(path, "w", encoding="utf-8") as fh:
    fh.write(updated)
print("CHANGED")
