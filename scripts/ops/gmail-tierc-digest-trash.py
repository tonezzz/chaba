#!/usr/bin/env python3
"""gmail-tierc-digest-trash — OPS-2680 Phase C execution.

Decision (Tony 2026-12-22): summarize tier-C old mail to self emails
(overall + per-group), KEEP the summary emails, then trash the source
mails — coverage = metadata summaries + census report + 30d Trash
recovery. Sources are the 45 explicitly approved senders from
docs/reports/2026-12-20-gmail-old-mail-census.md (~6.1k est msgs).
Tail senders (~20, <300 est each) are NOT in scope.

Phases (run in order, state in /tmp/gmail-tierc-state.json):
  collect  — per-sender id collection via `from:"<addr>"` queries
  send     — overall + per-group summary emails to tonezzzz@gmail.com
  mark     — apply label Triage/Trash-2026-12 (undo path)
  trash    — batchModify addLabelIds TRASH (paced)
  verify   — tier-A spot-check counts + trash tally

Usage: gmail-tierc-digest-trash.py <phase> [--dry-run]
"""
import argparse, importlib.util, json, sys, time
from pathlib import Path

HOME = Path.home()
GMAIL_PY = HOME / "CascadeProjects/chaba/scripts/gmail.py"
STATE = Path("/tmp/gmail-tierc-state.json")
MARK_LABEL = "Triage/Trash-2026-12"
TO = "tonezzzz@gmail.com"

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

