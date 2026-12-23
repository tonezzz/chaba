#!/usr/bin/env python3
"""recall-fleet-rollup.py -- merge per-host recall ledgers into fleet metrics.

The recall ledger is per-host (~/.config... actually
~/.local/share/chaba/recall/recall-events.jsonl). recall-ledger-aggregate.yml
fetches each host's ledger into an inbox dir; this script merges them
(dedup by event_id), rolls the metrics up per host and fleet-wide, and
writes fleet-metrics.{md,json}.

Usage:
  recall-fleet-rollup.py --inbox ~/.local/share/chaba/recall/fleet \
      --out ~/.local/share/chaba/recall/fleet-metrics.md [--days 30]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path


def load_recall_module():
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(
        "recall_event", here / "recall_event.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inbox", required=True,
                    help="dir of <host>.jsonl recall ledgers")
    ap.add_argument("--out", required=True, help="markdown output path")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--days", type=int, default=None)
    a = ap.parse_args()

    recall = load_recall_module()
    inbox = Path(a.inbox).expanduser()
    seen: set[str] = set()
    events: list[dict] = []
    per_host: dict[str, int] = {}
    for path in sorted(inbox.glob("*.jsonl")):
        host = path.stem
        n = 0
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    eid = ev.get("event_id")
                    if eid and eid in seen:
                        continue
                    if eid:
                        seen.add(eid)
                    ev["host"] = host
                    events.append(ev)
                    n += 1
        except OSError:
            continue
        per_host[host] = n

    if a.days:
        # reuse the ledger's own window filter by writing nothing: filter here
        import datetime as dt
        cutoff = dt.datetime.now().astimezone() - dt.timedelta(days=a.days)
        filtered = []
        for ev in events:
            try:
                if dt.datetime.fromisoformat(ev["ts"]) >= cutoff:
                    filtered.append(ev)
            except (KeyError, ValueError):
                filtered.append(ev)
        events = filtered

    metrics = recall.rollup(events)
    metrics["hosts"] = per_host
    by_host = {}
    for host in per_host:
        by_host[host] = recall.rollup([e for e in events if e.get("host") == host])
    metrics["by_host"] = {h: {"events": m["events"],
                              "injects": m["injects"],
                              "cites": m["cites"],
                              "answered_rate": m["answered_rate"]}
                          for h, m in by_host.items()}

    md = recall.render_markdown(metrics)
    host_lines = ["", "## Per host", "",
                  "| host | events | injects | cites | answered rate |",
                  "|---|---|---|---|---|"]
    for h, m in sorted(by_host.items()):
        host_lines.append(f"| {h} | {m['events']} | {m['injects']} | "
                          f"{m['cites']} | {m['answered_rate']} |")
    text = md + "\n".join(host_lines) + "\n"

    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if a.json_out:
        jp = Path(a.json_out).expanduser()
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
