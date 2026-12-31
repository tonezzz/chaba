#!/usr/bin/env python3
"""Single-writer checkout audit -> deduped board-api /inbox alert.

Runs scripts/check-single-writer.sh (warn-only lint over local
~/CascadeProjects/chaba* checkouts: focus-inbox writes outside the
served checkout, >N-commit divergence, unarmed hooks, untracked
docs/ssot artifacts) and files one deduped /inbox entry when it has
findings. Card checkout-untracked-artifact-hygiene part 3 — the lint
existed since PR #560 but nothing ran it periodically.

Env:
  CHABA_CHECKOUTS   checkout dirs (default ~/CascadeProjects/chaba*)
  CHABA_SERVED_CHECKOUT  served checkout path override
  BOARD_API         default https://idc03.taila0626a.ts.net:10000
  SWA_NO_ALERT=1    skip the inbox post
  SWA_REPEAT_S      dedup window (default 86400)
State: ~/.local/state/single-writer-audit.json {last_alert}
"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
CHECK = REPO / "scripts/check-single-writer.sh"
STATE = Path(os.environ.get(
    "SWA_STATE", HOME / ".local/state/single-writer-audit.json"))
REPEAT_S = float(os.environ.get("SWA_REPEAT_S", "86400"))
API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")


def main() -> int:
    if not CHECK.is_file():
        print(f"check-single-writer.sh not found at {CHECK}", file=sys.stderr)
        return 1
    env = dict(os.environ)
    r = subprocess.run(
        ["bash", str(CHECK), "--quiet"],
        capture_output=True, text=True, timeout=120, env=env)
    out = (r.stdout + r.stderr).strip()
    if not out:
        print("single-writer audit: clean")
        return 0
    print(out)
    if os.environ.get("SWA_NO_ALERT") == "1":
        return 0
    try:
        last = json.loads(STATE.read_text()).get("last_alert", 0)
    except Exception:
        last = 0
    if time.time() - last < REPEAT_S:
        print("alert muted: single-writer audit alert suppressed (<24h)")
        return 0
    body = {
        "text": "single-writer-audit: checkout drift findings\n" + out,
        "label": "single-writer: checkout drift",
        "priority": "medium",
        "tags": ["ops", "git", "single-writer", "audit"],
        "owner": "tony",
        "session": "single-writer-audit",
    }
    try:
        req = urllib.request.Request(
            API + "/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as res:
            if res.status == 200:
                STATE.parent.mkdir(parents=True, exist_ok=True)
                STATE.write_text(json.dumps({"last_alert": time.time()}))
                print("alert filed: single-writer-audit inbox alert posted")
            else:
                print(f"single-writer-audit: inbox post HTTP {res.status}",
                      file=sys.stderr)
    except Exception as e:
        print(f"single-writer-audit: inbox post failed: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