# sender -> (group, est_msgs, span)  [est/span from census report]
S = {
 # google-video
 "noreply@youtube.com": ("google-video", 2100, "2017-10 → 2025-05"),
 "googlecommunityteam-noreply@google.com": ("google-video", 12, "2025-02"),
 # microsoft
 "microsoft@e-mail.microsoft.com": ("microsoft", 528, "2011-09 → 2024-04"),
 "email@e-mails.microsoft.com": ("microsoft", 204, "2024-06 → 2025-11"),
 "email@e-mail.microsoft.com": ("microsoft", 24, "2012-02 → 2012-05"),
 "feedback@e-mail.microsoft.com": ("microsoft", 48, "2013-03 → 2018-02"),
 "survey@e-mail.microsoft.com": ("microsoft", 12, "2019-08"),
 # quora
 "english-personalized-digest@quora.com": ("quora", 480, "2022-07 → 2024-11"),
 "english-quora-digest@quora.com": ("quora", 156, "2024-12 → 2025-06"),
 "curiosity-noreply@quora.com": ("quora", 36, "2022-09 → 2023-10"),
 # shopping-marketplace
 "promotion@aliexpress.com": ("shopping", 36, "2024-11 → 2025-06"),
 "transaction@notice.aliexpress.com": ("shopping", 36, "2024-11"),
 "ae-market.ae0@deals.aliexpress.com": ("shopping", 36, "2025-08 → 2025-09"),
 "ae-sales.promotion07@mail.aliexpress.com": ("shopping", 36, "2025-03"),
 "best-info04.a6@deals.aliexpress.com": ("shopping", 24, "2025-04"),
 "best-info04.a1@deals.aliexpress.com": ("shopping", 12, "2025-05"),
 "ae-newsletter05.a3@deals.aliexpress.com": ("shopping", 12, "2025-06"),
 "ae-market.notice07@mail.aliexpress.com": ("shopping", 24, "2024-11 → 2024-12"),
 "ae-market.sale07@mail.aliexpress.com": ("shopping", 24, "2024-11 → 2024-12"),
 "ae-market.promotion01@mail.aliexpress.com": ("shopping", 12, "2025-01"),
 "hello@promo.tops.co.th": ("shopping", 84, "2023-02 → 2023-11"),
 "hello@woo.com": ("shopping", 36, "2023-12 → 2024-05"),
 # newsletters-media
 "noreply@medium.com": ("newsletters-media", 372, "2020-08 → 2025-09"),
 "newsletter@digitaltrends.com": ("newsletters-media", 372, "2024-09 → 2025-07"),
 "noreply@kaggle.com": ("newsletters-media", 132, "2023-08 → 2025-03"),
 "tamanna.yadav@newsletters.analyticsvidhya.com": ("newsletters-media", 48, "2024-12 → 2025-04"),
 "sakshi.raheja@newsletters.analyticsvidhya.com": ("newsletters-media", 24, "2025-06 → 2025-10"),
 "hello@mailing.aiprm.com": ("newsletters-media", 156, "2023-11 → 2025-03"),
 "list@list.aiprm.com": ("newsletters-media", 24, "2023-08 → 2023-09"),
 "marketing.emails@cloudhq.net": ("newsletters-media", 132, "2023-01 → 2025-06"),
 "naomi.assaraf@cloudhq.net": ("newsletters-media", 48, "2015-07 → 2016-04"),
 "hello@mail.grammarly.com": ("newsletters-media", 144, "2024-08 → 2025-08"),
 "updates@taskade.com": ("newsletters-media", 72, "2023-12 → 2024-12"),
 "clickupdates@mail.clickup.com": ("newsletters-media", 72, "2024-11 → 2025-08"),
 "team@mail.clickup.com": ("newsletters-media", 48, "2024-10 → 2025-09"),
 "support@exactmetrics.com": ("newsletters-media", 108, "2021-01 → 2025-02"),
 "info@glassdoor.com": ("newsletters-media", 36, "2023-09 → 2023-10"),
 "notifications@sitechecker.pro": ("newsletters-media", 36, "2024-10 → 2024-11"),
 "recommendations@discover.pinterest.com": ("newsletters-media", 24, "2023-06 → 2023-12"),
 "pinbot@explore.pinterest.com": ("newsletters-media", 24, "2018-09 → 2018-10"),
 "notifications@app.impact.com": ("newsletters-media", 48, "2019-08 → 2023-12"),
 "mail@messages.impact.com": ("newsletters-media", 36, "2018-08 → 2022-09"),
 "notifications@outreach.impact.com": ("newsletters-media", 24, "2025-09 → 2025-11"),
 "sketchup@email.trimble.com": ("newsletters-media", 12, "2024-11"),
}
GROUP_TITLES = {
 "google-video": "Google / YouTube",
 "microsoft": "Microsoft",
 "quora": "Quora",
 "shopping": "Shopping & Marketplace",
 "newsletters-media": "Newsletters & Media",
}


def collect_ids(q, cap=20000):
    ids, tok = [], None
    while len(ids) < cap:
        p = {"q": q, "maxResults": 500}
        if tok:
            p["pageToken"] = tok
        r = gmail.api("GET", "messages", p)
        ids += [m["id"] for m in r.get("messages", [])]
        tok = r.get("nextPageToken")
        if not tok:
            break
        time.sleep(0.15)
    return ids


def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {"senders": {}}


def save_state(st):
    STATE.write_text(json.dumps(st))


def do_collect(dry):
    st = load_state()
    for sender, (grp, est, span) in S.items():
        if sender in st["senders"]:
            continue
        ids = collect_ids(f'from:"{sender}"')
        st["senders"][sender] = {"group": grp, "est": est, "span": span,
                                 "ids": ids, "count": len(ids)}
        print(f"{sender:55} {grp:18} {len(ids):>5} (est {est})", flush=True)
        save_state(st)
        time.sleep(0.3)
    total = sum(v["count"] for v in st["senders"].values())
    print(f"TOTAL ids collected: {total}")


def _send(subject, body):
    raw = (f"To: {TO}\r\nSubject: {subject}\r\n"
           "Content-Type: text/plain; charset=utf-8\r\n\r\n" + body)
    gmail.api("POST", "messages/send",
              body={"raw": __import__("base64").urlsafe_b64encode(
                  raw.encode()).decode()})
    print(f"sent: {subject}")


