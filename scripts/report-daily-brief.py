#!/usr/bin/env python3
"""report-daily-brief.py — L2 'daily-brief' node, morning + evening editions.

Morning (~07:05, after the overnight producers + 06:45 system report):
overnight results — dispatches completed/failed since 19:00, new cards
filed, red health flags, top open requests.

Evening (~19:05): the day's completions plus "what still needs you
before tomorrow" — unanswered board requests, the stale review queue,
failed dispatches.

Writes (per docs/ssot/infrastructure/ssot.reports.yml):
  reports/daily-brief/DAILY-BRIEF-<yyyymmdd>-<edition>.md   dated artifact
  reports/meta.daily-brief.yml                            node meta
  ~/var/chaba/reports/timeline.jsonl                      one appended event
  stacks/web/public/apps/system-report/data/DAILY-BRIEF.md  latest copy
  ada-cms-pages/daily-brief                               CMS page (kind:report)

Usage:
  report-daily-brief.py                     # edition auto (hour<12=morning)
  report-daily-brief.py --edition evening
  report-daily-brief.py --print             # render only, write nothing

Data sources (all best-effort — a missing source degrades a section,
never kills the brief):
  cards       GET $BOARD_API/cards (default http://127.0.0.1:8787), or
              --cards-dir to scan docs/ssot/kanban/cards/*.yml directly
  dispatches  $DISPATCH_DIR/tasks/*/meta.json
              (default ~/.local/share/devin-dispatch)
  health      reports/system-report.yml node states +
              ~/var/chaba/health/meta.yml + tony-dell-mcp-health.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import yaml  # noqa: E402

from lib.report import append_timeline, now_iso, write_meta  # noqa: E402

NODE = "daily-brief"
LAYER = "L2-domain"
OUT_DIR = REPO / "reports" / "daily-brief"
META = REPO / "reports" / "meta.daily-brief.yml"
WEB_DATA = Path("stacks/web/public/apps/system-report/data")
SERVED_ROOT = Path("/home/tony/CascadeProjects/chaba-tony-dell")
SYSTEM_REPORT_YML = REPO / "reports" / "system-report.yml"
FOCUS_DIR = REPO / "docs" / "ssot" / "focus-inbox"
HEALTH_DIR = Path("~/var/chaba/health").expanduser()
DISPATCH_DIR = Path(
    os.environ.get("DISPATCH_DIR", "~/.local/share/devin-dispatch")
).expanduser() / "tasks"
BOARD_API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
MDDB = os.environ.get(
    "MDDB_BASE_URL", "http://100.102.134.91:11027/v1").rstrip("/")
CMS_SLUG = "daily-brief"
CMS_COMMS_SLUG = "tony-team-digest"
REVIEW_STALE_H = 24  # same bar as the board's Needs You strip
MAX_LIST = 8

_LOCAL = datetime.datetime.now().astimezone().tzinfo


def _parse_iso(s) -> datetime.datetime | None:
    if not s:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt.astimezone() if dt.tzinfo
            else dt.replace(tzinfo=_LOCAL))


def _parse_card_ts(s) -> datetime.datetime | None:
    """Card timestamps are naive local: 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD'."""
    if not s:
        return None
    s = str(s).strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=_LOCAL)
        except ValueError:
            continue
    return _parse_iso(s)


def _fmt(dt: datetime.datetime | None) -> str:
    return dt.strftime("%m-%d %H:%M") if dt else "-"


def _age(dt: datetime.datetime | None) -> str:
    if not dt:
        return "?"
    secs = max(0, int((datetime.datetime.now(_LOCAL) - dt).total_seconds()))
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


# ---------------------------------------------------------------- sources

def _cards_from_api() -> list[dict]:
    req = urllib.request.Request(f"{BOARD_API}/cards")
    with urllib.request.urlopen(req, timeout=10) as r:
        payload = json.loads(r.read())
    cards = payload.get("cards", payload) if isinstance(
        payload, dict) else payload
    return cards if isinstance(cards, list) else []


def load_cards(cards_dir: Path | None) -> list[dict]:
    """Card state: --cards-dir (live served checkout preferred — its git
    log is the 'filed' signal) or the board API, with mutual fallback."""
    if cards_dir is None or not Path(cards_dir).is_dir():
        if cards_dir is not None:
            print(f"warn: cards dir {cards_dir} missing; using board-api",
                  file=sys.stderr)
        try:
            return _cards_from_api()
        except Exception as e:
            print(f"warn: board-api unreachable ({e}); "
                  "falling back to card dir", file=sys.stderr)
            cards_dir = REPO / "docs" / "ssot" / "kanban" / "cards"
    cards = []
    for p in sorted(Path(cards_dir).glob("*.yml")):
        try:
            c = yaml.safe_load(p.read_text()) or {}
        except Exception:
            continue
        c.setdefault("id", p.stem)
        cards.append(c)
    return cards


def load_dispatches() -> list[dict]:
    """devin-dispatch task ledger — the ground truth for task results."""
    out = []
    if not DISPATCH_DIR.is_dir():
        return out
    for d in DISPATCH_DIR.iterdir():
        meta_p = d / "meta.json"
        if not meta_p.is_file():
            continue
        try:
            m = json.loads(meta_p.read_text())
        except Exception:
            continue
        rec = {
            "id": d.name,
            "repo": m.get("repo"),
            "result": m.get("result"),
            "started_at": _parse_iso(m.get("started_at")),
            "finished_at": _parse_iso(m.get("finished_at")),
            "worktree": m.get("worktree"),
        }
        ec = d / "exit_code"
        try:
            code = int(ec.read_text().strip())
            if code != 0 and rec["result"] == "success":
                rec["result"] = "exit-code"
        except Exception:
            pass
        out.append(rec)
    return out


