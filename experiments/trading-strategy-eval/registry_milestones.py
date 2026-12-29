#!/usr/bin/env python3
"""registry-milestones — milestone-only TG events for the trading registry.

Card trading-program-tg-milestone-events (OPS-2759): the daily-brief
pulse gives the strategy registry standing on TG every day, but nothing
fires when it MATTERS — a holdout window closes, a candidate verdict
flips, or a book promotes/retires. This module is the small checker:
it diffs strategy-registry.json against the last-seen snapshot kept in
the trading-daily-loop state and emits milestone events; the caller
(daily_loop.py brief, or this file's CLI) posts at most ONE /publish
event per run through the publication.py noise policy — milestone
kind, never a heartbeat.

What counts as a milestone:
  - strategy signature change: any status / outcome / verdict leaf in
    the strategy's registry entry changed (verdict flips, promotes,
    retires — status transitions are a subset)
  - holdout window close: declared end date <= today, fired once per
    window (state.notified_holdouts)
  - holdout window change: a previously-seen window's start/end moved
    (re-freeze is a contract event — "extension requires re-freeze,
    not silent stretch")
  - strategy removed from the registry entirely

Holdout declarations are read from three shapes already in use:
  - per-strategy "holdout": {"start","end"}        (sector-mom12)
  - per-strategy "holdout_start"/"holdout_end"     (vi-quality-value)
  - top-level "holdouts": [{id,label,start,end,members}]  (family-
    shared windows, e.g. trendline-god-family 2026-12-19->2027-06-30)

State shape (stored under loop_state["registry_milestones"] or a JSON
file via --state):
  {"schema": "registry-milestones/v1", "initialized": bool,
   "strategies": {sid: [sig pairs]},
   "holdouts": {key: {"start","end"}},
   "notified_holdouts": [key, ...]}

First run seeds strategy signatures silently (no verdict-flip storm);
holdout closes still fire — a window that already ended before the
checker existed is exactly the news this exists for.

CLI (manual run / other hosts):
  registry_milestones.py [--registry PATH] [--state PATH]
                         [--today YYYY-MM-DD] [--publish]
  --publish posts the aggregated milestone to board-api /publish
  (KANBAN_PUBLISH_API / BOARD_API env, default idc03 tailnet).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REGISTRY = ROOT / "strategy-registry.json"
STATE_SCHEMA = "registry-milestones/v1"

# Leaf keys whose values form a strategy's milestone signature.
SIG_KEYS = ("status", "outcome", "verdict")

PUBLISH_API = (os.environ.get("KANBAN_PUBLISH_API")
               or os.environ.get("BOARD_API")
               or "https://idc03.taila0626a.ts.net:10000").rstrip("/")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_ict() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=7)
            ).date().isoformat()


# --- snapshot -----------------------------------------------------------------

def _sig(strategy: dict) -> list[str]:
    """Sorted 'key=value' leaf pairs for every status/outcome/verdict
    string anywhere in the strategy entry (nested verdicts count — a
    child verdict flip is still a verdict flip)."""
    pairs = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                p = f"{path}.{k}" if path else k
                if k in SIG_KEYS and isinstance(v, str):
                    pairs.append(f"{p}={v}")
                else:
                    walk(v, p)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk(strategy, "")
    return sorted(set(pairs))


def _strategy_sigs(registry: dict) -> dict[str, list[str]]:
    return {s["id"]: _sig(s) for s in registry.get("strategies") or []
            if s.get("id")}


def collect_holdouts(registry: dict) -> dict[str, dict]:
    """All declared holdout windows, keyed for change/close tracking."""
    out: dict[str, dict] = {}
    for s in registry.get("strategies") or []:
        sid = s.get("id")
        if not sid:
            continue
        h = s.get("holdout")
        if isinstance(h, dict):
            out[f"strategy:{sid}"] = {
                "label": sid, "start": h.get("start"),
                "end": h.get("end")}
        elif s.get("holdout_start") or s.get("holdout_end"):
            out[f"strategy:{sid}"] = {
                "label": sid, "start": s.get("holdout_start"),
                "end": s.get("holdout_end")}
    for h in registry.get("holdouts") or []:
        hid = h.get("id")
        if not hid:
            continue
        out[f"holdout:{hid}"] = {
            "label": h.get("label") or hid,
            "start": h.get("start"), "end": h.get("end"),
            "members": h.get("members") or h.get("strategies") or []}
    return out


def load_registry(path: Path = REGISTRY) -> dict:
    return json.loads(Path(path).read_text())


def new_state() -> dict:
    return {"schema": STATE_SCHEMA, "initialized": False,
            "strategies": {}, "holdouts": {}, "notified_holdouts": []}


# --- diff ---------------------------------------------------------------------

def diff(state: dict, registry: dict, today: str) -> tuple[list[dict], dict]:
    """Pure diff — returns (events, next_state). Never mutates `state`.

    Each event: {"kind", "key", "label", "detail", "at"}."""
    state = state or new_state()
    nxt = {
        "schema": STATE_SCHEMA,
        "initialized": True,
        "strategies": dict(state.get("strategies") or {}),
        "holdouts": dict(state.get("holdouts") or {}),
        "notified_holdouts": list(state.get("notified_holdouts") or []),
    }
    initialized = bool(state.get("initialized"))
    events: list[dict] = []

    sigs = _strategy_sigs(registry)
    prev_sigs = state.get("strategies") or {}
    for sid, sig in sigs.items():
        old = prev_sigs.get(sid)
        if old is None:
            nxt["strategies"][sid] = sig
            continue
        if old != sig:
            o, n = set(old), set(sig)
            added, removed = sorted(n - o), sorted(o - n)
            events.append({
                "kind": "verdict-change", "key": f"strategy:{sid}",
                "label": sid,
                "detail": "; ".join([f"+{p}" for p in added]
                                    + [f"-{p}" for p in removed]),
                "at": today})
            nxt["strategies"][sid] = sig
    if initialized:
        for sid in prev_sigs:
            if sid not in sigs:
                events.append({
                    "kind": "strategy-removed",
                    "key": f"strategy:{sid}", "label": sid,
                    "detail": "no longer present in "
                              "strategy-registry.json",
                    "at": today})

    holdouts = collect_holdouts(registry)
    prev_h = state.get("holdouts") or {}
    notified = set(nxt["notified_holdouts"])
    for key, h in holdouts.items():
        seen_before = key in prev_h
        old = prev_h.get(key) or {}
        window = (h.get("start"), h.get("end"))
        old_window = (old.get("start"), old.get("end"))
        nxt["holdouts"][key] = {"start": h.get("start"),
                                "end": h.get("end")}
        # window moved on a previously-seen declaration (re-freeze /
        # extension is a contract event)
        if seen_before and window != old_window:
            events.append({
                "kind": "holdout-change", "key": key,
                "label": h.get("label") or key,
                "detail": (f"window {old_window[0]}->{old_window[1]} "
                           f"became {window[0]}->{window[1]}"),
                "at": today})
        end = h.get("end")
        if end and end <= today and key not in notified:
            members = h.get("members") or []
            mem = f" ({', '.join(members)})" if members else ""
            events.append({
                "kind": "holdout-close", "key": key,
                "label": h.get("label") or key,
                "detail": (f"holdout window {h.get('start')} -> {end} "
                           f"closed{mem}"),
                "at": today})
            nxt["notified_holdouts"].append(key)
            notified.add(key)
    return events, nxt


# --- publish ------------------------------------------------------------------

def summarize(events: list[dict]) -> tuple[str, str]:
    """(title, body) for the single aggregated /publish milestone."""
    n_close = sum(1 for e in events if e["kind"] == "holdout-close")
    n_change = sum(1 for e in events if e["kind"] == "holdout-change")
    n_verdict = sum(1 for e in events if e["kind"] == "verdict-change")
    n_removed = sum(1 for e in events if e["kind"] == "strategy-removed")
    bits = []
    if n_close:
        bits.append(f"{n_close} holdout close(s)")
    if n_change:
        bits.append(f"{n_change} holdout window change(s)")
    if n_verdict:
        bits.append(f"{n_verdict} verdict/status change(s)")
    if n_removed:
        bits.append(f"{n_removed} registry removal(s)")
    title = ("trading registry milestones — "
             + (", ".join(bits) if bits else "quiet"))
    lines = [f"{e['kind']}: {e['label']} — {e['detail']}"
             for e in events[:15]]
    if len(events) > 15:
        lines.append(f"… and {len(events) - 15} more")
    body = ("strategy-registry.json diff vs last brief run; full "
            "registry: experiments/trading-strategy-eval/"
            "strategy-registry.json\n\n" + "\n".join(lines))
    return title, body


def publish(title: str, body: str, events: list[dict],
            day: str, api: str = PUBLISH_API) -> dict:
    sig = hashlib.sha256(
        "".join(sorted(f"{e['kind']}:{e['key']}"
                       for e in events)).encode()).hexdigest()[:10]
    payload = {
        "from": "trading-daily-loop",
        "kind": "milestone",
        "title": title,
        "body": body[:3500],
        "source": "trading-daily-loop",
        "confidence": "observed",
        "visibility": "members",
        "project": "set-stocks",
        "card": "trading-strategy-evaluation-program",
        "sinks": ["board", "telegram", "json"],
        "idempotency_key": f"registry-milestones:{day}:{sig}",
        "occurred_at": _now_iso(),
        "meta": {"summary": title[:80], "daily_loop": True,
                 "advisory_only": True, "registry_milestones": True,
                 "events": [{"kind": e["kind"], "key": e["key"]}
                            for e in events[:20]]},
        "freshness": {"kind": "live", "as_of": day},
        "sources": ["strategy-registry.json"],
    }
    req = urllib.request.Request(
        f"{api}/publish", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "User-Agent": "chaba-registry-milestones/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def load_state_file(path: Path) -> dict:
    if Path(path).exists():
        try:
            st = json.loads(Path(path).read_text())
            if st.get("schema") == STATE_SCHEMA:
                return st
        except (OSError, ValueError):
            pass
    return new_state()


def save_state_file(path: Path, state: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False)
                   + "\n")
    tmp.replace(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", default=str(REGISTRY))
    ap.add_argument("--state", default=None,
                    help="state JSON path; omit to run stateless "
                         "(diff vs empty state = seed report only)")
    ap.add_argument("--today", default=None,
                    help="YYYY-MM-DD override (default: ICT today)")
    ap.add_argument("--publish", action="store_true",
                    help="post the aggregated milestone to /publish")
    ap.add_argument("--api", default=PUBLISH_API)
    a = ap.parse_args()

    today = a.today or today_ict()
    registry = load_registry(Path(a.registry))
    state = (load_state_file(Path(a.state)) if a.state
             else new_state())
    events, nxt = diff(state, registry, today)

    out = {"date": today, "events": events, "n_events": len(events),
           "initialized": bool(state.get("initialized"))}
    title = body = None
    if events:
        title, body = summarize(events)
        out["title"] = title
        out["body"] = body
    print(json.dumps(out, indent=2, ensure_ascii=False))

    if a.state:
        if events and a.publish:
            try:
                out["publish"] = publish(title, body, events, today,
                                         api=a.api)
            except Exception as e:  # noqa: BLE001
                print(f"warn: publish failed: {e}", file=sys.stderr)
                out["publish_error"] = str(e)
                print(json.dumps(out, indent=2, ensure_ascii=False))
                return 1
        # state commits even without --publish — the diff baseline must
        # advance or events refire on every run.
        save_state_file(Path(a.state), nxt)
    elif events:
        print("note: no --state — snapshot not persisted; events will "
              "refire on every run", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