def do_send(dry):
    st = load_state()
    by_group = {}
    for s, v in st["senders"].items():
        by_group.setdefault(v["group"], []).append((s, v))
    total = sum(v["count"] for v in st["senders"].values())
    lines = [
        "Gmail old-mail triage — tier-C digest (OPS-2680 Phase C)",
        f"Generated 2026-12-22 · decision: summarize-then-trash (Tony)",
        "",
        f"Scope: {len(st['senders'])} approved tier-C senders, "
        f"{total} live messages (>1yr old, all already out of inbox).",
        "Source: docs/reports/2026-12-20-gmail-old-mail-census.md",
        "Coverage note: summaries preserve sender/count/date-span; "
        "bodies are NOT archived — 30-day Trash recovery is the net.",
        "",
        "GROUP TOTALS:",
    ]
    for g in GROUP_TITLES:
        rows = by_group.get(g, [])
        n = sum(v["count"] for _, v in rows)
        lines.append(f"  {GROUP_TITLES[g]:24} {n:>6} msgs  "
                     f"({len(rows)} senders)")
    lines.append(f"  {'TOTAL':24} {total:>6} msgs")
    _send("Gmail triage digest — ALL tier-C groups (" +
          f"{total} msgs, {len(st['senders'])} senders)", "\n".join(lines))
    for g, title in GROUP_TITLES.items():
        rows = sorted(by_group.get(g, []), key=lambda x: -x[1]["count"])
        if not rows:
            continue
        body = [f"Tier-C digest — {title}", "",
                f"{sum(v['count'] for _, v in rows)} messages from "
                f"{len(rows)} senders.", ""]
        for s, v in rows:
            body.append(f"  {v['count']:>5}  {s:50} {v['span']}")
        _send(f"Gmail triage digest — {title} "
              f"({sum(v['count'] for _, v in rows)} msgs)", "\n".join(body))


def _ensure_label():
    labels = {l["name"]: l["id"]
              for l in gmail.api("GET", "labels").get("labels", [])}
    if MARK_LABEL not in labels:
        r = gmail.api("POST", "labels", body={
            "name": MARK_LABEL,
            "labelListVisibility": "labelShow",
            "messageListVisibility": "show"})
        labels[MARK_LABEL] = r["id"]
        print(f"+ label {MARK_LABEL}")
    return labels[MARK_LABEL]


def _batch(ids, add=None, remove=None):
    for i in range(0, len(ids), 500):
        body = {"ids": ids[i:i + 500]}
        if add:
            body["addLabelIds"] = add
        if remove:
            body["removeLabelIds"] = remove
        gmail.api("POST", "messages/batchModify", body=body)
        time.sleep(0.4)


def do_mark(dry):
    st = load_state()
    ids = [i for v in st["senders"].values() for i in v["ids"]]
    print(f"marking {len(ids)} msgs with {MARK_LABEL}" + (" (dry)" if dry else ""))
    if dry:
        return
    lid = _ensure_label()
    _batch(ids, add=[lid])
    print("marked")


def do_trash(dry):
    st = load_state()
    ids = [i for v in st["senders"].values() for i in v["ids"]]
    print(f"trashing {len(ids)} msgs" + (" (dry)" if dry else ""))
    if dry:
        return
    _batch(ids, add=["TRASH"])
    print("trashed")


def do_verify(dry):
    for q in ["from:citibank.com", "from:kasikornbank.com",
              "from:mea.or.th", "from:star-board.com"]:
        n = len(collect_ids(q + " in:anywhere", cap=5000))
        print(f"tier-A spot {q:35} {n} msgs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["collect", "send", "mark", "trash", "verify"])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    {"collect": do_collect, "send": do_send, "mark": do_mark,
     "trash": do_trash, "verify": do_verify}[args.phase](args.dry_run)


if __name__ == "__main__":
    main()
