#!/usr/bin/env python3
"""gmail-netdata-digest — day/week/month/year digest of Netdata Cloud alert mail.

Card netdata-mail-digest-lane (ref OPS-1733). Netdata Cloud alert mail
(no-reply@netdata.cloud) is filed to the Archive/Monitoring/Netdata
label by gmail-mail-watch (15m, unread), the hourly
gmail-netdata-hygiene job on idc03 (all mail) and the
gmail-mail-archive short fuse (~1d, backstop). This job, run daily on
idc03, drains that label:

  ingest   parse each unlabeled message (format=metadata — subject
           carries transition/desc/value/host, transition carries
           severity): host, alert class, transition -> per-day stats
           buckets in state. Messages already in state.pending or
           carrying a Netdata/Digested-* marker are skipped
           (idempotent re-runs).
  day      every run with pending mail -> deterministic summary of the
           pending batch (counts by host / alert class / transitions,
           repeat-alert storms collapsed)
  week     Sundays (catch-up when >7d since last send) -> rollup of the
           last 7d of daily stats
  month    1st of month (catch-up when >40d) -> rollup of last 30d
  year     Jan 1 (catch-up when >400d) -> rollup of last 365d

Rollups read the persisted daily stats, NOT raw mail — raw messages
are trashed after the day digest, so the stats store is the only place
a week-old alert still exists. "State survives restarts" is literal:
state.json carries pending entries + daily buckets + per-cadence
last-sent dates + per-window delivered channels.

Delivery: BOTH a self-email via `scripts/gmail.py mail-send` (gmail.send
scope already consented) AND a board_notify tg push (ada-tg-relay
127.0.0.1:8911 loopback — unit env sets BOARD_NOTIFY_CHANNEL=tg +
BOARD_NOTIFY_TG_CHAT_ID). Channels are tracked independently per
cadence-window: a failed channel retries next run without duplicating
the one that already landed.

After the day digest is fully delivered: pending messages get the
Netdata/Digested-<cadence> marker labels for every cadence sent this
run whose window covers them, then move to Trash (batchModify
addLabelIds TRASH, per-message /trash fallback — 30-day Gmail recovery
window). Rollup cadences are stats-only: nothing left to mark or trash.

State: ~/.local/state/gmail-netdata-digest/state.json
Off switch: touch ~/.config/gmail-netdata-digest.off
flock: /tmp/gmail-netdata-digest.lock

Env: CHABA_REPO, GMAIL_PY, NETDATA_DIGEST_STATE, NETDATA_DIGEST_OFF_FILE,
     NETDATA_DIGEST_LOCK, NETDATA_DIGEST_TO (default: token profile
     emailAddress), NETDATA_DIGEST_LABEL (Archive/Monitoring/Netdata),
     NETDATA_DIGEST_INGEST_CAP (2000), NETDATA_DIGEST_STORM_MIN (5),
     BOARD_NOTIFY_* (channel env from the systemd unit).

Usage:
  gmail-netdata-digest.py --dry-run            # ingest + render, no writes/sends
  gmail-netdata-digest.py                      # job mode
  gmail-netdata-digest.py --cadence week --dry-run   # render one cadence only
"""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
STATE = Path(os.environ.get(
    "NETDATA_DIGEST_STATE",
    HOME / ".local/state/gmail-netdata-digest/state.json"))
OFF_FILE = Path(os.environ.get(
    "NETDATA_DIGEST_OFF_FILE",
    HOME / ".config/gmail-netdata-digest.off"))
LOCK_FILE = os.environ.get(
    "NETDATA_DIGEST_LOCK", "/tmp/gmail-netdata-digest.lock")
LABEL = os.environ.get(
    "NETDATA_DIGEST_LABEL", "Archive/Monitoring/Netdata")
INGEST_CAP = int(os.environ.get("NETDATA_DIGEST_INGEST_CAP", "2000"))
STORM_MIN = int(os.environ.get("NETDATA_DIGEST_STORM_MIN", "5"))
MAX_LINES = 60
SUBPROCESS_TIMEOUT = 120
CHUNK = 500
DIGEST_TO = os.environ.get("NETDATA_DIGEST_TO", "")

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

