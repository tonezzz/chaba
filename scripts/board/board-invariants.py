#!/usr/bin/env python3
"""board-invariants — periodic checks that the board tells the truth.

Catches the wound classes that keep recurring (see ssot.repeat-asks.yml):

  R1  open Tony-facing request with <2 options — a buttonless ask
      (decision-buttons class; board-api guards new writes, this is the
      YAML-bypass + legacy-card catch)
  R2  request whose `suggested` is not among its options — the renderer
      can't mark the recommendation, Tony gets no ★
  R3  duplicate OPEN requests on one card — the merge-sweep dedup
      bypass class (differing request ids, same ask)
  V1  card in done/verified declaring `verify:` but no `[verify]`
      comm — guaranteed lifecycle bounce the next pass
  S1  action.status == running but the card's own trail went quiet
      >24h ago — stale claim; the runner report-back died
      (the 2026-10-15 parked-doing wave: 4 of these at once)
  S2  column=doing, no action block, last comm older than DOING_STALE_D
      — a parked card squatting in the active column
  Q1  action.status == queued but action.type != dispatch — kanban-
      dispatch can never claim it, so the card starves silently
      (queue-type-starvation-guard; 2026-10-13 zombie-sweep found 6
      queued for days with zero claims). Flagged after QUEUED_STARVE_H.
  R4  request option dict with an `action:` outside
      queue|retry|close|hold|none, or missing id/label/v/d — the
      answer would dead-letter (answer-sweep can't execute it).
      YAML-bypass catch for the /request door validation (KNB-0180).
  D1  blocked_by target resolves to no card in cards/ or cards/archive/
      — dead config at best; pre-KNB-2104 it silently starved the
      dependent forever (runner-agent read a missing blocker as
      unreleased with no comms). Scoped to backlog/doing — the claim
      queue where the gate actually bites.
  A1  action.status == queued, live column, spec/brief/action cites
      live infra, but no valid `ansible:` disposition — the
      ansible-first gate (OPS-3150) holds it in strict mode; this
      class keeps YAML-bypass writes visible.
  A2  count-only companion to A1: every OTHER live card missing the
      `ansible:` disposition — the pre-gate backlog debt that stays
      invisible until each card queues. One summary finding, not a
      per-card list.

Read-only by design: prints findings; --alert writes one focus-inbox
file per violation class with findings (deduped by filename, so a
persistent violation doesn't spam). --strict exits 1 when findings
exist (CI gate use). No auto-fixes — the point is surfacing, not
guessing.

Usage: board-invariants.py [--alert] [--strict] [--card-dir DIR]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io
import dispatch_repos as dr

def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "lib"))
try:
    from inbox_door import emit_doc, local_writable
except ImportError:
    def local_writable(repo):  # noqa: ANN001
        return True

    def emit_doc(doc, **kw):  # noqa: ANN001, ANN003
        return "api-failed"

CARD_DIR = REPO / "docs/ssot/kanban/cards"
INBOX = REPO / "docs/ssot/focus-inbox"

# A1/A2 trend history for the fleet-status digest (OPS-3150 follow-up):
# every real-board scan appends {at,a1,a2}; fleet-status.py reads the
# tail. --card-dir runs are tests/experiments and never record.
GATE_HISTORY = (Path.home() / ".local/state/board-invariants"
                / "gate-history.jsonl")
GATE_HISTORY_KEEP = 2000    # ~4h cadence -> ~11 months


def record_gate_history(finds: dict) -> None:
    """Append one {at,a1,a2} row. A2 is a single summary finding whose
    text leads with the count — parse it (works for both the Python
    and board-invariants-rs paths)."""
    try:
        a2 = 0
        for line in finds.get("A2") or []:
            m = re.match(r"\s*(\d+)", str(line))
            if m:
                a2 = int(m.group(1))
                break
        rec = {"at": dt.datetime.now(dt.timezone.utc)
               .isoformat(timespec="seconds"),
               "a1": len(finds.get("A1") or []), "a2": a2}
        GATE_HISTORY.parent.mkdir(parents=True, exist_ok=True)
        with GATE_HISTORY.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        lines = GATE_HISTORY.read_text(
            encoding="utf-8").splitlines()
        if len(lines) > GATE_HISTORY_KEEP:
            GATE_HISTORY.write_text(
                "\n".join(lines[-GATE_HISTORY_KEEP:]) + "\n",
                encoding="utf-8")
    except OSError:
        pass

DOING_STALE_D = 7
RUNNING_STALE_H = 24
QUEUED_STARVE_H = 24
# Mirrors lifecycle-check.py verify_gate: only `done` (not verified),
# only cards updated on/after the gate date, and ANY release-stage tag
# counts as evidence — not just [verify]. Keep these in sync.
VERIFY_GATE_AFTER = dt.datetime(2026, 10, 12)
VERIFY_EVIDENCE_RE = re.compile(
    r"\[\s*(verify|exp|alpha|beta|smoke|rc|prod)\s*\]", re.I)
# mirrors board-api.OPTION_ACTIONS / answer-sweep.ACTIONS (KNB-0180)
OPTION_ACTIONS = {"queue", "retry", "close", "hold", "none"}


def _ts(v):
    if isinstance(v, dt.datetime):
        return v.replace(tzinfo=None)
    if isinstance(v, dt.date):
        return dt.datetime(v.year, v.month, v.day)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(v)[:19], fmt)
        except ValueError:
            continue
    return None


def last_comm_at(card):
    ts = [_ts(m.get("at")) for m in (card.get("comms") or [])
          if isinstance(m, dict)]
    ts = [t for t in ts if t]
    return max(ts) if ts else None


def opt_labels(req):
    out = []
    for o in req.get("options") or []:
        out.append(o if isinstance(o, str) else str(o.get("id") or o.get("label") or ""))
    return [o for o in out if o]


def norm_ask(s):
    return re.sub(r"\W+", " ", str(s or "").lower()).strip()


# mirrors board-api._KEY_RE — top-level id:/ref: lines only (indented
# or '- id:' list entries don't match), yaml parse as fallback
_IDREF_RE = re.compile(r"^(?:id|ref)[ \t]*:[ \t]*['\"]?([^\s'\"#]+)",
                       re.M)


def _file_id_ref(path: Path) -> set:
    """Resolvable names for one card file: filename stem plus id:/ref:
    fields (text scan first — mirrors board-api._cand_id_ref — yaml
    only when the scan finds neither)."""
    out = {path.stem}
    try:
        text = path.read_text()
    except OSError:
        return out
    kv = _IDREF_RE.findall(text)
    if kv:
        out.update(kv)
        return out
    try:
        c = yaml.safe_load(text) or {}
    except Exception:
        return out
    if isinstance(c, dict):
        for k in ("id", "ref"):
            v = c.get(k)
            if v is not None:
                out.add(str(v))
    return out


def _blocked_by_targets() -> set:
    """Every name that resolves to a card on the board — live cards/
    plus cards/archive/, mirroring board-api card_path resolution
    (filename stem, then id:/ref: fields)."""
    known = set()
    for p in CARD_DIR.glob("*.yml"):
        known |= _file_id_ref(p)
    adir = CARD_DIR / "archive"
    if adir.is_dir():
        for p in adir.glob("*.yml"):
            known |= _file_id_ref(p)
    return known


def _rust_bin():
    env = os.environ.get("BOARD_INVARIANTS_RS")
    if env:
        return env
    import shutil
    found = shutil.which("board-invariants-rs")
    if found:
        return found
    target = REPO / "rust" / "board-scan"
    # dist/ holds the committed prebuilt binaries (also installed to
    # ~/.local/bin by sync-runner-tools) — present in every checkout the
    # moment repo-sync lands, no cargo build needed.
    dist_bin = target / "dist" / "board-invariants-rs"
    if dist_bin.exists():
        return str(dist_bin)
    for profile in ("release", "debug"):
        for cand in sorted(target.glob(f"target/*/{profile}/board-invariants-rs")) + [
                target / "target" / profile / "board-invariants-rs"]:
            if cand.exists():
                return str(cand)
    return None


def _rust_finds():
    """All finding classes from board-invariants-rs --json (Rust does
    the YAML scan; this shim keeps --alert/--strict semantics in
    Python). Returns the finds dict or None — caller falls back to
    the pure-Python scan on any failure."""
    import json
    import subprocess
    if os.environ.get("BOARD_INVARIANTS_SCAN", "1").lower() in (
            "0", "off", "false"):
        return None
    binary = _rust_bin()
    if not binary:
        return None
    cmd = [binary, "--repo", str(REPO)]
    if CARD_DIR != REPO / "docs/ssot/kanban/cards":
        cmd += ["--card-dir", str(CARD_DIR)]
    cmd.append("--json")
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode != 0:
            return None
        doc = json.loads(r.stdout)
    except Exception:
        return None
    if not isinstance(doc, dict):
        return None
    keys = ("R1", "R2", "R3", "R4", "V1", "S1", "S2", "Q1", "D1",
            "A1", "A2")
    if not all(isinstance(doc.get(k), list) for k in keys):
        return None
    return {k: [str(i) for i in doc[k]] for k in keys}


def check_cards():
    finds = _rust_finds()
    if finds is not None:
        return finds
    return _check_cards_python()


def _check_cards_python():
    now = dt.datetime.now()
    finds = {k: [] for k in ("R1", "R2", "R3", "R4", "V1", "S1", "S2",
                             "Q1", "D1", "A1", "A2")}
    pending_bb = []  # (cid, blocked_by) — resolved after the card scan
    a2_count = 0     # A2: live non-queued cards missing ansible:
    for p in sorted(CARD_DIR.glob("*.yml")):
        try:
            c = yaml.safe_load(p.read_text()) or {}
        except Exception as e:
            finds["R1"].append(f"{p.name}: unreadable yaml ({e})")
            continue
        cid = c.get("id") or p.stem
        col = c.get("column")

        open_reqs = [r for r in (c.get("requests") or [])
                     if str(r.get("status") or "open") == "open"
                     and not r.get("answer")]
        asks = {}
        for r in open_reqs:
            opts = opt_labels(r)
            if len(opts) < 2:
                finds["R1"].append(
                    f"{cid}: open request {r.get('id')} has {len(opts)} option(s)")
            sug = r.get("suggested")
            if sug and str(sug) not in opts:
                finds["R2"].append(
                    f"{cid}: suggested '{sug}' not in options of {r.get('id')}")
            for o in r.get("options") or []:
                if isinstance(o, str):
                    continue
                if not isinstance(o, dict) or not any(
                        str(o.get(k) or "").strip()
                        for k in ("id", "label", "v", "d")):
                    finds["R4"].append(
                        f"{cid}: request {r.get('id')} option dict lacks "
                        "id/label/v/d")
                    continue
                act = str(o.get("action") or "").strip().lower()
                if act and act not in OPTION_ACTIONS:
                    finds["R4"].append(
                        f"{cid}: request {r.get('id')} option action "
                        f"{act!r} not in {sorted(OPTION_ACTIONS)}")
            asks.setdefault(norm_ask(r.get("ask")), []).append(r.get("id"))
        for k, ids in asks.items():
            if k and len(ids) > 1:
                finds["R3"].append(f"{cid}: {len(ids)} dup open requests {ids}")

        if col == "done" and str(c.get("verify") or "").strip():
            upd = _ts(c.get("updated"))
            if upd and upd >= VERIFY_GATE_AFTER:
                texts = [str(m.get("text") or "") if isinstance(m, dict)
                         else str(m) for m in (c.get("comms") or [])]
                if not any(VERIFY_EVIDENCE_RE.search(t) for t in texts):
                    finds["V1"].append(
                        f"{cid}: done+verify:, no evidence-tagged comm "
                        "— lifecycle will bounce")

        act = _act(c)
        last = last_comm_at(c)
        if act.get("status") == "running" and last:
            age_h = (now - last).total_seconds() / 3600
            if age_h > RUNNING_STALE_H:
                finds["S1"].append(
                    f"{cid}: action running but trail quiet {age_h/24:.1f}d "
                    f"(runner {act.get('runner') or '?'})")
        if col == "doing" and not act and last:
            age_d = (now - last).days
            if age_d > DOING_STALE_D:
                finds["S2"].append(
                    f"{cid}: doing, no action, last comm {age_d}d ago")
        if act.get("status") == "queued":
            why = _queue_block_reason(act)
            if not why and str(act.get("type") or "dispatch") \
                    != "dispatch":
                why = ("action.type=%r — kanban-dispatch claims "
                       "type=dispatch only" % (act.get("type"),))
            if why:
                upd = _ts(c.get("updated"))
                age_h = ((now - upd).total_seconds() / 3600
                         if upd else QUEUED_STARVE_H + 1)
                if age_h > QUEUED_STARVE_H:
                    finds["Q1"].append(
                        f"{cid}: queued {age_h/24:.1f}d but {why} "
                        "(starved)")

        # A1 (OPS-3150): a QUEUED card citing live infra with no
        # `ansible:` disposition — the ansible-first gate holds it in
        # strict mode and warns in warn mode; this class keeps the
        # debt visible on the board even for YAML-bypass writes that
        # skipped the board-api door warnings. Queued offenders are
        # A1; every OTHER live card missing the disposition counts
        # into A2 so the pre-gate backlog debt stays visible before
        # it stalls the queue at strict flip.
        agap = dr.ansible_disposition_gap(c)
        if agap:
            if col in ("backlog", "doing") and \
                    str(act.get("status") or "") == "queued":
                finds["A1"].append(f"{cid}: queued — {agap}")
            else:
                a2_count += 1

        # D1 collects here; resolution needs the whole-board index so
        # it runs once after the scan, and only when something carries
        # blocked_by (the archive walk is the expensive half).
        if col in ("backlog", "doing") and c.get("blocked_by"):
            pending_bb.append((cid, c.get("blocked_by")))
    if pending_bb:
        known = _blocked_by_targets()
        for cid, bid in pending_bb:
            vals = bid if isinstance(bid, list) else [bid]
            missing = []
            for v in vals:
                s = str(v or "").strip()
                if s and s not in known:
                    missing.append(s)
            if missing:
                finds["D1"].append(
                    f"{cid}: blocked_by {', '.join(missing)} resolves "
                    "to no card (cards/ or archive/)")
    if a2_count:
        finds["A2"].append(
            f"{a2_count} live cards cite infra without an `ansible:` "
            "disposition (queued offenders are class A1) — pre-gate "
            "backlog debt; each needs ansible: <playbook> or "
            "`na: <reason>` before KANBAN_ANSIBLE_GATE=strict")
    return finds


def _queue_block_reason(act: dict) -> str:
    """Why a queued card can never be claimed — the hard gates shared by
    board-api queue_wait_reason and runner-agent._claimable: manual
    executor/lane/type is Tony's hands, an unknown executor fails closed,
    and a type outside dispatch_repos.SERVED_TYPES has no unattended
    executor at all. '' when some runner contract might serve it."""
    ex = str(act.get("executor") or "").strip()
    ln = str(act.get("lane") or "").strip()
    typ = str(act.get("type") or "dispatch")
    if ex == "manual":
        return "action.executor=manual — Tony's hands"
    if ex and ex not in dr.EXECUTORS:
        return f"action.executor={ex!r} unknown — fail-closed"
    if ln == "manual":
        return "action.lane=manual — Tony's hands"
    if typ == "manual":
        return "action.type=manual — human-owned"
    if typ not in dr.SERVED_TYPES:
        return f"action.type={typ!r} — no unattended executor"
    return ""


def write_alerts(finds):
    """One inbox file per non-empty class — deduped by name so a
    persistent violation rewrites rather than stacks."""
    writable = local_writable(REPO)
    if writable:
        INBOX.mkdir(parents=True, exist_ok=True)
    names = {
        "R1": "buttonless-requests", "R2": "bad-suggested-option",
        "R3": "dup-open-requests", "R4": "bad-option-action",
        "V1": "done-missing-verify-evidence",
        "S1": "stale-running-claims", "S2": "parked-doing-claims",
        "Q1": "starved-queued-cards", "D1": "dangling-blocked-by",
        "A1": "missing-ansible-disposition",
        "A2": "ansible-disposition-backlog-debt",
    }
    today = dt.date.today().isoformat()
    wrote = []
    for code, items in finds.items():
        if not items:
            continue
        slug = names[code]
        body = "\n".join(f"  - {i}" for i in items[:25])
        doc = {
            "title": f"board invariant violation: {slug} ({len(items)})",
            "subtitle": f"board-invariants.py {today}",
            "icon": "alert",
            "focus": {
                "label": f"Fix board invariants: {slug}",
                "text": f"{len(items)} violation(s) of class {code} — "
                        f"see ssot.repeat-asks.yml for the wound class.\n{body}",
                "branch": "chaba",
                "priority": "medium",
                "status": "draft",
                "tags": ["kanban", "invariants", code.lower()],
            },
            "ownership": {"owner": "tony", "locked": False, "lock_reason": ""},
            "source": {"date": today},
        }
        if not writable:
            res = emit_doc(doc, session="board-invariants")
            wrote.append(f"inbox-api-{res}:{slug}")
            continue
        p = INBOX / f"invariant-{slug}.yml"
        card_io.atomic_write_text(p, yaml.safe_dump(
            doc, sort_keys=False, width=120))
        wrote.append(p.name)
    return wrote


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alert", action="store_true",
                    help="write focus-inbox files per violation class")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 when findings exist (CI gate)")
    ap.add_argument("--card-dir", type=Path, default=None)
    args = ap.parse_args()
    if args.card_dir:
        global CARD_DIR
        CARD_DIR = args.card_dir

    finds = check_cards()
    if args.card_dir is None:
        record_gate_history(finds)
    total = sum(len(v) for v in finds.values())
    for code, items in finds.items():
        mark = "FAIL" if items else "ok"
        print(f"[{mark}] {code}: {len(items)}")
        for i in items:
            print(f"      - {i}")
    if args.alert and total:
        for n in write_alerts(finds):
            print(f"alert -> {n}")
    print(f"board-invariants: {total} finding(s)")
    return 1 if (args.strict and total) else 0


if __name__ == "__main__":
    sys.exit(main())