def dispatch_outcome(rec: dict) -> str:
    """First prose line of the task's dispatch-outcome*.md, if it survives
    (sessions write per-id files — dispatch-outcome-<task_id>.md)."""
    wt = rec.get("worktree")
    if not wt:
        return ""
    for p in sorted(Path(wt).glob("dispatch-outcome*.md")):
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    return line[:140]
        except Exception:
            pass
    return ""


def health_flags() -> list[str]:
    """Red flags: bad node states from the last system report +
    health-monitor unhealthy count + critical/high MCP recommendations."""
    flags = []
    try:
        doc = yaml.safe_load(SYSTEM_REPORT_YML.read_text()) or {}
        for n in doc.get("nodes") or []:
            if n.get("status") in ("missing", "stale", "error"):
                flags.append(f"report node {n.get('id')}={n.get('status')}")
    except Exception:
        pass
    try:
        meta = yaml.safe_load((HEALTH_DIR / "meta.yml").read_text()) or {}
        bad = (meta.get("extra") or {}).get("unhealthy") or 0
        if meta.get("status") not in ("ok", None) or bad:
            flags.append(f"health-monitor: {meta.get('summary', 'unhealthy')}")
    except Exception:
        pass
    try:
        mcp = json.loads((HEALTH_DIR / "tony-dell-mcp-health.json").read_text())
        for r in mcp.get("recommendations") or []:
            if r.get("severity") in ("critical", "high"):
                flags.append(f"{r.get('service')}: {r.get('message', '')[:80]}")
    except Exception:
        pass
    return flags


def focus_inbox_count() -> int:
    try:
        return sum(1 for p in FOCUS_DIR.iterdir()
                   if p.is_file() and p.suffix in (".yml", ".yaml")
                   and not p.name.startswith("TEMPLATE"))
    except OSError:
        return 0


# ------------------------------------------------------------ derivations

def window(edition: str, now: datetime.datetime) -> tuple[datetime.datetime,
                                                         datetime.datetime]:
    if edition == "morning":
        start = (now - datetime.timedelta(days=1)).replace(
            hour=19, minute=0, second=0, microsecond=0)
        if start > now:  # running before 19:00 next day edge
            start -= datetime.timedelta(days=1)
        return start, now
    return now.replace(hour=0, minute=0, second=0, microsecond=0), now


def dispatches_in(disp: list[dict], start, end) -> dict:
    done, failed, running = [], [], []
    for r in disp:
        fin = r["finished_at"]
        if fin and start <= fin <= end:
            (done if r["result"] == "success" else failed).append(r)
        elif not fin and r["started_at"] and r["started_at"] <= end:
            running.append(r)
    done.sort(key=lambda r: r["finished_at"], reverse=True)
    failed.sort(key=lambda r: r["finished_at"], reverse=True)
    return {"done": done, "failed": failed, "running": running}