sys.path.insert(0, str(Path(__file__).resolve().parent / ".." / "board"))
import board_notify  # noqa: E402

CADENCES = ("day", "week", "month", "year")
WINDOW_DAYS = {"week": 7, "month": 30, "year": 365}
# catch-up fuse: a missed calendar slot still fires after this many days
CATCHUP_DAYS = {"week": 7, "month": 40, "year": 400}
MAX_PENDING = 20000
MAX_DAILY_DAYS = 400
MAX_CHANNEL_KEYS = 60

SUBJECT_RE = re.compile(
    r"^(?P<trans>[^,]+),\s*(?P<desc>.*?)\s*=\s*(?P<val>.*?),\s*"
    r"on\s+(?P<host>\S+)\s*$")
ALERT_RE = re.compile(r"^Alert\s*:\s*(\S+)\s*$", re.M)
SEVERITY_RE = re.compile(r"^Severity\s*:\s*(\S+)\s*$", re.M)

# transitions that mean "alert still firing" at window end
OPEN_TRANS = ("raised", "demoted", "escalated")


def headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def parse_mail_date(hdr):
    """Date header -> aware datetime (UTC fallback = now)."""
    try:
        dt = parsedate_to_datetime(hdr or "")
        if dt is not None:
            return dt.astimezone()
    except Exception:
        pass
    return datetime.now().astimezone()


def classify_transition(text):
    t = (text or "").strip().lower()
    if t.startswith("recovered"):
        return "recovered"
    if t.startswith("demoted"):
        return "demoted"
    if t.startswith("escalated"):
        return "escalated"
    if t.startswith("raised"):
        return "raised"
    return "other"


def sev_from_trans(text):
    """Severity hinted by the subject transition when the body isn't
    fetched (metadata-only ingest)."""
    t = (text or "").lower()
    if "critical" in t:
        return "critical"
    if "warning" in t:
        return "warning"
    if t.startswith("recovered"):
        return "clear"
    return ""


def parse_msg(msg):
    """Gmail message (metadata or full format) -> alert record.
    Metadata suffices: subject carries transition/desc/value/host and
    the transition word carries the severity — body fields (Alert name,
    Severity) are only used when a full-format message is passed."""
    hdrs = headers_of(msg)
    subj = hdrs.get("subject") or ""
    m = SUBJECT_RE.match(subj)
    if m:
        trans_raw = m.group("trans").strip()
        desc = m.group("desc").strip()
        host = m.group("host").strip()
    else:
        trans_raw, desc, host = "", subj.strip(), "?"
    body = ""
    try:
        body = gmail.body_text(msg.get("payload", {})) or ""
    except Exception:
        pass
    am = ALERT_RE.search(body)
    sm = SEVERITY_RE.search(body)
    cls = (am.group(1) if am else desc) or subj[:60] or "?"
    return {
        "id": msg.get("id"),
        "date": hdrs.get("date", "")[:31],
        "dt": parse_mail_date(hdrs.get("date", "")),
        "host": host,
        "cls": cls,
        "desc": desc or cls,
        "trans": classify_transition(trans_raw),
        "sev": (sm.group(1).lower() if sm
                else sev_from_trans(trans_raw)),
    }


def load_state():
    try:
        st = json.loads(STATE.read_text())
        if isinstance(st, dict):
            return st
    except Exception:
        pass
    return {"pending": [], "daily": {}, "last_sent": {}, "channels": {}}


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    # bound state growth
    pend = state.get("pending") or []
    if len(pend) > MAX_PENDING:
        state["pending"] = pend[-MAX_PENDING:]
    daily = state.get("daily") or {}
    if len(daily) > MAX_DAILY_DAYS:
        for k in sorted(daily)[:-MAX_DAILY_DAYS]:
            daily.pop(k, None)
    ch = state.get("channels") or {}
    if len(ch) > MAX_CHANNEL_KEYS:
        for k in sorted(ch)[:-MAX_CHANNEL_KEYS]:
            ch.pop(k, None)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    tmp.replace(STATE)


def list_label_msgs():
    """message stubs under the digest label (trashed mail excluded by
    the API default)."""
    return gmail.api_list(
        "messages", {"q": f'label:"{LABEL}"'}, max_items=INGEST_CAP)


