#!/usr/bin/env python3
"""tierc-mail — tier-C mail noise digest (OPS-2680 Phase B consumer).

Card digest-engine-multi-source tenant 2. Steady-state counterpart of
the Phase-C backlog trash (gmail-tierc-digest-trash.py, executed
2026-12-22): NEW mail matching ssot.apps.mail-triage.yml tier-C rules
keeps arriving after the backlog purge — this source digests it into
cadence rollups instead of letting it pile up silently.

Pipeline (prepare, once per engine run):
  1. load triage rules via scripts/ops/gmail-mail-triage.py
     (classify() — first-match-wins, same semantics as the SSOT)
  2. Gmail query: in:anywhere newer_than:<WINDOW_D>d {from:<token>...}
     where tokens = every sender-substring + domain on tier-C rules
     (over-match is fine — classify() post-filters precisely)
  3. metadata-fetch candidates (4-thread, paced), keep tier==C only,
     skip messages already carrying a Digest/TierC* marker label
  4. new records -> state["pending"] + per-day buckets (groups +
     senders) for rollups

Cadence gates: day due only when pending non-empty; week/month/year on
the engine's calendar gates reading the persisted buckets.

Lifecycle (after_run, on completed day digest): pending ids get the
Digest/TierC marker label, then — ONLY when TIERC_TRASH=1 — move to
Trash. Default is mark-only: the rules file is still status
proposed-v1, so bulk trash of new arrivals waits for Tony's call
(card digest-engine-multi-source comms). Marked mail is skipped by
the label check forever; unmarked pending retries next run.

State: ~/.local/state/digest-engine/tierc-mail/state.json
Env: TIERC_WINDOW_D (9), TIERC_INGEST_CAP (3000), TIERC_MAX_SENDERS,
     TIERC_TRASH (0), TIERC_RULES (path override), DIGEST_ENGINE_TO.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

NAME = "tierc-mail"
TITLE = "Tier-C mail noise"
CADENCES = ("day", "week", "month", "year")
CHANNELS = ("email", "tg")
OFF_FILES = [Path.home() / ".config/gmail-tierc-digest.off"]

HERE = Path(__file__).resolve()
OPS = HERE.parent.parent
REPO = HERE.parents[3]
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
TRIAGE_PY = OPS / "gmail-mail-triage.py"
RULES = Path(os.environ.get(
    "TIERC_RULES",
    REPO / "docs/ssot/apps/ssot.apps.mail-triage.yml"))
WINDOW_D = float(os.environ.get("TIERC_WINDOW_D", "9"))
INGEST_CAP = int(os.environ.get("TIERC_INGEST_CAP", "3000"))
MAX_DAILY_DAYS = 400
MAX_SENDER_KEYS = 300
MAX_SAMPLE = 8
CHUNK = 500
TRASH = os.environ.get("TIERC_TRASH", "0") == "1"
MARK_LABEL = "Digest/TierC"

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

_spec2 = importlib.util.spec_from_file_location("gmail_mail_triage",
                                                TRIAGE_PY)
triage = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(triage)


def _tokens(defaults, rules):
    """Gmail from: query tokens from tier-C rules — sender substrings +
    domains, deduped, capped."""
    toks = []
    seen = set()
    for r in rules:
        if r.get("tier") != "C":
            continue
        for t in (r.get("sender") or []) + (r.get("domain") or []):
            t = str(t).strip().lower()
            if len(t) < 3 or t in seen:
                continue
            seen.add(t)
            toks.append(t)
    return toks[:80]


def _query(tokens):
    ors = " ".join(f"from:{t}" for t in tokens)
    return f"in:anywhere newer_than:{int(WINDOW_D)}d {{{ors}}}"


def _parse_dt(hdr):
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(hdr or "")
        if dt is not None:
            return dt.astimezone()
    except Exception:
        pass
    return datetime.now().astimezone()


def _headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def _label_names():
    """{labelId: name} — message.labelIds are IDs, not names, so the
    Digest/ marker check needs the map (one GET per run)."""
    try:
        return {l["id"]: l["name"]
                for l in gmail.api("GET", "labels").get("labels", [])}
    except SystemExit as e:
        print(f"tierc-mail: label list failed: {e}", file=sys.stderr)
        return {}


def prepare(now: datetime, state: dict, dry_run: bool) -> None:
    """Scan the tier-C window once per run; append new records to
    pending + daily buckets."""
    defaults, rules = triage.load_rules(RULES)
    tokens = _tokens(defaults, rules)
    if not tokens:
        state["_scan_error"] = "no tier-C tokens in rules file"
        print("tierc-mail: no tier-C tokens in rules file",
              file=sys.stderr)
        return
    q = _query(tokens)
    try:
        stubs = gmail.api_list("messages", {"q": q},
                               max_items=INGEST_CAP)
    except SystemExit as e:
        state["_scan_error"] = f"gmail list failed: {e}"
        print(f"tierc-mail: gmail list failed: {e}", file=sys.stderr)
        return
    state.pop("_scan_error", None)
    label_names = _label_names()
    pend = state.setdefault("pending", [])
    known = {p.get("id") for p in pend}

    def one(s):
        mid = s.get("id")
        if not mid or mid in known:
            return None
        try:
            m = gmail.api("GET", f"messages/{mid}", {
                "format": "metadata",
                "metadataHeaders": ["From", "Subject", "Date"]})
        except SystemExit:
            return None
        time.sleep(0.05)
        return m

    records = []
    todo = [s for s in stubs if s.get("id") not in known]
    with ThreadPoolExecutor(max_workers=4) as ex:
        for m in ex.map(one, todo):
            if not m:
                continue
            labs = [label_names.get(str(l), str(l))
                    for l in (m.get("labelIds") or [])]
            if _marked(labs):
                continue
            hdrs = _headers_of(m)
            frm = hdrs.get("from", "")
            cls = triage.classify(frm, defaults, rules)
            if cls.get("tier") != "C":
                continue
            records.append({
                "id": m.get("id"),
                "dt": _parse_dt(hdrs.get("date", "")),
                "from": frm[:120],
                "subject": (hdrs.get("subject") or "")[:160],
                "group": cls.get("group") or "other",
                "topic": cls.get("topic") or "",
                "rule": cls.get("rule_id") or "?"})

    daily = state.setdefault("daily", {})
    added = 0
    for rec in records:
        pend.append({
            "id": rec["id"], "dt": rec["dt"].isoformat(),
            "from": rec["from"], "subject": rec["subject"],
            "group": rec["group"], "topic": rec["topic"]})
        # real calendar date — each message is processed exactly once
        # (pending dedup + marker-label skip), so date buckets are
        # append-only and rollups can window them directly
        d = rec["dt"].astimezone().date().isoformat()
        bucket = daily.setdefault(d, {"n": 0, "groups": {},
                                       "senders": {}})
        bucket["n"] += 1
        bucket["groups"][rec["group"]] = \
            bucket["groups"].get(rec["group"], 0) + 1
        bucket["senders"][rec["from"]] = \
            bucket["senders"].get(rec["from"], 0) + 1
        added += 1
    if len(daily) > MAX_DAILY_DAYS:
        for k in sorted(daily)[:-MAX_DAILY_DAYS]:
            daily.pop(k, None)
    state["_scan"] = {"candidates": len(stubs), "tierc": len(records),
                      "added": added}
    print(f"tierc-mail: {len(stubs)} candidates -> {len(records)} "
          f"tier-C ({added} new), pending {len(pend)}")


def due(cadence: str, now: datetime, state: dict) -> bool:
    if cadence == "day":
        return bool(state.get("pending"))
    last = (state.get("last_sent") or {}).get(cadence)
    today = now.date()
    catch = {"week": 7, "month": 40, "year": 400}[cadence]
    lag = (today - date.fromisoformat(last)).days if last else None
    if cadence == "week":
        return now.weekday() == 6 or lag is None or lag >= catch
    if cadence == "month":
        return now.day == 1 or lag is None or lag >= catch
    if cadence == "year":
        return (now.month == 1 and now.day == 1) or lag is None \
            or lag >= catch
    return False


def _merge_buckets(state: dict, days: int, now: datetime):
    cutoff = (now.date() - timedelta(days=days - 1)).isoformat()
    agg = {"n": 0, "groups": defaultdict(int), "senders": defaultdict(int)}
    for d, b in (state.get("daily") or {}).items():
        if d >= cutoff:
            agg["n"] += b.get("n", 0)
            for g, n in (b.get("groups") or {}).items():
                agg["groups"][g] += n
            for s, n in (b.get("senders") or {}).items():
                agg["senders"][s] += n
    return agg


def collect(cadence: str, now: datetime, state: dict, dry_run: bool):
    scan = state.get("_scan") or {}
    if cadence == "day":
        pend = state.get("pending") or []
        if not pend:
            return {"empty": True, "note": "no pending tier-C mail"}
        groups = defaultdict(int)
        senders = defaultdict(int)
        for p in pend:
            groups[p.get("group") or "other"] += 1
            senders[p.get("from") or "?"] += 1
        dates = sorted(p.get("dt", "")[:10] for p in pend)
        title = (f"Tier-C mail {now.date().isoformat()}: "
                 f"{len(pend)} msgs")
        lines = [title,
                 f"window {dates[0] if dates else '?'} → "
                 f"{dates[-1] if dates else '?'} · scan saw "
                 f"{scan.get('candidates', '?')} candidates"]
        if groups:
            lines.append("Groups: " + " · ".join(
                f"{g} {n}" for g, n in
                sorted(groups.items(), key=lambda kv: -kv[1])))
        top = sorted(senders.items(), key=lambda kv: -kv[1])[:10]
        lines.append("Top senders: " + " · ".join(
            f"{s[:48]} {n}" for s, n in top))
        lines.append("\nLatest:")
        for p in sorted(pend, key=lambda p: p.get("dt") or "",
                        reverse=True)[:MAX_SAMPLE]:
            lines.append(f"  {(p.get('dt') or '')[:10]} "
                         f"{p.get('from', '?')[:40]} — "
                         f"{(p.get('subject') or '')[:60]}")
        if len(pend) > MAX_SAMPLE:
            lines.append(f"  … +{len(pend) - MAX_SAMPLE} more")
        lines.append(f"\nMarked {MARK_LABEL} on delivery"
                     + (" · TIERC_TRASH=1 -> Trash after digest"
                        if TRASH else " · trash OFF (mark-only)"))
        return {"subject": title, "body": "\n".join(lines),
                "count": len(pend)}

    days = {"week": 7, "month": 30, "year": 365}[cadence]
    agg = _merge_buckets(state, days, now)
    if not agg["n"]:
        return {"empty": True, "note": f"no tier-C mail in {days}d"}
    span = (f"{(now.date() - timedelta(days=days - 1)).isoformat()} → "
            f"{now.date().isoformat()}")
    title = f"Tier-C mail — {cadence} rollup ({span}): {agg['n']} msgs"
    lines = [title,
             f"{agg['n']} tier-C messages · "
             f"{len(agg['senders'])} senders"]
    if agg["groups"]:
        lines.append("Groups: " + " · ".join(
            f"{g} {n}" for g, n in
            sorted(agg["groups"].items(), key=lambda kv: -kv[1])))
    top = sorted(agg["senders"].items(), key=lambda kv: -kv[1])[:12]
    lines.append("Top senders:")
    for s, n in top:
        lines.append(f"  {n:>4}  {s[:80]}")
    return {"subject": title, "body": "\n".join(lines),
            "count": agg["n"]}


def _marked(label_names):
    """Already digested? Delivered mail carries the Digest/TierC*
    marker label — skip it forever so it never re-enters pending."""
    return any(str(n).startswith(MARK_LABEL) for n in label_names)


def _ensure_label(name: str):
    labels = {l["name"]: l["id"]
              for l in gmail.api("GET", "labels").get("labels", [])}
    if name not in labels:
        r = gmail.api("POST", "labels", body={
            "name": name,
            "labelListVisibility": "labelShow",
            "messageListVisibility": "show"})
        labels[name] = r["id"]
    return labels[name]


def _batch(ids, add=None):
    """batchModify chunks; returns set of ids in successful chunks."""
    done = set()
    for i in range(0, len(ids), CHUNK):
        chunk = ids[i:i + CHUNK]
        try:
            body = {"ids": chunk, "addLabelIds": add or []}
            gmail.api("POST", "messages/batchModify", body=body)
            done.update(chunk)
        except SystemExit as e:
            print(f"tierc-mail: batchModify failed: {e}",
                  file=sys.stderr)
        time.sleep(0.4)
    return done


def after_run(now: datetime, state: dict, completed: dict,
              dry_run: bool) -> None:
    state.pop("_scan", None)
    if dry_run or "day" not in completed:
        return
    pend = state.get("pending") or []
    if not pend:
        return
    ids = [p["id"] for p in pend if p.get("id")]
    try:
        lid = _ensure_label(MARK_LABEL)
    except SystemExit as e:
        print(f"tierc-mail: marker label failed: {e}", file=sys.stderr)
        return
    marked = _batch(ids, add=[lid])
    trashed = set()
    if TRASH:
        trashed = _batch(sorted(marked), add=["TRASH"])
    done_ids = marked | trashed
    state["pending"] = [p for p in pend if p.get("id") not in done_ids]
    print(f"tierc-mail: marked {len(marked)}/{len(ids)} "
          f"({MARK_LABEL})" + (f", trashed {len(trashed)}" if TRASH
                               else " (trash off)"))
