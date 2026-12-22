#!/usr/bin/env python3
"""spec-refs-sweep — weekly evidence sweep for the spec_freshness lint.

The kanban lint (scripts/ssot-validate-all.mjs kanban_schema_lint +
scripts/board/card_schema.py write door) warns when a live-column card's
spec/brief cites live infra identifiers without a fresh spec_verified
(90d, docs/ssot/ssot.programs.yml config.spec_freshness_days). Cards
arrive faster than humans stamp, so the warn baseline grows. This job
runs scripts/spec-refs-verify.py's mechanical resolver over every
flagged card and posts the evidence where the stamp decision happens —
card comms — plus one summary on the standing digest card.

Hard rule: the sweep NEVER stamps spec_verified. Verification is
mechanical; stamping is a judgment call (SYS-0004 precedent: a legit
retired-host reference resolves 'stale' but may be correct). Output is
evidence + triage flags; humans/agents judge then stamp via
/card-set {set:{spec_verified}}.

Per-card comment (only for lint-flagged cards — live column + infra
refs + missing/stale stamp):

  spec-refs-verify YYYY-MM-DD: N refs, X ok, Y stale, Z missing [VERDICT]
  — <unresolved refs, when any> — judge, then stamp spec_verified via
  /card-set {set:{spec_verified:"YYYY-MM-DD"}}

Summary lands as one comment per run on the standing digest card
`spec-refs-sweep` (auto-created in review/triage on first run, same
pattern as fix-guard's merge-fix-guard card).

Runs on idc03 against the served checkout (~/CascadeProjects/chaba-
tony-dell) — the writer tree, so card state is freshest. Card writes go
through board-api only; this script never touches card YAML.

Env:
  SPEC_REFS_CORPUS   corpus repo root (default: this script's repo)
  SPEC_REFS_API      board-api base (default
                     https://idc03.taila0626a.ts.net:10000)
  SPEC_REFS_DELAY    seconds between board writes (default 0.4)
  SPEC_REFS_DIGEST   digest card id (default spec-refs-sweep)

Usage:
  spec-refs-sweep.py [--live] [--dry-run] [--limit N] [--corpus DIR]
                     [--api-base URL]
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("PyYAML required (python3 -c 'import yaml')")

REPO = Path(__file__).resolve().parent.parent.parent
VERIFIER = REPO / "scripts" / "spec-refs-verify.py"
PROGRAMS_SSOT = "docs/ssot/ssot.programs.yml"
CARDS_REL = "docs/ssot/kanban/cards"

API_BASE = (os.environ.get("SPEC_REFS_API")
            or "https://idc03.taila0626a.ts.net:10000")
DIGEST_CARD = os.environ.get("SPEC_REFS_DIGEST", "spec-refs-sweep")
POST_DELAY = float(os.environ.get("SPEC_REFS_DELAY", "0.4"))
MAX_UNRESOLVED_LINES = 8
MAX_TRIAGE_LINES = 30

_VERIFIER_MOD = None


def verifier_mod():
    """Lazy-load scripts/spec-refs-verify.py (hyphenated filename —
    same importlib pattern as board-api._spec_refs_mod)."""
    global _VERIFIER_MOD
    if _VERIFIER_MOD is None:
        if not VERIFIER.exists():
            _VERIFIER_MOD = False
        else:
            try:
                spec = importlib.util.spec_from_file_location(
                    "spec_refs_verify", VERIFIER)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _VERIFIER_MOD = mod
            except Exception as exc:
                print(f"spec-refs-sweep: verifier load failed: {exc}",
                      file=sys.stderr)
                _VERIFIER_MOD = False
    return _VERIFIER_MOD or None


def parse_day(v):
    """Same normalization as card_schema._parse_day / the mjs lint."""
    if v is None:
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.datetime.strptime(
            str(v).strip()[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def freshness_days(repo: Path) -> int:
    try:
        doc = yaml.safe_load(
            (repo / PROGRAMS_SSOT).read_text()) or {}
        return int((doc.get("config") or {})
                   .get("spec_freshness_days") or 90)
    except Exception:
        return 90


def is_flagged(data: dict, mod, days: int, today) -> bool:
    """True when the spec_freshness lint would warn: live column + infra
    refs in spec/brief + spec_verified missing or older than `days`."""
    if str(data.get("column") or "") not in mod.LIVE_COLUMNS:
        return False
    text = "\n".join(str(data.get(k) or "")
                     for k in ("spec", "brief"))
    if not mod.extract_refs(text):
        return False
    verified = parse_day(data.get("spec_verified"))
    return verified is None or (today - verified).days > days


# ------------------------------------------------------------ board-api

def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{API_BASE}{path}"
    try:
        if body is None:
            req = urllib.request.Request(
                url, headers={"User-Agent": "spec-refs-sweep/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "spec-refs-sweep/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def post(path: str, body: dict) -> tuple[bool, str]:
    """POST with retry on board-api write-lock saturation (same contract
    as fix-guard.post)."""
    msg = ""
    for attempt in range(4):
        st, payload, err = api(path, body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        msg = f"http {st}: {err or payload}"
        if st == 0 or ("lock saturated" not in msg and "503" not in msg):
            break
        time.sleep(5 * (attempt + 1))
    return False, msg


def comment(card_id: str, text: str) -> tuple[bool, str]:
    return post("/comment", {"id": card_id, "from": "chaba",
                             "text": text[:3900]})


def card_column(card_id: str) -> str:
    st, payload, _ = api(f"/card/{urllib.parse.quote(card_id)}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    return (payload.get("card") or {}).get("column") or "backlog"


def ensure_digest_card() -> bool:
    """Create the standing digest card in review/triage when missing;
    reopen it if a previous run closed it. fix-guard pattern."""
    col = card_column(DIGEST_CARD)
    if col == "missing":
        body = {
            "id": DIGEST_CARD,
            "title": "Spec-refs freshness sweep — weekly infra-ref evidence",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "medium",
            "tags": ["ops", "kanban", "lint", "spec-verified",
                     "spec-refs-sweep"],
            "brief": ("scripts/ops/spec-refs-sweep.py (card "
                      "kanban-spec-freshness-scheduled-sweep) runs "
                      "scripts/spec-refs-verify.py over every live-"
                      "column card the spec_freshness lint flags and "
                      "posts the mechanical verdict as card comms. "
                      "This card carries the weekly summary: flagged "
                      "counts, stampable vs triage split, and the "
                      "unresolved refs needing a human/agent call. "
                      "The sweep NEVER stamps spec_verified — evidence "
                      "only; stamping stays a judgment call via "
                      "/card-set."),
            "note": ("Standing digest for the spec_freshness burn-down. "
                     "Per-card evidence comments land on each flagged "
                     "card; this card gets one summary comment per "
                     "weekly run. Generated by spec-refs-sweep."),
            "text": "auto-card from spec-refs-sweep",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"spec-refs-sweep: digest card create failed: "
                         f"{msg}\n")
        return False
    if col in ("done", "archive"):
        ok, msg = post("/action", {"id": DIGEST_CARD, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            return True
        sys.stderr.write(f"spec-refs-sweep: digest reopen failed: {msg}\n")
        return False
    return col in ("backlog", "doing", "review")


# ------------------------------------------------------------ evidence

def evidence_comment(cid: str, data: dict, res: dict,
                     stamp: str) -> str:
    refs = res["refs"]
    ok = sum(1 for r in refs if r["verdict"] == "ok")
    stale = sum(1 for r in refs if r["verdict"].startswith("stale"))
    missing = sum(1 for r in refs if r["verdict"] == "missing")
    flag = "" if res["verdict"] == "ok" else f" [{res['verdict'].upper()}]"
    lines = [f"spec-refs-verify {stamp}: {len(refs)} refs, {ok} ok, "
             f"{stale} stale, {missing} missing{flag}"]
    bad = [r for r in refs if r["verdict"] != "ok"]
    if bad:
        detail = "; ".join(
            f"{r['kind']} {r['ref']} ({r['verdict']}"
            f"{': ' + r['detail'] if r['detail'] else ''})"
            for r in bad[:MAX_UNRESOLVED_LINES])
        if len(bad) > MAX_UNRESOLVED_LINES:
            detail += f" (+{len(bad) - MAX_UNRESOLVED_LINES} more)"
        lines.append(f"unresolved: {detail}")
    col = str(data.get("column") or "?")
    ref = str(data.get("ref") or "-")
    lines.append(f"card {cid} ({col}{'' if ref == '-' else ', ' + ref})"
                 f" — judge, then stamp spec_verified via /card-set "
                 f"{{set:{{spec_verified:\"{stamp}\"}}}}")
    return "\n".join(lines)


def summary_comment(run_at: str, corpus: Path, stats: dict,
                    triage: list) -> str:
    lines = [
        f"[spec-refs-sweep {run_at}] live-column spec_freshness sweep",
        f"corpus: {corpus}",
        f"scanned {stats['live_cards']} live cards; "
        f"{stats['flagged']} flagged (infra refs + missing/stale "
        f"spec_verified); {stats['refs']} refs — {stats['ok']} ok, "
        f"{stats['stale']} stale, {stats['missing']} missing",
        f"stampable (all refs ok): {stats['verdict_ok']}; "
        f"needs triage (stale/missing refs): {stats['verdict_bad']}; "
        f"comment failures: {stats['failed']}",
    ]
    if stats.get("skipped"):
        lines.append(f"note: --limit capped evidence comments at "
                     f"{stats['posted'] + stats['failed']} of "
                     f"{stats['flagged']} flagged cards this run")
    if triage:
        lines.append("triage (judge the unresolved refs, then stamp "
                     "or fix the spec):")
        for t in triage[:MAX_TRIAGE_LINES]:
            lines.append(f"- {t['id']} [{t['verdict']}] {t['detail']}")
        if len(triage) > MAX_TRIAGE_LINES:
            lines.append(f"- … +{len(triage) - MAX_TRIAGE_LINES} more "
                         "(see per-card comments)")
    else:
        lines.append("no unresolved refs — every flagged card is "
                     "stampable once a human/agent judges.")
    lines.append("Evidence comments were posted on each flagged card. "
                 "The sweep never stamps spec_verified.")
    return "\n".join(lines)


# ------------------------------------------------------------ main

def main():
    global API_BASE
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true",
                    help="also resolve hosts against `tailscale status`")
    ap.add_argument("--dry-run", action="store_true",
                    help="print evidence lines; post nothing")
    ap.add_argument("--limit", type=int, default=0,
                    help="cap per-card comments (0 = all)")
    ap.add_argument("--corpus", default=None,
                    help="repo root override (default: script's repo)")
    ap.add_argument("--api-base", default=API_BASE,
                    help="board-api base")
    args = ap.parse_args()

    API_BASE = args.api_base

    repo = Path(args.corpus or os.environ.get("SPEC_REFS_CORPUS")
                or REPO).resolve()
    mod = verifier_mod()
    if mod is None:
        sys.exit("spec-refs-verify.py not loadable")

    corpora = {
        "hosts": set(), "retired": set(), "live_hosts": set(),
        "units": set(), "entities": set(),
    }
    corpora["hosts"], corpora["retired"] = mod.load_declared_hosts(repo)
    corpora["units"] = mod.load_declared_units(repo)
    corpora["entities"] = mod.load_declared_entities(repo)
    if args.live:
        corpora["live_hosts"] = mod.load_live_hosts()

    days = freshness_days(repo)
    today = datetime.date.today()
    stamp = today.isoformat()
    run_at = (datetime.datetime.now()
              .strftime("%Y-%m-%d %H:%M"))

    cards_dir = repo / CARDS_REL
    flagged = []
    live_cards = 0
    for f in sorted(cards_dir.glob("*.yml")):
        data, err = mod.load_card(f)
        if data is None:
            continue
        col = str(data.get("column") or "")
        if col not in mod.LIVE_COLUMNS:
            continue
        live_cards += 1
        if is_flagged(data, mod, days, today):
            flagged.append((f, data))

    stats = {"live_cards": live_cards, "flagged": len(flagged),
             "refs": 0, "ok": 0, "stale": 0, "missing": 0,
             "verdict_ok": 0, "verdict_bad": 0, "failed": 0,
             "posted": 0}
    triage = []
    pending = []  # (cid, comment text) in flagged order

    # Verify every flagged card — corpora are already built, so the
    # per-card resolve is cheap; --limit caps POSTs, not verification,
    # so stats and the triage list stay complete either way.
    for path, data in flagged:
        res = mod.verify_card(data, corpora)
        cid = str(data.get("id") or path.stem)
        for r in res["refs"]:
            stats["refs"] += 1
            if r["verdict"] == "ok":
                stats["ok"] += 1
            elif r["verdict"] == "missing":
                stats["missing"] += 1
            else:
                stats["stale"] += 1
        if res["verdict"] == "ok":
            stats["verdict_ok"] += 1
        else:
            stats["verdict_bad"] += 1
            bad = [r for r in res["refs"] if r["verdict"] != "ok"]
            detail = "; ".join(
                f"{r['kind']} {r['ref']} ({r['verdict']})"
                for r in bad[:3])
            triage.append({"id": cid, "verdict": res["verdict"],
                           "detail": detail})
        pending.append((cid, evidence_comment(cid, data, res, stamp)))

    targets = pending[: args.limit] if args.limit else pending
    transport_failures = 0
    for i, (cid, text) in enumerate(targets):
        if args.dry_run:
            print(f"--- {cid}")
            print(text)
            continue
        if i:
            time.sleep(POST_DELAY)
        ok, msg = comment(cid, text)
        if ok:
            stats["posted"] += 1
        else:
            stats["failed"] += 1
            sys.stderr.write(f"spec-refs-sweep: comment {cid} failed: "
                             f"{msg}\n")
            if msg.startswith("http 0:"):
                transport_failures += 1
                if transport_failures >= 3:
                    sys.stderr.write("spec-refs-sweep: board-api "
                                     "unreachable — aborting\n")
                    break
            else:
                transport_failures = 0

    # Cards beyond --limit still count toward the flagged total but get
    # no evidence this run — note it in the summary.
    skipped = len(pending) - len(targets)
    if skipped > 0:
        stats["skipped"] = skipped

    summary = summary_comment(run_at, repo, stats, triage)
    if args.dry_run:
        print("\n=== digest summary ===")
        print(summary)
        print(f"\n(dry-run: {len(targets)} comment(s) shown, "
              f"{skipped} over --limit)")
        return 0

    time.sleep(POST_DELAY)
    if not ensure_digest_card():
        sys.stderr.write("spec-refs-sweep: digest card unavailable — "
                         "summary not posted\n")
        return 1
    ok, msg = comment(DIGEST_CARD, summary)
    if not ok:
        sys.stderr.write(f"spec-refs-sweep: summary post failed: {msg}\n")
        return 1

    print(f"spec-refs-sweep {run_at}: {stats['flagged']} flagged, "
          f"{stats['posted']} evidence comments, "
          f"{stats['failed']} failed, summary -> {DIGEST_CARD}")
    if stats["failed"] and not stats["posted"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