def fetch_meta(mid):
    """metadata-format GET — From/Subject/Date is all the digest needs;
    full format costs ~5x the quota units (learned on the 1146-msg
    backfill: per-minute cap saturated, fetches 403'd)."""
    try:
        return gmail.api("GET", f"messages/{mid}", {
            "format": "metadata",
            "metadataHeaders": ["From", "Subject", "Date"]})
    except SystemExit as e:
        print(f"gmail-netdata-digest: fetch {mid} failed: {e}",
              file=sys.stderr)
        return None


def ingest(state):
    """Parse unlabeled label mail into stats + pending. Returns
    (new_records, straggler_ids)."""
    stubs = list_label_msgs()
    pending_ids = {p.get("id") for p in state.get("pending", [])}
    todo, have_marker = [], []
    for s in stubs:
        mid = s.get("id")
        if not mid or mid in pending_ids:
            continue
        todo.append(mid)
    if not todo:
        return [], []

    def one(mid):
        m = fetch_meta(mid)
        time.sleep(0.05)  # quota pacing
        if not m:
            return None, None
        labs = m.get("labelIds") or []
        if any(str(l).startswith("Netdata/Digested-") for l in labs):
            return None, mid
        return parse_msg(m), None

    records, stragglers = [], []
    done_n = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for rec, stray in ex.map(one, todo):
            done_n += 1
            if done_n % 200 == 0:
                print(f"  ingest {done_n}/{len(todo)}", flush=True)
            if rec:
                records.append(rec)
            if stray:
                stragglers.append(stray)
    return records, stragglers


def day_key(dt):
    return dt.astimezone().date().isoformat()


def add_to_daily(state, rec):
    d = day_key(rec["dt"])
    bucket = state.setdefault("daily", {}).setdefault(d, {
        "n": 0, "hosts": {}, "trans": {}, "pairs": {}})
    bucket["n"] += 1
    bucket["hosts"][rec["host"]] = bucket["hosts"].get(rec["host"], 0) + 1
    tr = bucket["trans"]
    tr[rec["trans"]] = tr.get(rec["trans"], 0) + 1
    pk = f"{rec['host']}|{rec['cls']}"
    pair = bucket["pairs"].setdefault(pk, {
        "n": 0, "desc": rec["desc"], "trans": {},
        "first": rec["dt"].isoformat(), "last": rec["dt"].isoformat(),
        "last_trans": rec["trans"]})
    pair["n"] += 1
    pair["trans"][rec["trans"]] = pair["trans"].get(rec["trans"], 0) + 1
    iso = rec["dt"].isoformat()
    if iso < pair["first"]:
        pair["first"] = iso
    if iso >= pair["last"]:
        pair["last"] = iso
        pair["last_trans"] = rec["trans"]


def merge_bucket(dst, src):
    """Merge one daily bucket into an aggregate (same shape)."""
    dst["n"] += src.get("n", 0)
    for h, n in (src.get("hosts") or {}).items():
        dst["hosts"][h] = dst["hosts"].get(h, 0) + n
    for t, n in (src.get("trans") or {}).items():
        dst["trans"][t] = dst["trans"].get(t, 0) + n
    for pk, sp in (src.get("pairs") or {}).items():
        dp = dst["pairs"].setdefault(pk, {
            "n": 0, "desc": sp.get("desc", pk), "trans": {},
            "first": sp.get("first", ""), "last": sp.get("last", ""),
            "last_trans": sp.get("last_trans", "other")})
        dp["n"] += sp.get("n", 0)
        for t, n in (sp.get("trans") or {}).items():
            dp["trans"][t] = dp["trans"].get(t, 0) + n
        if sp.get("first") and (not dp["first"] or sp["first"] < dp["first"]):
            dp["first"] = sp["first"]
        if sp.get("last") and sp["last"] > dp["last"]:
            dp["last"] = sp["last"]
            dp["last_trans"] = sp.get("last_trans", "other")


def empty_agg():
    return {"n": 0, "hosts": {}, "trans": {}, "pairs": {}}


