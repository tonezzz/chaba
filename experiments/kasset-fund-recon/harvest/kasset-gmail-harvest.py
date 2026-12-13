#!/usr/bin/env python3
"""kasset-gmail-harvest — pull KAsset trade emails from Gmail (2011-2012
era that Hotmail doesn't cover) and parse with the kasset-harvest parsers.

Reads  : ~/bank-harvest/gmail-bank.jsonl  (gmail-index.py metadata scan)
Writes : ~/bank-harvest/kasset_trades_gmail.jsonl

Dispatch by subject:
  "Confirming investment unit transactions" -> cyber confirm parsers
  "ตอบรับคำสั่ง..." / "ยกเลิกคำสั่ง..."       -> parse_thai_ack (order level)
"""
import base64
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import os

HERE = Path(os.environ.get(
    "BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
INDEX = HERE / "gmail-bank.jsonl"
OUT = HERE / "kasset_trades_gmail.jsonl"
# parser module: prefer the repo sibling, fall back to deployed copy
_SELF_DIR = Path(__file__).resolve().parent
KH_PATH = (_SELF_DIR / "kasset-harvest.py"
           if (_SELF_DIR / "kasset-harvest.py").exists()
           else HERE / "kasset-harvest.py")


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gi = load_mod("gmail_index", HERE / "gmail-index.py")
kh = load_mod("kasset_harvest", KH_PATH)


def body_text(mid):
    """Fetch full message, return decoded text/plain (or stripped html)."""
    m = gi.api(f"messages/{mid}", {"format": "full"})
    plain, html = None, None

    def walk(p):
        nonlocal plain, html
        data = (p.get("body") or {}).get("data")
        if data:
            txt = base64.urlsafe_b64decode(data + "==").decode(
                "utf-8", "replace")
            mt = p.get("mimeType")
            if mt == "text/plain" and plain is None:
                plain = txt
            elif mt == "text/html" and html is None:
                html = txt
        for x in p.get("parts", []) or []:
            walk(x)

    walk(m.get("payload", {}))
    if plain:
        return plain
    if html:
        t = re.sub(r"<[^>]+>", " ", html)
        return re.sub(r"\s+", " ", t)
    # single-part body
    data = (m.get("payload", {}).get("body") or {}).get("data")
    if data:
        return base64.urlsafe_b64decode(data + "==").decode(
            "utf-8", "replace")
    return ""


def iso_date(rfc):
    try:
        return parsedate_to_datetime(rfc).astimezone(
            timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return None


def is_trade(subject):
    s = subject or ""
    return ("Confirming investment unit" in s
            or s.startswith("ตอบรับคำสั่ง")
            or s.startswith("ยกเลิกคำสั่ง"))


def main():
    rows = []
    for line in open(INDEX):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        fr = r.get("from") or ""
        if "kasikornasset" not in fr or not is_trade(r.get("subject") or ""):
            continue
        rows.append(r)
    # dedup by gmail id
    seen, msgs = set(), []
    for r in rows:
        if r["id"] not in seen:
            seen.add(r["id"])
            msgs.append(r)
    msgs.sort(key=lambda r: r.get("date") or "")
    print(f"trade candidates: {len(msgs)}")
    if not msgs and OUT.exists() and OUT.stat().st_size > 0:
        print(f"ABORT: 0 candidates but {OUT} has data — "
              f"gmail index {INDEX} missing/stale; refusing to "
              "overwrite.", file=sys.stderr)
        sys.exit(2)

    recs, failures = [], []
    for i, m in enumerate(msgs):
        subj = m.get("subject") or ""
        mid = m["id"]
        try:
            text = body_text(mid)
        except SystemExit as e:
            failures.append((subj[:60], f"fetch: {str(e)[:80]}"))
            continue
        except Exception as e:
            failures.append((subj[:60], f"fetch: {e}"))
            continue
        parsed = []
        if "Confirming investment unit" in subj:
            parsed = (kh.parse_cyber_confirm(text)
                      or kh.parse_en_old(text)
                      or kh.parse_th_rows(text, "k-cyber-invest"))
        elif subj.startswith(("ตอบรับคำสั่ง", "ยกเลิกคำสั่ง")):
            parsed = kh.parse_thai_ack(text, subj)
        for r in parsed:
            if r.get("fund"):
                f = r["fund"]
                for tail in (" K-Cyber Invest", " K PLUS", " KBANK",
                             " Internet", " Mobile Banking"):
                    if f.endswith(tail):
                        f = f[: -len(tail)]
                r["fund"] = f.strip() or r["fund"]
            r.update({"src": "gmail", "src_subject": subj,
                      "src_date": m.get("date"), "src_id": mid})
        if not parsed:
            failures.append((f"{m.get('date','')[:16]} {subj}",
                             "no rows parsed"))
        recs.extend(parsed)
        if (i + 1) % 20 == 0:
            print(f"  {i+1}/{len(msgs)}...")

    # multiset merge with existing OUT — stale index must never drop
    # rows, and repeated identical rows within one email are preserved
    key = lambda r: (r.get("src_id"), r.get("date"), r.get("fund"),
                     r.get("type"), r.get("units"), r.get("nav"),
                     r.get("amount"))
    pools = {}
    if OUT.exists():
        for line in OUT.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            pools.setdefault(key(r), []).append(r)
    new_by_key = {}
    for r in recs:
        new_by_key.setdefault(key(r), []).append(r)
    merged = []
    for k, olds in pools.items():
        take = olds[:]
        extra = new_by_key.get(k, [])
        if len(extra) > len(take):
            take = extra
        merged.extend(take)
    for k, rs in new_by_key.items():
        if k not in pools:
            merged.extend(rs)
    merged.sort(key=lambda r: (r.get("date") or "",
                               r.get("fund") or ""))
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False)
                             for r in merged) + "\n")
    print(f"\nwrote {len(merged)} records ({len(recs)} new) -> {OUT}")
    print(f"unparsed/failed: {len(failures)}")
    for s, why in failures[:30]:
        print(f"  FAIL {s[:70]} :: {why}")


if __name__ == "__main__":
    main()
