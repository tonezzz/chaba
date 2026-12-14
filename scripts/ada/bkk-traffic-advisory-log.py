#!/usr/bin/env python3
"""Log/notify the BMA Bangkok traffic advisory (OPS-1738 / card 18-d14b3a).

One-shot/manual helper: records the transit warning to a local JSONL log so
the advisory is durable on the host, and optionally sends a Telegram message
when TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID are available in the environment.

Designed for mn01 (chaba repo). No external fetch: the advisory text is the
owner-captured warning from The Standard News (2026-12-04).

Usage:
  python3 scripts/ada/bkk-traffic-advisory-log.py          # log + print
  python3 scripts/ada/bkk-traffic-advisory-log.py --notify # also try Telegram
  python3 scripts/ada/bkk-traffic-advisory-log.py --state-dir /path
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ADVISORY = {
    "id": "bma-traffic-18-avoid-3-slow-2026-12-04",
    "source": "The Standard News (owner-captured)",
    "captured_at": "2026-12-04T15:52:00+07:00",
    "area": "Bangkok (BMA)",
    "summary_th": "กทม. แจ้งเตือนหลีกเลี่ยง 18 เส้นทาง และระวังขับช้า 3 เส้นทาง (วิภาวดี, พหลโยธิน, พระราม 2 ฯลฯ)",
    "summary_en": "BMA advisory: avoid 18 routes; drive slowly on 3 routes (incl. Vibhavadi, Phahonyothin, Rama 2).",
    "routes_avoid_count": 18,
    "routes_slow_count": 3,
    "routes_slow_examples": ["วิภาวดี (Vibhavadi)", "พหลโยธิน (Phahonyothin)", "พระราม 2 (Rama 2)"],
    "note": "Route-level detail was not included in the captured card; treat as advisory summary, not a full route list.",
}

DEFAULT_STATE = Path(os.path.expanduser("~/.local/state/bkk-traffic-advisory"))


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def format_message(advisory: dict) -> str:
    return (
        f"[BKK traffic advisory] {advisory['summary_en']}\n"
        f"TH: {advisory['summary_th']}\n"
        f"Source: {advisory['source']} | captured: {advisory['captured_at']}\n"
        f"Note: {advisory['note']}"
    )


def try_telegram(text: str) -> tuple[bool, str]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False, "TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID not set; skipped"
    body = json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "bkk-traffic-advisory/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            payload = json.loads(r.read() or b"{}")
        if payload.get("ok"):
            return True, f"telegram sent (message_id={payload.get('result', {}).get('message_id')})"
        return False, f"telegram response not ok: {payload}"
    except Exception as e:
        return False, f"telegram failed: {e}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--notify", action="store_true", help="also send Telegram if env is configured")
    ap.add_argument("--state-dir", default=str(DEFAULT_STATE), help="state/log directory")
    ap.add_argument("--dry-run", action="store_true", help="print only, do not write log")
    args = ap.parse_args()

    state_dir = Path(os.path.expanduser(args.state_dir))
    log_path = state_dir / "advisories.jsonl"
    msg = format_message(ADVISORY)
    row = {
        "logged_at": now_iso(),
        "host": os.uname().nodename,
        "advisory": ADVISORY,
        "message": msg,
    }

    print(msg)
    if args.dry_run:
        print(f"[dry-run] would append to {log_path}")
        return 0

    append_jsonl(log_path, row)
    print(f"logged: {log_path}")

    if args.notify:
        ok, detail = try_telegram(msg)
        print(detail)
        status_path = state_dir / "last-notify.json"
        status_path.write_text(json.dumps({"at": now_iso(), "ok": ok, "detail": detail}, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0 if ok or "skipped" in detail else 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