def aggregate(state, days):
    """Merge daily buckets whose date is within the last `days` days
    (inclusive of today)."""
    agg = empty_agg()
    today = date.today()
    cutoff = (today - timedelta(days=days - 1)).isoformat()
    for d, bucket in sorted((state.get("daily") or {}).items()):
        if d >= cutoff:
            merge_bucket(agg, bucket)
    return agg


def aggregate_pending(pending):
    """Same aggregate shape built straight from pending entries (day
    digest — covers the unprocessed batch, whenever it arrived)."""
    agg = empty_agg()
    for p in pending:
        try:
            dt = datetime.fromisoformat(p["dt"])
        except Exception:
            continue
        rec = {"host": p.get("host", "?"), "cls": p.get("cls", "?"),
               "desc": p.get("desc") or p.get("cls", "?"),
               "trans": p.get("trans", "other"), "dt": dt}
        # reuse add_to_daily on a scratch state? cheaper: inline merge
        agg["n"] += 1
        agg["hosts"][rec["host"]] = agg["hosts"].get(rec["host"], 0) + 1
        agg["trans"][rec["trans"]] = agg["trans"].get(rec["trans"], 0) + 1
        pk = f"{rec['host']}|{rec['cls']}"
        pair = agg["pairs"].setdefault(pk, {
            "n": 0, "desc": rec["desc"], "trans": {},
            "first": rec["dt"].isoformat(), "last": rec["dt"].isoformat(),
            "last_trans": rec["trans"]})
        pair["n"] += 1
        pair["trans"][rec["trans"]] = pair["trans"].get(rec["trans"], 0) + 1
        iso = rec["dt"].isoformat()
        if iso < pair["first"]:
            pair["first"] = iso
        if iso >= pair["last"]:
            pair["last"] = iso
            pair["last_trans"] = rec["trans"]
    return agg


def fmt_ts(iso):
    try:
        return datetime.fromisoformat(iso).astimezone().strftime(
            "%m-%d %H:%M")
    except Exception:
        return (iso or "?")[:16]


def render_digest(title, agg, span_note=""):
    """Deterministic digest body — counts by host/class, transitions,
    collapsed repeat storms, still-open alerts."""
    lines = [title]
    if span_note:
        lines.append(span_note)
    n = agg["n"]
    if not n:
        lines.append("No alerts in window.")
        return "\n".join(lines)
    tr = agg["trans"]
    lines.append(
        f"{n} alerts · {len(agg['hosts'])} hosts · "
        f"raised {tr.get('raised', 0)} / escalated {tr.get('escalated', 0)}"
        f" / demoted {tr.get('demoted', 0)}"
        f" / recovered {tr.get('recovered', 0)}"
        + (f" / other {tr['other']}" if tr.get("other") else ""))

    hosts = sorted(agg["hosts"].items(), key=lambda kv: -kv[1])
    lines.append("Hosts: " + " · ".join(f"{h} {c}" for h, c in hosts))

    # by class: sum pairs grouped by cls
    by_cls = {}
    for pk, p in agg["pairs"].items():
        cls = pk.split("|", 1)[1] if "|" in pk else pk
        c = by_cls.setdefault(cls, {"n": 0, "desc": p.get("desc", cls)})
        c["n"] += p["n"]
    top_cls = sorted(by_cls.items(), key=lambda kv: -kv[1]["n"])[:12]
    lines.append("Classes: " + " · ".join(
        f"{v['desc'][:38]} {v['n']}" for _, v in top_cls))

    # collapsed storms: pairs with repeats
    pairs = sorted(agg["pairs"].items(), key=lambda kv: -kv[1]["n"])
    storms = [(pk, p) for pk, p in pairs if p["n"] >= STORM_MIN]
    if storms:
        lines.append(f"\nStorms (collapsed, >={STORM_MIN}x):")
        for pk, p in storms[:8]:
            host, cls = pk.split("|", 1) if "|" in pk else ("?", pk)
            pt = p.get("trans") or {}
            tstr = "/".join(f"{k}:{v}" for k, v in
                            sorted(pt.items(), key=lambda kv: -kv[1])[:3])
            lines.append(
                f"  {host} · {p.get('desc', cls)[:52]} — {p['n']}x "
                f"({fmt_ts(p.get('first'))}→{fmt_ts(p.get('last'))}"
                + (f", {tstr}" if tstr else "") + ")")
        if len(storms) > 8:
            lines.append(f"  … +{len(storms) - 8} more storms")

    # still-open: last transition raised/demoted/escalated
    open_pairs = [(pk, p) for pk, p in pairs
                  if p.get("last_trans") in OPEN_TRANS]
    if open_pairs:
        lines.append("\nStill open at window end:")
        for pk, p in open_pairs[:8]:
            host, cls = pk.split("|", 1) if "|" in pk else ("?", pk)
            lines.append(
                f"  {host} · {p.get('desc', cls)[:52]} "
                f"({p['n']}x, last {p.get('last_trans')} "
                f"{fmt_ts(p.get('last'))})")
        if len(open_pairs) > 8:
            lines.append(f"  … +{len(open_pairs) - 8} more")
    return "\n".join(lines)


