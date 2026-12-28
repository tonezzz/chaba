#!/usr/bin/env python3
"""embed-verify-gated-post.py — precondition-gated re-measure of the
mddb-cms /v1/add verify bar.

Card mddb-embed-throughput-idc03-spec-gap's verify item ("sustained
/v1/add p95 < 5s over 24h, queue depth < 100, zero wedge-watchdog
restarts") is time-gated AND precondition-gated: Tony's 2026-12-25
answer on request verify-item-...-159ed7 ordered "OPS-3224 first —
lift hold, dispatch pool repair, then re-arm verify". Firing the
trailing-24h measurement while embed-pool-overflow-tier-redundancy-
repair is still open produces a foregone FAIL (queue-depth bursts
track embed-pool thin-outs, not the write path) and burns a dispatch
cycle per re-arm — the spec-gap chain already did ~11 of those.

Two carriers run this script on idc03 (same script, same gate):

  - declared job mddb-embed-verify-gated (ssot.jobs.yml, daily 10:00,
    persistent — survives user-manager restarts; the durable owner)
  - transient bootstrap (systemd-run --user --on-calendar, --collect)
    used until the declared unit is installed; while the persistent
    timer is active the script never re-arms a transient, so the
    handoff is automatic and there is never a double cadence.

At fire time:

  1. GET /card/<gate-card> on board-api. While the gate card is not
     column=done — or was last written < GATE_SETTLE_H hours ago (the
     trailing-24h window must sit fully post-repair) — re-arm the same
     transient timer for tomorrow 10:00 local and exit WITHOUT posting:
     no card spam, no dispatch burn.
  2. Once the gate is satisfied, hand off to verify-add-bar-post.py,
     which measures the trailing 24h, posts the [verify-bar] verdict to
     the spec-gap card, and re-queues it — except that a FAIL verdict
     skips the re-queue while the card has unresolved requests[]
     entries (a dispatch could only re-declare not-done on a
     human-blocked item; see verify-add-bar-post.py wake()).

Arm cap: GATE_MAX_ARMS daily re-arms (default 14, ~/.local/state/
mddb-embed-verify-gated/arms.json) — past the cap the script measures
anyway so a stalled gate surfaces as a verdict instead of a silent
hang. A gate-card fetch failure also measures (fail-open: the verdict
is the truth; gating only avoids foregone-FAIL burn).

Env overrides: BOARD_API, GATE_CARD, TARGET_CARD, GATE_SETTLE_H,
GATE_MAX_ARMS, VERIFY_ADD_BAR_POST, STATE_DIR, SYSTEMD_RUN.

Run on the mddb host (idc03). A copy under ~/.local/bin works — the
re-arm prefers the exec-checkout path
~/CascadeProjects/chaba/scripts/mddb/embed-verify-gated-post.py when
present so post-merge repo-sync makes the canonical copy self-healing.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_API = "http://127.0.0.1:8787"
GATE_CARD = "embed-pool-overflow-tier-redundancy-repair"  # OPS-3224
TARGET_CARD = "mddb-embed-throughput-idc03-spec-gap"
GATE_SETTLE_H = float(os.environ.get("GATE_SETTLE_H", "24"))
GATE_MAX_ARMS = int(os.environ.get("GATE_MAX_ARMS", "14"))
STATE_DIR = Path(os.environ.get(
    "STATE_DIR", "~/.local/state/mddb-embed-verify-gated")).expanduser()
EXEC_CHECKOUT = (Path.home() / "CascadeProjects" / "chaba" / "scripts"
                 / "mddb" / "embed-verify-gated-post.py")
UNIT_PREFIX = "mddb-embed-verify-24h"
FIRE_HOUR = 10  # local; matches the cadence the recheck dispatches used


def log(msg: str) -> None:
    print(f"embed-verify-gated: {msg}", file=sys.stderr)


def api_base() -> str:
    return os.environ.get("BOARD_API", DEFAULT_API).rstrip("/")


def fetch_card(card: str) -> dict | None:
    try:
        with urllib.request.urlopen(
                f"{api_base()}/card/{card}", timeout=15) as r:
            d = json.loads(r.read())
        c = d.get("card", d) if isinstance(d, dict) else {}
        return c if isinstance(c, dict) and c.get("id") else None
    except Exception as e:
        log(f"gate card fetch failed ({e}) — fail-open to measure")
        return None


def card_age_h(card: dict) -> float | None:
    """Hours since card.updated ('YYYY-MM-DD HH:MM' local). None when
    missing/unparseable — treated as settled (done-ness is the primary
    signal; the settle heuristic is best-effort)."""
    raw = str(card.get("updated") or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.strptime(raw[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return (datetime.now().astimezone().replace(tzinfo=None) - dt
            ).total_seconds() / 3600.0


def gate_verdict() -> tuple[bool, str]:
    """(proceed_to_measure, reason)."""
    card = fetch_card(os.environ.get("GATE_CARD", GATE_CARD))
    if card is None:
        return True, "gate card unreadable — fail-open"
    col = str(card.get("column") or "")
    if col != "done":
        return False, f"gate card {card.get('id')} column={col or '?'}"
    age = card_age_h(card)
    if age is not None and age < GATE_SETTLE_H:
        return False, (f"gate card done {age:.1f}h ago < "
                       f"{GATE_SETTLE_H}h settle — window would still "
                       "contain pre-repair hours")
    return True, (f"gate card {card.get('id')} done"
                  + (f" {age:.1f}h ago" if age is not None else ""))


def arm_count_path() -> Path:
    return STATE_DIR / "arms.json"


def arms_used() -> int:
    try:
        return int(json.loads(arm_count_path().read_text()).get("arms")
                   or 0)
    except Exception:
        return 0


def bump_arms() -> int:
    n = arms_used() + 1
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        arm_count_path().write_text(json.dumps(
            {"arms": n, "last": datetime.now().astimezone().isoformat()}))
    except OSError as e:
        log(f"arm counter write failed ({e}) — continuing")
    return n


def self_path() -> str:
    """Path the re-armed timer should execute: prefer the exec-checkout
    copy once repo-sync has delivered it (canonical, self-updating),
    else this file (the ~/.local/bin bootstrap copy)."""
    if EXEC_CHECKOUT.is_file():
        return str(EXEC_CHECKOUT)
    return str(Path(__file__).resolve())


PERSISTENT_UNIT = "mddb-embed-verify-gated.timer"  # ssot.jobs.yml job


def persistent_owns_cadence() -> bool:
    """True once the declared ssot.jobs.yml unit is active — it fires
    this same script daily, so a transient re-arm would double the
    cadence. Transient timers also die on user-manager restarts (the
    2026-12-25 19:19 user@1000 restart silently dropped the armed
    verify timer); the persistent unit is the durable owner."""
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet",
             PERSISTENT_UNIT], timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def rearm() -> bool:
    if persistent_owns_cadence():
        log("persistent mddb-embed-verify-gated.timer active — "
            "cadence handed off, no transient re-arm")
        return True
    nxt_dt = datetime.now().astimezone() + timedelta(days=1)
    nxt = nxt_dt.strftime(f"%Y-%m-%d {FIRE_HOUR:02d}:00:00")
    # Date-suffixed unit name: the firing timer is still loaded while its
    # service runs (--collect GCs it only after the service exits), so
    # re-arming under the SAME name fails 'unit already loaded'. A fresh
    # name per fire day collides only on a same-day double-fire, which
    # the stop below covers.
    unit = f"{UNIT_PREFIX}-{nxt_dt.strftime('%Y%m%d')}"
    subprocess.run(["systemctl", "--user", "stop", f"{unit}.timer"],
                   capture_output=True, timeout=15)
    cmd = [os.environ.get("SYSTEMD_RUN", "systemd-run"), "--user",
           f"--on-calendar={nxt}", f"--unit={unit}", "--collect",
           sys.executable, self_path()]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=30)
    except Exception as e:
        log(f"re-arm failed ({e}) — verify will NOT re-fire; "
            "re-arm manually or let the spec-gap card re-dispatch")
        return False
    if r.returncode != 0:
        log(f"re-arm rc={r.returncode}: {(r.stderr or r.stdout)[:300]}")
        return False
    log(f"gate still closed — re-armed {unit}.timer for {nxt} +07 "
        f"(self={self_path()})")
    return True


def target_done() -> bool:
    """Stop posting once the spec-gap card is closed — the daily job
    would otherwise leave a verdict comment every day forever."""
    card = fetch_card(os.environ.get("TARGET_CARD", TARGET_CARD))
    if card is None:
        return False
    done = str(card.get("column") or "") == "done"
    if done:
        log("target card already done — nothing to measure")
    return done


def measure_and_post() -> int:
    poster = os.environ.get(
        "VERIFY_ADD_BAR_POST",
        str(HERE / "verify-add-bar-post.py"))
    if not Path(poster).is_file():
        # ~/.local/bin bootstrap layout: sibling resolution like the
        # poster's own find_bar() — try exec checkout too.
        alt = (Path.home() / "CascadeProjects" / "chaba" / "scripts"
               / "mddb" / "verify-add-bar-post.py")
        poster = str(alt if alt.is_file() else poster)
    if not Path(poster).is_file():
        log(f"verify-add-bar-post.py not found ({poster}) — cannot "
            "measure; re-arm manually")
        return 1
    return subprocess.run(
        [sys.executable, poster,
         os.environ.get("TARGET_CARD", TARGET_CARD),
         "--since", "24 hours ago"]).returncode


def main() -> int:
    if target_done():
        return 0
    proceed, why = gate_verdict()
    if proceed:
        log(f"gate open: {why} — measuring trailing 24h")
        return measure_and_post()
    n = arms_used()
    if n >= GATE_MAX_ARMS:
        log(f"gate closed ({why}) but arm cap {GATE_MAX_ARMS} reached "
            "— measuring anyway so a stalled gate surfaces")
        return measure_and_post()
    bump_arms()
    log(f"gate closed: {why} (arm {n + 1}/{GATE_MAX_ARMS})")
    return 0 if rearm() else 1


if __name__ == "__main__":
    sys.exit(main())