def _git_added_cards(cards_dir: Path, start) -> dict[str, datetime.datetime]:
    """Card ids first committed since `start` — the truthful 'filed'
    signal (kanban-commit pushes the served checkout's cards every 15min).
    Empty dict when the dir isn't a git checkout."""
    try:
        r = subprocess.run(
            ["git", "-C", str(cards_dir), "log", "--diff-filter=A",
             f"--since={start.isoformat()}", "--format=%ct", "--name-only",
             "--", "."],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return {}
    if r.returncode != 0:
        return {}
    out: dict[str, datetime.datetime] = {}
    ts = None
    for line in r.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.isdigit():
            ts = datetime.datetime.fromtimestamp(int(line), tz=_LOCAL)
        elif line.endswith((".yml", ".yaml")) and ts:
            cid = Path(line).stem
            out.setdefault(cid, ts)  # newest-first log — first wins
    return out


def new_cards(cards: list[dict], start, end,
              cards_dir: Path | None) -> tuple[list[dict], str]:
    """Cards filed in window. Preferred source: git --diff-filter=A on the
    cards dir. Fallback (non-git dir): earliest comms entry / `updated`."""
    d = cards_dir or (REPO / "docs" / "ssot" / "kanban" / "cards")
    added = _git_added_cards(d, start)
    if added:
        by_id = {c.get("id"): c for c in cards}
        out = [{"id": cid, "title": (by_id.get(cid) or {}).get("title"),
                "at": ts}
               for cid, ts in added.items() if start <= ts <= end]
        out.sort(key=lambda c: c["at"], reverse=True)
        return out, "git"
    out = []
    for c in cards:
        stamps = [_parse_card_ts(e.get("at")) for e in c.get("comms") or []
                  if isinstance(e, dict)]
        stamps = [s for s in stamps if s]
        first = min(stamps) if stamps else _parse_card_ts(c.get("updated"))
        if first and start <= first <= end:
            out.append({"id": c.get("id"), "title": c.get("title"),
                        "at": first})
    out.sort(key=lambda c: c["at"], reverse=True)
    return out, "comms-heuristic"


def open_requests(cards: list[dict]) -> list[dict]:
    out = []
    for c in cards:
        for r in c.get("requests") or []:
            if not isinstance(r, dict):
                r = {"status": "open", "ask": str(r)}
            if r.get("status") == "open":
                out.append({"card": c.get("id"), "ask": r.get("ask", ""),
                            "card_updated": _parse_card_ts(c.get("updated"))})
    out.sort(key=lambda r: r["card_updated"]
             or datetime.datetime.min.replace(tzinfo=_LOCAL), reverse=True)
    return out


def review_queue(cards: list[dict]) -> list[dict]:
    out = []
    now = datetime.datetime.now(_LOCAL)
    for c in cards:
        if c.get("column") != "review":
            continue
        upd = _parse_card_ts(c.get("updated"))
        age_h = ((now - upd).total_seconds() / 3600) if upd else None
        out.append({"id": c.get("id"), "title": c.get("title"),
                    "updated": upd, "age_h": age_h,
                    "stale": age_h is None or age_h > REVIEW_STALE_H})
    out.sort(key=lambda c: -(c["age_h"] or 9999))
    return out


def failed_cards(cards: list[dict]) -> list[dict]:
    return [{"id": c.get("id"), "title": c.get("title"),
             "result": (c.get("action") or {}).get("result", "")}
            for c in cards
            if (c.get("action") or {}).get("status") == "failed"]


# ------------------------------------------------ comms digest (ssot.comms-digest.yml)
#
# Tony ↔ Team section: what Tony asked, what he decided, what is still
# open, and what the team told him. All card-side sources — transcript
# mining is a follow-up; card comms/requests are the durable record.

import re as _re

# Board-action comms aren't asks — clicks the UI records as comms.
_BOARD_ACTION = _re.compile(
    r"^(moved|closed|opened|reopened|renamed|requeued|armed|claimed|"
    r"merged|answered request|card captured|column:)\b", _re.I)


def _is_ask(text: str) -> bool:
    return bool(text) and not _BOARD_ACTION.match(text.strip())


def tony_comms(cards: list[dict], start, end) -> list[dict]:
    """Comms from=tony in window -> the ask + the card's current outcome.
    Filters board-action noise (moves/closes/captures) — those aren't asks."""
    out = []
    for c in cards:
        comms = c.get("comms") or []
        for e in comms:
            if not isinstance(e, dict):
                continue
            if str(e.get("from", "")).lower() != "tony":
                continue
            at = _parse_card_ts(e.get("at"))
            if not (at and start <= at <= end):
                continue
            text = (e.get("text") or "").strip()
            if not _is_ask(text):
                continue
            agents = [x for x in comms
                      if isinstance(x, dict)
                      and str(x.get("from", "")).lower() != "tony"]
            outcome = (agents[-1].get("text") or "")[:90] if agents else ""
            out.append({"card": c.get("id"), "ask": text[:110],
                        "at": at, "column": c.get("column"),
                        "outcome": outcome})
    out.sort(key=lambda r: r["at"], reverse=True)
    return out


def decisions_made(cards: list[dict], start, end) -> list[dict]:
    """Requests answered on cards updated in window (approx — requests
    carry no answered_at, so the card's `updated` is the proxy)."""
    out = []
    for c in cards:
        upd = _parse_card_ts(c.get("updated"))
        if not (upd and start <= upd <= end):
            continue
        for r in c.get("requests") or []:
            if not isinstance(r, dict):
                continue
            if r.get("status") in ("answered", "done") or r.get("answered"):
                ans = r.get("answer")
                out.append({"card": c.get("id"),
                            "ask": (r.get("ask") or r.get("needed") or "")[:80],
                            "answer": (str(ans)[:70] if ans else "answered")})
    return out


def unreplied_loops(cards: list[dict]) -> list[dict]:
    """Cards whose NEWEST comm is from=tony — he said something and nobody
    answered yet. The honest 'still open' list."""
    out = []
    for c in cards:
        if c.get("column") == "done":
            continue
        comms = [e for e in (c.get("comms") or []) if isinstance(e, dict)]
        if (comms and str(comms[-1].get("from", "")).lower() == "tony"
                and _is_ask(comms[-1].get("text") or "")):
            out.append({"card": c.get("id"), "column": c.get("column"),
                        "ask": (comms[-1].get("text") or "")[:90]})
    return out


def notable_replies(cards: list[dict], start, end,
                    limit: int = 8) -> list[dict]:
    """Newest agent comms in window, excluding tony + automation noise."""
    noise = {"auto", "cms-auto-health", "kanban-commit", "merge-sweep"}
    out = []
    for c in cards:
        for e in c.get("comms") or []:
            if not isinstance(e, dict):
                continue
            fr = str(e.get("from", "")).lower()
            if fr == "tony" or fr in noise or fr.startswith("auto"):
                continue
            at = _parse_card_ts(e.get("at"))
            if at and start <= at <= end:
                out.append({"card": c.get("id"), "from": e.get("from"),
                            "text": (e.get("text") or "")[:110], "at": at})
    out.sort(key=lambda r: r["at"], reverse=True)
    return out[:limit]


def comms_section(cards: list[dict], start, end) -> list[str]:
    """The 'Tony ↔ Team' block — appended to every edition."""
    asks = tony_comms(cards, start, end)
    decs = decisions_made(cards, start, end)
    loops = unreplied_loops(cards)
    reps = notable_replies(cards, start, end)
    lines = ["## Tony ↔ Team (comms digest)", ""]
    lines += [f"### Your asks ({len(asks)})", ""]
    for a in asks[:MAX_LIST]:
        lines.append(f"- `{a['card']}` [{a['column']}] — {a['ask']}")
        if a["outcome"]:
            lines.append(f"  → {a['outcome']}")
    if not asks:
        lines.append("_None recorded this window._")
    lines += ["", f"### Decisions made ({len(decs)})", ""]
    for d in decs[:MAX_LIST]:
        lines.append(f"- `{d['card']}` — {d['ask']} → {d['answer']}")
    if not decs:
        lines.append("_None._")
    lines += ["", f"### Open loops ({len(loops)})", ""]
    for lp in loops[:MAX_LIST]:
        lines.append(f"- `{lp['card']}` [{lp['column']}] — {lp['ask']}")
    if not loops:
        lines.append("_All caught up._")
    lines += ["", "### Latest from the team", ""]
    for r in reps:
        lines.append(f"- `{r['card']}` ({r['from']}) — {r['text']}")
    if not reps:
        lines.append("_Quiet._")
    lines.append("")
    return lines


# ------------------------------------------------ research pulse
# (card ops-tg-research-digest — Tony directive 2026-12-15,
# docs/reports/tg-channels-control-surface-2026-12-15.md open decision 1:
# research findings fold into the existing morning/evening digest editions
# as a section, narrated by the ada lane into the ada-ha group — no new
# message, no chaba TG lane.)

REPORTS_DIR = REPO / "docs" / "reports"
ASSESS_DIR = REPORTS_DIR / "assessments"

# Batched ops-event sinks — the three ada-ha group watchers
# (kanban-notify / nest-queue-watch / devin-dispatch-tg-watch) write
# board_notify 'file' channel JSONL here instead of live-posting TG
# (ssot.jobs.yml env BOARD_NOTIFY_FILE; decision 2 of the source doc).
OPS_EVENT_SINKS = {
    "kanban": "kanban-notify.jsonl",
    "nest-queue": "nest-queue-watch.jsonl",
    "dispatch": "devin-dispatch-tg-watch.jsonl",
}
OPS_SINK_DIR = Path(os.environ.get(
    "COMMS_OPS_SINK_DIR", "~/.local/state")).expanduser()


def vi_scoreboard_snapshot() -> list[str]:
    """Headline + forward-track rows from the newest
    docs/reports/vi-scoreboard-*.json (vi-scoreboard-weekly job, KNB-2519)."""
    try:
        files = sorted(REPORTS_DIR.glob("vi-scoreboard-*.json"))
    except OSError:
        return []
    if not files:
        return []
    try:
        d = json.loads(files[-1].read_text())
    except Exception:
        return []
    lines = [f"scoreboard `{files[-1].stem}` — "
             f"{d.get('headline') or 'no headline'}"]
    fwd = [v for v in (d.get("variants") or [])
           if isinstance(v, dict) and v.get("evidence") == "forward"
           and (v.get("n_obs") or 0) > 1]  # >=2 marks = real forward data
    fwd.sort(key=lambda v: -(v.get("ret_pct")
                             if v.get("ret_pct") is not None else -1e9))
    shown = 0
    for v in fwd:
        if v.get("ret_pct") is None or shown >= 4:
            continue
        bench = (f" vs bench {v['bench_pct']:+.1f}%"
                 if isinstance(v.get("bench_pct"), (int, float)) else "")
        days = f", {v['days_live']}d live" if v.get("days_live") else ""
        lines.append(f"- `{v.get('id')}` {v['ret_pct']:+.1f}%{bench}{days}")
        shown += 1
    return lines


def research_cards(cards: list[dict], start, end) -> list[dict]:
    """Research-tagged cards touched in window — the study-findings feed
    (linkage / FDI / bank-credit / tech-shock and siblings)."""
    out = []
    for c in cards:
        tags = {str(t).lower() for t in (c.get("tags") or [])}
        if "research" not in tags:
            continue
        upd = _parse_card_ts(c.get("updated"))
        if upd and start <= upd <= end:
            out.append({"id": c.get("id"), "title": c.get("title"),
                        "column": c.get("column"), "updated": upd})
    out.sort(key=lambda r: r["updated"], reverse=True)
    return out


def verdict_queue_depth() -> dict | None:
    """Pending human-verdict drafts in docs/reports/assessments — same
    signal vi-verdict-triage.py consumes (front-matter verdict: empty)."""
    try:
        files = sorted(ASSESS_DIR.glob("*.md"))
    except OSError:
        return None
    if not files:
        return None
    pend = verd = 0
    newest = None
    for p in files:
        try:
            head = p.read_text(errors="replace")[:2000]
        except OSError:
            continue
        m = _re.search(r"^verdict:\s*(.*)$", head, _re.M)
        v = (m.group(1).strip().strip("\"'") if m else "")
        if v and v.lower() not in ("null", "none"):
            verd += 1
        else:
            pend += 1
        try:
            mt = datetime.datetime.fromtimestamp(
                p.stat().st_mtime, tz=_LOCAL)
            if newest is None or mt > newest:
                newest = mt
        except OSError:
            pass
    return {"pending": pend, "verdicted": verd, "newest": newest}


def ops_events(start, end) -> dict[str, list[dict]]:
    """Watcher events written to the board_notify file sinks since `start`
    — the batched replacement for live ada-ha group posts."""
    per: dict[str, list[dict]] = {}
    for label, fname in OPS_EVENT_SINKS.items():
        try:
            lines = (OPS_SINK_DIR / fname).read_text().splitlines()
        except OSError:
            continue
        evs = []
        for line in lines[-4000:]:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            at = _parse_iso(rec.get("at"))
            if at and start <= at <= end:
                evs.append(rec)
        if evs:
            per[label] = evs
    return per


def research_section(cards: list[dict], start, end) -> list[str]:
    """The 'Research & VI pulse' block — appended to the comms digest
    (tony-team-digest CMS page + lane narration stdin)."""
    lines = ["## Research & VI pulse", ""]

    lines += ["### VI scoreboard", ""]
    lines += vi_scoreboard_snapshot() or ["_No vi-scoreboard-*.json yet._"]
    lines.append("")

    rc = research_cards(cards, start, end)
    lines += [f"### Study findings — research cards moved ({len(rc)})", ""]
    for r in rc[:MAX_LIST]:
        lines.append(f"- `{r['id']}` [{r['column']}] — {r['title'] or ''}")
    if not rc:
        lines.append("_No research-tagged card movement this window._")
    lines.append("")

    vq = verdict_queue_depth()
    if vq:
        lines += [f"### Verdict queue — {vq['pending']} pending draft(s), "
                  f"{vq['verdicted']} verdicted"
                  + (f" (newest assessment {_fmt(vq['newest'])})"
                     if vq["newest"] else ""), ""]

    reqs = open_requests(cards)
    lines += [f"### Awaiting your decision ({len(reqs)} open request(s))",
              ""]
    for r in reqs[:MAX_LIST]:
        lines.append(f"- `{r['card']}` — {r['ask']}")
    if not reqs:
        lines.append("_None._")
    lines.append("")

    ops = ops_events(start, end)
    n_ops = sum(len(v) for v in ops.values())
    lines += [f"### Ops event watch — batched, {n_ops} event(s) "
              "(kanban / nest-queue / dispatch)", ""]
    if not ops:
        lines.append("_Sinks quiet or unreachable this window._")
    for label, evs in ops.items():
        tail = "; ".join((e.get("title") or "")[:70] for e in evs[-2:])
        lines.append(f"- {label}: {len(evs)} — {tail}")
    lines.append("")
    return lines


# Trading-program pulse — same narrated-digest surface. Reads the committed
# strategy registry (program's single source for trial counts + verdicts);
# registry-only on purpose: forward-book state isn't machine-readable yet,
# so the pulse stays descriptive and never predicts.
TRADING_REGISTRY = (REPO / "experiments" / "trading-strategy-eval"
                    / "strategy-registry.json")


def trading_pulse() -> tuple[str, list[str]]:
    """'Trading program' pulse -> (header one-liner, body section lines).

    The one-liner rides the digest header so it survives the narrator's
    8000-char stdin cut on busy days; the section gives the CMS page the
    full two-line context."""
    try:
        reg = json.loads(TRADING_REGISTRY.read_text())
        n = ((reg.get("multiple_testing") or {}).get("trials") or {}
             ).get("cumulative_scored_variants")
        if n is None:
            return "", []
        counts: dict[str, int] = {}
        for s in reg.get("strategies") or []:
            st = s.get("status") or "?"
            counts[st] = counts.get(st, 0) + 1
        order = ("candidate", "incubate-paper", "reject", "dead", "retire")
        bits = " / ".join(f"{counts[k]} {k}" for k in order if counts.get(k))
        updated = (reg.get("updated") or "?")[:10]
        incub = counts.get("incubate-paper", 0)
        tail = (f" · {incub} book(s) in forward-OOS" if incub else "")
        oneliner = (f"Trading eval: {n:,} scored variants · {bits} · "
                    f"updated {updated}{tail}")
        section = ["## Trading program", "",
                   "- Promotion bar is DSR≥0.95 vs cumulative trials — "
                   "in-sample is exhausted; nothing promoted, forward-OOS "
                   "ledgers decide", ""]
        return oneliner, section
    except Exception:
        return "", []


# ----------------------------------------------------------------- render

MARKET_SUMMARY = REPO / "reports" / "market-summary.json"


def market_line() -> list[str]:
    """One-liner from market-report-update.py's sidecar (best-effort)."""
    try:
        s = json.loads(MARKET_SUMMARY.read_text())
    except Exception:
        return []
    parts = []
    if s.get("usd_thb") is not None:
        parts.append(f"USD/THB {s['usd_thb']}"
                     + (f" ({s['usd_thb_d']} w/w)" if s.get("usd_thb_d") else ""))
    if s.get("gold_bar_thb") is not None:
        parts.append(f"gold ฿{s['gold_bar_thb']:,}"
                     + (f" ({s['gold_bar_d']} w/w)" if s.get("gold_bar_d") else ""))
    for key, label in (("xauusd", "XAU"), ("dxy", "DXY"),
                       ("wti", "WTI"), ("set", "SET")):
        if s.get(key) is not None:
            parts.append(f"{label} {s[key]:,}")
    line = "- " + " · ".join(parts)
    if s.get("stale"):
        line += " ⚠ some series stale"
    line += f"  _(as of {(s.get('generated') or '?')[:16]} — market-report)_"
    return ["## Market", "", line, ""]


def needs_you_line(reqs, review, failed_cards_, failed_disp) -> str:
    parts = []
    if reqs:
        parts.append(f"{len(reqs)} open request(s): " + "; ".join(
            f"{r['card']}: {r['ask'][:60]}" for r in reqs[:3]))
    stale = [r for r in review if r["stale"]]
    if review:
        parts.append(f"{len(review)} card(s) in review"
                     + (f" ({len(stale)} stale >{REVIEW_STALE_H}h)"
                        if stale else ""))
    if failed_cards_:
        parts.append("failed card action(s): " + ", ".join(
            c["id"] for c in failed_cards_[:3]))
    if failed_disp:
        parts.append("failed dispatch(es): " + ", ".join(
            r["id"][:20] for r in failed_disp[:3]))
    return " | ".join(parts) if parts else "nothing pending"


def _dispatch_table(rows: list[dict], card_by_task: dict) -> list[str]:
    if not rows:
        return ["_None._", ""]
    lines = ["| Task | Card | Result | Finished | Outcome |",
             "|------|------|--------|----------|---------|"]
    for r in rows[:MAX_LIST]:
        card = card_by_task.get(r["id"], "-")
        oc = dispatch_outcome(r) or "-"
        lines.append(f"| `{r['id'][:30]}` | `{card}` | {r['result'] or '?'} | "
                     f"{_fmt(r['finished_at'])} | {oc} |")
    if len(rows) > MAX_LIST:
        lines.append(f"| … | | | | {len(rows) - MAX_LIST} more |")
    return lines + [""]


def render(edition: str, start, end, disp, cards, flags,
           cards_dir: Path | None) -> tuple[str, str]:
    now = datetime.datetime.now(_LOCAL)
    reqs = open_requests(cards)
    review = review_queue(cards)
    fcards = failed_cards(cards)
    card_by_task = {(c.get("action") or {}).get("task_id"): c.get("id")
                    for c in cards if (c.get("action") or {}).get("task_id")}
    d = dispatches_in(disp, start, end)
    title = f"Daily Brief — {'Morning' if edition == 'morning' else 'Evening'} Edition"
    needs = needs_you_line(reqs, review, fcards, d["failed"])
    zombies = [r for r in d["running"]
               if r["started_at"]
               and (now - r["started_at"]).total_seconds() > 86400]
    if zombies:
        needs += (f" | {len(zombies)} stale-running dispatch(es): "
                  + ", ".join(r["id"][:20] for r in zombies[:3]))

    lines = [
        f"# {title}",
        "",
        f"- Generated: {now_iso()} by `scripts/report-daily-brief.py`",
        f"- Window: {_fmt(start)} -> {_fmt(end)}",
        f"- **Needs Tony:** {needs}",
        "",
    ]

    lines += comms_section(cards, start, end)

    if edition == "morning":
        lines += [
            f"## Overnight dispatches ({len(d['done'])} ok, "
            f"{len(d['failed'])} failed, {len(d['running'])} running)",
            "",
        ] + _dispatch_table(d["done"] + d["failed"], card_by_task)
        if d["running"]:
            now_ = datetime.datetime.now(_LOCAL)
            lines += ["Running now: " + ", ".join(
                f"`{r['id'][:30]}`" + (
                    " *(stale — no finished_at)*"
                    if r["started_at"]
                    and (now_ - r["started_at"]).total_seconds() > 86400
                    else "")
                for r in d["running"][:5]), ""]
        lines += market_line()
        nc, nc_src = new_cards(cards, start, end, cards_dir)
        lines += [f"## New cards filed ({len(nc)})", ""]
        if nc_src == "comms-heuristic":
            lines += ["_approx — via earliest comms/`updated` "
                      "(no git history available)_", ""]
        lines += [f"- {_fmt(c['at'])} `{c['id']}` — {c['title'] or ''}"
                  for c in nc[:MAX_LIST]] or []
        if not nc:
            lines.append("_None._")
        lines.append("")
        lines += ["## Red flags", ""]
        lines += [f"- {f}" for f in flags] or ["_None._"]
        lines.append("")
        lines += [f"## Open requests ({len(reqs)} unanswered)", ""]
        for r in reqs[:MAX_LIST]:
            lines.append(f"- `{r['card']}` — {r['ask']}")
        if not reqs:
            lines.append("_None._")
        lines.append("")
    else:
        lines += [
            f"## Today's completions ({len(d['done'])} dispatches finished, "
            f"{len(d['failed'])} failed)",
            "",
        ] + _dispatch_table(d["done"] + d["failed"], card_by_task)
        moved = [c for c in cards
                 if c.get("column") == "done"
                 and _parse_card_ts(c.get("updated"))
                 and start <= _parse_card_ts(c.get("updated")) <= end]
        lines += [f"## Cards closed today ({len(moved)})", ""]
        lines += [f"- `{c['id']}` — {c.get('title') or ''}"
                  for c in moved[:MAX_LIST]] or []
        if not moved:
            lines.append("_None._")
        lines.append("")
        lines += ["## What still needs you before tomorrow", ""]
        lines += [f"### Open requests ({len(reqs)} unanswered)", ""]
        for r in reqs[:MAX_LIST]:
            lines.append(f"- `{r['card']}` — {r['ask']}")
        if not reqs:
            lines.append("_None._")
        lines.append("")
        stale = [r for r in review if r["stale"]]
        lines += [f"### Review queue ({len(review)} waiting, "
                  f"{len(stale)} stale >{REVIEW_STALE_H}h)", ""]
        for r in review[:MAX_LIST]:
            mark = " **stale**" if r["stale"] else ""
            lines.append(f"- `{r['id']}` — {r['title'] or ''} "
                         f"(age {_age(r['updated'])}){mark}")
        if not review:
            lines.append("_Queue clear._")
        lines.append("")
        all_failed = fcards + [{"id": r["id"],
                                "result": r["result"] or "?"}
                               for r in d["failed"]]
        lines += [f"### Failed dispatches/actions ({len(all_failed)})", ""]
        for f in all_failed[:MAX_LIST]:
            lines.append(f"- `{f['id']}` — {f.get('result', '')[:100]}")
        if not all_failed:
            lines.append("_None._")
        lines.append("")
        if zombies:
            lines += ["### Stale running dispatches (no finished_at >24h)",
                      ""]
            for r in zombies[:MAX_LIST]:
                lines.append(f"- `{r['id'][:40]}` — started "
                             f"{_fmt(r['started_at'])}")
            lines.append("")

    lines += [
        "## Context",
        "",
        f"- Focus inbox: {focus_inbox_count()} open item(s)",
        f"- Board: {len(cards)} cards; "
        f"{sum(1 for c in cards if c.get('column') == 'review')} in review, "
        f"{sum(1 for c in cards if c.get('column') == 'doing')} doing",
        "",
        "_Generated file — do not hand-edit._",
        "",
    ]
    return "\n".join(lines), needs


# --------------------------------------------------------------- outputs

def _mddb_post(path: str, payload: dict, timeout: int = 30):
    req = urllib.request.Request(
        f"{MDDB}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def publish_cms(md: str, edition: str, summary: str,
                slug: str = CMS_SLUG) -> bool:
    """Upsert ada-cms-pages/<slug> — kind:report, full meta_contract
    (summary/domain/fresh_for/confidence/timeline/links/updated). Caller
    re-renders reports-index after this so Ada sees it immediately."""
    now = now_iso()
    existing = {}
    try:
        existing = _mddb_post("get", {"collection": "ada-cms-pages",
                                      "key": slug, "lang": "en"}) or {}
    except Exception:
        pass
    meta = {k: (v if isinstance(v, list) else [v])
            for k, v in (existing.get("meta") or {}).items()}
    meta.setdefault("bank", ["cms"])
    meta.setdefault("scope", ["tony"])
    meta.setdefault("status", ["active"])
    meta.setdefault("source", ["api"])
    meta.setdefault("subject", [slug])
    meta.setdefault("attribute", ["page"])
    meta.update({
        "kind": ["report"], "slug": [slug],
        "title": [f"{slug.replace('-', ' ').title()} — {edition.title()} {now[:10]}"],
        "format": ["markdown"], "lang": ["en"],
        "updated": [now], "last_verified": [now[:10]],
        "domain": ["ops"], "summary": [summary[:240]],
        "fresh_for": ["12h"], "confidence": ["high"],
        "links": ["system-report"], "written_by": ["report-daily-brief.py"],
    })
    tl = [x for x in meta.get("timeline", []) if isinstance(x, str)]
    tl.append(f"{now[:16]} {edition} edition published")
    meta["timeline"] = tl[-40:]
    _mddb_post("add", {"collection": "ada-cms-pages", "key": slug,
                       "lang": "en", "contentMd": md, "meta": meta},
               timeout=60)
    return True


def regen_reports_index() -> bool:
    """Refresh ada-cms-pages/reports-index after publishing.

    The canonical regen (ada-voice tool_runner._cms_reports_index) only fires
    on Ada's own cms tool writes — raw /v1/add never triggers it, and the
    whole point of the brief is that the index is fresh at 07:05 after a
    quiet night. Shared render lives in scripts/lib/cms_index.py (same
    table format, superseded/archived docs never surface, paginated);
    written_by stays honest."""
    from lib.cms_index import regen_reports_index as _regen
    return _regen(MDDB, written_by="report-daily-brief.py")


def mirror_web(md: str) -> list[str]:
    """Latest-edition copy at .../system-report/data/DAILY-BRIEF.md —
    dual-root (repo + served chaba-tony-dell checkout) like
    report-system.py."""
    written = []
    for root in (REPO, SERVED_ROOT):
        data = root / WEB_DATA
        try:
            if not data.parent.parent.exists():
                continue
            data.mkdir(parents=True, exist_ok=True)
            (data / "DAILY-BRIEF.md").write_text(md, encoding="utf-8")
            written.append(str(data / "DAILY-BRIEF.md"))
        except OSError as e:
            print(f"warn: mirror {data} failed ({e})", file=sys.stderr)
    return written


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--edition", choices=["auto", "morning", "evening"],
                   default="auto")
    p.add_argument("--cards-dir", type=Path, default=None,
                   help="scan card YAML dir instead of the board API")
    p.add_argument("--meta", type=Path, default=META)
    p.add_argument("--output-dir", type=Path, default=OUT_DIR)
    p.add_argument("--no-cms", action="store_true")
    p.add_argument("--no-narrate", action="store_true",
                   help="skip the per-lane TG digest narration step")
    p.add_argument("--print", dest="print_only", action="store_true")
    args = p.parse_args()

    now = datetime.datetime.now(_LOCAL)
    edition = args.edition
    if edition == "auto":
        edition = "morning" if now.hour < 12 else "evening"
    start, end = window(edition, now)

    cards = load_cards(args.cards_dir)
    disp = load_dispatches()
    flags = health_flags()
    md, needs = render(edition, start, end, disp, cards, flags,
                       args.cards_dir)

    d = dispatches_in(disp, start, end)
    review = review_queue(cards)
    reqs = open_requests(cards)
    n_stale = sum(1 for r in review if r["stale"])
    findings = len(d["failed"]) + len(flags) + len(reqs) + n_stale
    status = "delta" if findings else "ok"
    summary = (f"{edition} brief: {len(d['done'])} dispatches ok/"
               f"{len(d['failed'])} failed; {len(flags)} red flag(s); "
               f"needs-Tony: {len(reqs)} open request(s), "
               f"{len(review)} review ({n_stale} stale)")[:240]

    if args.print_only:
        print(md)
        print(f"---\nstatus={status} summary={summary}")
        return 0

    args.output_dir.mkdir(parents=True, exist_ok=True)
    artifact = (args.output_dir /
                f"DAILY-BRIEF-{now.strftime('%Y%m%d')}-{edition}.md")
    artifact.write_text(md, encoding="utf-8")
    web = mirror_web(md)

    write_meta(args.meta, node=NODE, layer=LAYER,
               generated_by="python3 scripts/report-daily-brief.py "
                            f"--edition {edition}",
               purpose=("Twice-daily rollup for Tony — overnight results "
                        "(morning) / day completions + what still needs "
                        "him (evening)"),
               status=status, summary=summary,
               sources=[str(artifact), str(SYSTEM_REPORT_YML),
                        str(HEALTH_DIR / "meta.yml"),
                        f"{BOARD_API}/cards", str(DISPATCH_DIR)],
               children=["health-monitor", "focus-inbox"],
               extra={
                   "edition": edition,
                   "window": [start.isoformat(), end.isoformat()],
                   "dispatches_ok": len(d["done"]),
                   "dispatches_failed": len(d["failed"]),
                   "dispatches_running": len(d["running"]),
                   "open_requests": len(reqs),
                   "review_waiting": len(review),
                   "review_stale": n_stale,
                   "red_flags": len(flags),
                   "new_cards": (len(new_cards(cards, start, end,
                                               args.cards_dir)[0])
                                 if edition == "morning" else None),
                   "needs_you": needs,
               })
    append_timeline(NODE, "L2", status, summary, ref=artifact)

    cms_ok = False
    if not args.no_cms:
        try:
            cms_ok = publish_cms(md, edition, summary)
        except Exception as e:
            # MDDB /v1/add occasionally drops the response AFTER the write
            # lands — treat as warn; the page is verified via get below.
            print(f"warn: CMS publish response lost ({e})", file=sys.stderr)
        tp_line, tp_section = trading_pulse()
        comms_md = "\n".join(
            [f"# Tony ↔ Team Digest — {edition.title()}",
             "",
             f"- Generated: {now_iso()} by `scripts/report-daily-brief.py`",
             f"- Window: {_fmt(start)} -> {_fmt(end)}"]
            + ([f"- {tp_line}"] if tp_line else [])
            + ["",
             ] + comms_section(cards, start, end)
            + tp_section
            + research_section(cards, start, end)
            + ["_Generated file — do not hand-edit._"])
        try:
            publish_cms(comms_md, edition,
                        f"comms digest: {len(tony_comms(cards, start, end))} asks, "
                        f"{len(unreplied_loops(cards))} open loops",
                        slug=CMS_COMMS_SLUG)
        except Exception as e:
            print(f"warn: comms-digest CMS publish failed ({e})",
                  file=sys.stderr)
        try:
            # regen runs even when the publish response was lost: the write
            # usually landed anyway, and the index render is read-only on
            # our page (it lists whatever meta is stored).
            regen_reports_index()
        except Exception as e:
            print(f"warn: reports-index regen failed ({e})",
                  file=sys.stderr)
        try:
            doc = _mddb_post("get", {"collection": "ada-cms-pages",
                                     "key": CMS_SLUG, "lang": "en"})
            upd = ((doc or {}).get("meta") or {}).get("updated") or ["?"]
            print(f"CMS page verified: {CMS_SLUG} (updated {upd[0]})")
        except Exception as e:
            print(f"warn: CMS page verify failed ({e})", file=sys.stderr)
        # Persona narration layer (card narrated-comms-digest): each live
        # TG lane reads the digest in its own voice via POST /send.
        # Best-effort — a narration hiccup never fails the brief.
        if not args.no_narrate:
            try:
                subprocess.run(
                    [sys.executable,
                     str(REPO / "scripts" / "report-comms-narrate.py"),
                     "--edition", edition, "--stdin"],
                    input=comms_md, text=True, timeout=240, check=False)
            except Exception as e:
                print(f"warn: digest narration step failed ({e})",
                      file=sys.stderr)

    print(f"edition={edition} status={status}")
    print(f"Wrote {artifact}")
    for w in web:
        print(f"Wrote {w}")
    print(f"Wrote {args.meta}")
    if cms_ok:
        print(f"Published CMS page: {CMS_SLUG}")
    print(f"Summary: {summary}")
    print(f"Needs Tony: {needs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