def period_key(cad, now):
    if cad == "day":
        return now.date().isoformat()
    if cad == "week":
        iso = now.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    if cad == "month":
        return now.strftime("%Y-%m")
    return str(now.year)


def cadence_due(cad, now, state):
    """Calendar gate + catch-up fuse."""
    last = (state.get("last_sent") or {}).get(cad)
    today = now.date()
    if cad == "day":
        return bool(state.get("pending"))
    if cad == "week":
        if now.weekday() == 6:
            return True
        return last is None or (today - date.fromisoformat(last)).days \
            >= CATCHUP_DAYS["week"]
    if cad == "month":
        if now.day == 1:
            return True
        return last is None or (today - date.fromisoformat(last)).days \
            >= CATCHUP_DAYS["month"]
    if cad == "year":
        if now.month == 1 and now.day == 1:
            return True
        return last is None or (today - date.fromisoformat(last)).days \
            >= CATCHUP_DAYS["year"]
    return False


def build_digest(cad, now, state):
    """-> (title, body, span_note, n_alerts) for one cadence."""
    today = now.date().isoformat()
    if cad == "day":
        pending = state.get("pending") or []
        agg = aggregate_pending(pending)
        if pending:
            dates = sorted(p.get("dt", "")[:10] for p in pending)
            span = f"covers {dates[0]} → {dates[-1]}"
        else:
            span = "no unprocessed mail"
        title = f"Netdata alerts — day {today}: {agg['n']} alerts"
        body = render_digest(title, agg, span)
        return title, body, span, agg["n"]
    days = WINDOW_DAYS[cad]
    agg = aggregate(state, days)
    label = {"week": "week", "month": "month", "year": "year"}[cad]
    span = f"last {days}d ({(now.date() - timedelta(days=days - 1)).isoformat()} → {today})"
    title = f"Netdata alerts — {label} rollup: {agg['n']} alerts ({span})"
    body = render_digest(title, agg, span)
    return title, body, span, agg["n"]


def send_email(title, body, workdir):
    to = DIGEST_TO
    if not to:
        try:
            to = gmail.api("GET", "profile").get("emailAddress", "")
        except SystemExit as e:
            print(f"gmail-netdata-digest: profile fetch failed: {e}",
                  file=sys.stderr)
            return False
    if not to:
        print("gmail-netdata-digest: no recipient", file=sys.stderr)
        return False
    bf = Path(workdir) / "digest-body.txt"
    bf.write_text(body)
    try:
        subprocess.run(
            [sys.executable, str(GMAIL_PY), "mail-send",
             "--to", to, "--subject", title, "--body-file", str(bf)],
            check=True, capture_output=True, text=True,
            timeout=SUBPROCESS_TIMEOUT)
        return True
    except Exception as e:
        print(f"gmail-netdata-digest: mail-send failed: {e}",
              file=sys.stderr)
        return False


def send_tg(title, body):
    # relay truncates at 3500 — keep the tail (storms/open) intact by
    # cutting the middle classes line if needed
    if len(body) > 3400:
        body = body[:2000] + "\n…\n" + body[-1300:]
    return board_notify.send(title, body, channel="tg")


def ensure_marker_labels(names):
    existing = {l["name"]: l["id"]
                for l in gmail.api("GET", "labels").get("labels", [])}
    for n in names:
        if n not in existing:
            r = gmail.api("POST", "labels", body={
                "name": n,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show"})
            existing[n] = r["id"]
    return existing


def apply_markers(ids, cadences):
    """Netdata/Digested-<cad> labels for each sent cadence."""
    if not ids or not cadences:
        return True
    names = [f"Netdata/Digested-{c}" for c in cadences]
    try:
        lids = [ensure_marker_labels(names)[n] for n in names]
    except SystemExit as e:
        print(f"gmail-netdata-digest: marker label create failed: {e}",
              file=sys.stderr)
        return False
    ok = True
    for i in range(0, len(ids), CHUNK):
        chunk = ids[i:i + CHUNK]
        try:
            gmail.api("POST", "messages/batchModify", body={
                "ids": chunk, "addLabelIds": lids})
        except SystemExit as e:
            print(f"gmail-netdata-digest: marker apply failed: {e}",
                  file=sys.stderr)
            ok = False
        time.sleep(0.4)
    return ok


def trash_ids(ids):
    """Move to Trash — batchModify addLabelIds TRASH (bulk), per-message
    /trash fallback per chunk. Returns set of trashed ids."""
    trashed = set()
    for i in range(0, len(ids), CHUNK):
        chunk = ids[i:i + CHUNK]
        try:
            gmail.api("POST", "messages/batchModify", body={
                "ids": chunk, "addLabelIds": ["TRASH"]})
            trashed.update(chunk)
        except SystemExit as e:
            print(f"gmail-netdata-digest: batch trash failed ({e}); "
                  "per-message fallback", file=sys.stderr)
            for mid in chunk:
                try:
                    gmail.api("POST", f"messages/{mid}/trash")
                    trashed.add(mid)
                except SystemExit as e2:
                    print(f"gmail-netdata-digest: trash {mid} failed: "
                          f"{e2}", file=sys.stderr)
                time.sleep(0.2)
        time.sleep(0.4)
    return trashed


def markers_for(p, sent_cads, now):
    """Marker cadences whose window covers this pending message."""
    out = []
    try:
        dt = datetime.fromisoformat(p.get("dt", ""))
    except Exception:
        dt = now
    for cad in sent_cads:
        if cad == "day":
            out.append(cad)
            continue
        if (now.date() - dt.date()).days < WINDOW_DAYS[cad]:
            out.append(cad)
    return out


def main():
    # MIGRATED (card digest-engine-multi-source, tenant 3): this job now
    # runs as digest-engine source `netdata-mail`
    # (scripts/ops/digest_sources/netdata_mail.py) which reuses the
    # functions above. Delegate so manual runs share the engine's
    # flock, ~/.local/state/digest-engine/ state and dual-channel
    # delivery — the code below is kept as the inert reference impl.
    os.execv(sys.executable, [
        sys.executable,
        str(Path(__file__).resolve().parent / "digest-engine.py"),
        "--source", "netdata-mail", *sys.argv[1:]])
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--cadence", choices=CADENCES, default=None,
                    help="restrict to one cadence (bypasses due gate)")
    args = ap.parse_args()

    if OFF_FILE.exists():
        print(f"off switch present: {OFF_FILE} — exiting")
        return 0
    if not GMAIL_PY.is_file():
        print(f"gmail.py not found at {GMAIL_PY}", file=sys.stderr)
        return 1

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another digest run holds the lock — exiting")
        return 0

    now = datetime.now().astimezone()
    state = load_state()

    # ---- ingest -----------------------------------------------------
    records, stragglers = ingest(state)
    pend = state.setdefault("pending", [])
    known = {p.get("id") for p in pend}
    added = 0
    for rec in records:
        if not rec.get("id") or rec["id"] in known:
            continue
        add_to_daily(state, rec)
        pend.append({
            "id": rec["id"], "dt": rec["dt"].isoformat(),
            "host": rec["host"], "cls": rec["cls"],
            "desc": rec["desc"], "trans": rec["trans"],
            "sev": rec["sev"]})
        known.add(rec["id"])
        added += 1
    print(f"ingest: {len(records)} parsed ({added} new pending), "
          f"{len(stragglers)} already-marked stragglers, "
          f"pending total {len(pend)}")

    # ---- due cadences ------------------------------------------------
    if args.cadence:
        due = [args.cadence]
    else:
        due = [c for c in CADENCES if cadence_due(c, now, state)]
    print(f"due cadences: {due or 'none'}")

    # stragglers already carry a Digested-* marker (digested earlier,
    # trash failed) — safe to trash any run, independent of sends.
    trashed_strays = set()
    if stragglers and not args.dry_run:
        trashed_strays = trash_ids(stragglers)
        if len(trashed_strays) < len(stragglers):
            print(f"gmail-netdata-digest: {len(stragglers) - len(trashed_strays)}"
                  " stragglers failed trash — retry next run",
                  file=sys.stderr)

    if not due:
        state["last_run"] = now.isoformat()
        if not args.dry_run:
            save_state(state)
        if args.dry_run:
            print("\nDRY-RUN — no sends, no marks, no trash, no state save.")
        return 0

    # ---- deliver -----------------------------------------------------
    workdir = Path("/tmp")
    sent_cads = []          # cadences fully delivered this run
    failed = []
    channels = state.setdefault("channels", {})
    for cad in due:
        key = f"{cad}|{period_key(cad, now)}"
        done = set(channels.get(key) or [])
        title, body, span, n_alerts = build_digest(cad, now, state)
        print(f"--- {cad} ({key}) {span}\n{body[:600]}"
              + ("…" if len(body) > 600 else ""))
        if args.dry_run:
            continue
        # empty rollups are noise — mark the window processed, send nothing
        if cad != "day" and n_alerts == 0:
            state.setdefault("last_sent", {})[cad] = \
                now.date().isoformat()
            print(f"  {cad}: 0 alerts in window — skipped (no send)")
            continue
        for chan, fn in (("email", lambda: send_email(title, body, workdir)),
                         ("tg", lambda: send_tg(title, body))):
            if chan in done:
                continue
            if fn():
                done.add(chan)
                channels[key] = sorted(done)
                print(f"  {chan}: sent")
            else:
                failed.append(f"{cad}/{chan}")
                print(f"  {chan}: FAILED", file=sys.stderr)
        if len(done) == 2:
            sent_cads.append(cad)
            state.setdefault("last_sent", {})[cad] = now.date().isoformat()

    if args.dry_run:
        print("\nDRY-RUN — no sends, no marks, no trash, no state save.")
        return 0

    # ---- mark + trash (day owns the raw-mail lifecycle) --------------
    day_ok = "day" in sent_cads
    pend_ids = [p["id"] for p in pend if p.get("id")]
    trashed = set(trashed_strays)

    if day_ok and pend_ids:
        # markers: every sent cadence whose window covers the message
        by_cad = {}
        for p in pend:
            for cad in markers_for(p, sent_cads, now):
                by_cad.setdefault(cad, []).append(p["id"])
        marked_ok = True
        for cad, ids in by_cad.items():
            if not apply_markers(ids, [cad]):
                marked_ok = False
        trashed |= trash_ids(pend_ids)
        if not marked_ok:
            print("gmail-netdata-digest: marker apply incomplete — "
                  "mail still trashed (30d recovery)", file=sys.stderr)
        remaining = [p for p in pend
                     if p.get("id") not in trashed]
        if remaining:
            print(f"gmail-netdata-digest: {len(remaining)} pending "
                  "messages failed trash — kept for retry",
                  file=sys.stderr)
            state["pending"] = remaining
        else:
            state["pending"] = []
        print(f"day digest delivered: marked+trashed "
              f"{len(trashed & set(pend_ids))}/{len(pend_ids)} pending")
    elif pend_ids and not day_ok:
        print(f"{len(pend_ids)} pending messages await day "
              "digest delivery before trash")

    state["last_run"] = now.isoformat()
    save_state(state)

    if failed:
        print(f"gmail-netdata-digest: FAILED channels: {failed} — "
              "retry next run", file=sys.stderr)
        return 1
    print(f"gmail-netdata-digest: done "
          f"(ingested +{added}, sent {sent_cads or 'none'}, "
          f"pending {len(state.get('pending', []))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
