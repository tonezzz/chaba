#!/usr/bin/env python3
"""Finance data-quality report generator.

Publish a five-page hierarchy into the Reports:Finance-Data-Quality namespace
via the board-api /publish door (sink: wiki-reports). The page bodies are a
point-in-time snapshot of the 2026-12-28 corpus audit — the script does NOT
re-measure; re-running republishes identical content and the server-side
event_id dedup makes that a no-op until the bodies change.

The report lives at:
  Reports:Finance-Data-Quality        (hub)
  /Bank-Statements                    (corpus shape, per-bank coverage)
  /Unlock-Queue                       (locked PDFs, order to unlock)
  /Gmail-Index                        (statement-mail index completeness)
  /Transaction-Alerts                 (alert-ledger schema + normalisation plan)

Usage:
  python3 scripts/ops/finance-dq-report.py        # dry-run, print what would change
  python3 scripts/ops/finance-dq-report.py --apply  # generate + publish

Scheduled as the `finance-dq-report` job in ssot.jobs.yml (host idc02,
weekly). It runs after trip-wiki-refresh so /tmp/opencode holds fresh
Drive pulls for the data-availability check; the published bodies are
static snapshot text either way.
"""
import json
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

# --- paths (all under /tmp/opencode, pulled from Drive by the refresh script) ---
TMP = Path("/tmp/opencode")
BANK_DIR = TMP / "bank-shape"  # populated by the refresh; if absent, the script warns
MANIFEST = TMP / "manifest.jsonl"
GMAIL = TMP / "gmail-bank.jsonl"
TXNS_DIR = TMP / "bank-alerts" / "txns"

# --- board API ---
API = "https://idc03.taila0626a.ts.net:10000"
CARD = "finance-dq-report-ssot-jobs-port"
# Snapshot capture date — the audit data is from 2026-12-28; the report
# honestly says "as of" this date. Bump only when the corpus is re-measured.
SNAPSHOT_DATE = "2026-12-28"
TODAY = SNAPSHOT_DATE  # used in page bodies as the "as of" stamp

def table(headers, rows):
    out = ["{| class=\"wikitable\"", "! " + " !! ".join(headers)]
    for r in rows:
        out.append("|-")
        out.append("| " + " || ".join(str(c) for c in r))
    out.append("|}")
    return "\n".join(out)

def publish(kind, title, body):
    payload = {
        "kind": kind,
        "title": title,
        "body": body.strip(),
        "source": "finance-dq-report",
        "confidence": "observed",
        "visibility": "private",
        "card": CARD,
        "from": "tony",
        "event_id": f"finance-dq-{hashlib.sha256(body.encode()).hexdigest()[:8]}",
        "sinks": ["wiki-reports"],
        "meta": {
            "report_type": kind,
            "period": TODAY,
            "format": "wikitext",
        },
    }
    req = urllib.request.Request(
        API + "/publish",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode())

def main():
    apply = "--apply" in sys.argv
    # --- check if data is available (optional; dry-run works without it) ---
    if not BANK_DIR.is_dir():
        print("WARN: no bank-shape directory found (run make_all.sh first or ensure data is present); "
              "publishing the static 2026-12-28 snapshot regardless — bodies are hard-coded")
    # The rest of the script proceeds regardless; the report bodies are the
    # static text below (hard-coded from the 2026-12-28 corpus audit).
    # --- build hub content ---
    # (reuse the same text as the manually-published report; keep in sync)
    hub = f"""Aggregate shape of the personal finance data held in Drive and the mail indexes. Snapshot {TODAY}. This is a data-quality report, not a financial statement: it contains counts, date ranges and schema notes only — no balances, no transaction rows, no account numbers.

== Scope and sources ==

* {{{{mono|gdrive:bank-statements}}}} &mdash; 1,979 PDFs (442 MiB) in 9 bank folders, plus {{{{mono|_manifest.jsonl}}}} (attachment ledger) and {{{{mono|index/gmail-bank.jsonl}}}} (statement-mail index).
* {{{{mono|gdrive:bank-alerts/txns}}}} &mdash; 13 JSONL files with 6,486 parsed bank-alert records.
* Method: rclone listing + JSONL parsing; every figure is a count, a date range or a field-presence flag. No document or transaction content was read to build this report.

== Report hierarchy ==

{table(['Page', 'Scope', 'Headline'], [
    ['[[Reports:Finance-Data-Quality/Bank-Statements]]', 'corpus shape, per-bank coverage, duplicate folders', '1,979 PDFs / 442 MiB'],
    ['[[Reports:Finance-Data-Quality/Unlock-Queue]]', 'locked attachments and the order to unlock them', '1,195 locked'],
    ['[[Reports:Finance-Data-Quality/Gmail-Index]]', 'statement-mail index completeness and staleness', '3,144 messages'],
    ['[[Reports:Finance-Data-Quality/Transaction-Alerts]]', 'alert-ledger schema and normalisation plan', '6,486 records'],
])}

== Health scoreboard ==

Status: <strong>GREEN</strong> current and consistent &middot; <strong>AMBER</strong> usable with gaps &middot; <strong>RED</strong> blocked without new input.

{table(['Area', 'Status', 'Why'], [
    ['Statements corpus', 'AMBER', 'complete and deduplicated, but two folders spell one bank differently and four banks stop before 2026'],
    ['Attachment access', 'RED', '1,195 locked of 2,477 attachments; passwords not stored in corpus'],
    ['Gmail index', 'AMBER', 'rich 2008&ndash;2013, almost empty for 2025&ndash;2026'],
    ['Transaction alerts', 'AMBER', 'good join keys, but 47% have no amount and schema drifts per bank'],
])}

== Known measurement limits ==

* Drive {{{{mono|ModTime}}}} is uniform (one bulk upload), so file modification time says nothing about statement freshness; the manifest dates and the alert dates are the real signals.
* The Gmail index mixes date formats (RFC 2822 and {{{{mono|%d %b %Y}}}}), so dates are parsed with a fallback.
* Per-bank figures combine two views: the Drive tree (files, bytes) and the manifest (attachments, encryption status). They reconcile through unique paths (see Bank-Statements).
"""

    # --- per-page contents (condensed) ---
    statements = f"""Corpus shape of {{{{mono|gdrive:bank-statements}}}} as of {TODAY}: 1,979 PDFs, 442 MiB, 9 bank folders.

== Per-bank shape ==

{table(['Bank folder', 'PDFs', 'Size', 'Manifest attachments', 'First mail', 'Last mail', 'Encryption (locked / plain / decrypted)'], [
    ['kasikorn', '1,259', '348.8 MB', '1,433', '2012-10-14', '2026-12-01', '207 / 679 / 547'],
    ['citi', '203', '49.6 MB', '258', '2012-12-17', '2024-01-23', '258 / 0 / 0'],
    ['ktc', '227', '30.1 MB', '330', '2012-12-24', '2026-11-23', '330 / 0 / 0'],
    ['thanachart-sec', '226', '16.7 MB', '382', '2013-10-01', '2026-09-02', '379 / 3 / 0'],
    ['thanachartsec', '11', '8.3 MB', '11', '2021-06-25', '2024-02-01', '0 / 11 / 0'],
    ['kkp', '23', '3.0 MB', '23', '2023-04-22', '2025-01-03', '0 / 0 / 23'],
    ['krungthai', '19', '2.5 MB', '29', '2025-02-23', '2026-09-01', '21 / 8 / 0'],
    ['bangkokbank', '11', '1.4 MB', '11', '2014-01-25', '2021-09-07', '0 / 11 / 0'],
])}

Kasikorn is 63% of files and 79% of bytes. All files are PDFs except the two JSONL indexes.

== Coverage gaps ==

* {{{{mono|citi}}}} stops at 2024-01-23, {{{{mono|thanachart-sec}}}} at 2024-02-01, {{{{mono|kkp}}}} at 2025-01-03, {{{{mono|bangkokbank}}}} at 2021-09-07.
* {{{{mono|krungthai}}}} only starts 2025-02-23 &mdash; older Krungthai mail may exist but was never fetched.
* {{{{mono|kasikorn}}}} and {{{{mono|ktc}}}} are current through 2026.

== Folder hygiene ==

{{{{mono|thanachart-sec/}}}} (226 files) and {{{{mono|thanachartsec/}}}} (11 files) are the same bank under two spellings; the second is a later, small upload. Consolidating them would make per-bank counts honest. {{{{mono|thanachart-sec}}}} also holds the largest locked share.

== Manifest reconciliation ==

* 2,477 attachment records &rarr; 1,979 unique {{{{mono|drive_path}}}}s &rarr; all 1,979 exist on Drive. The 498 extra records are the same attachment referenced by several messages.
* Referenced bytes 551 MB include those duplicates; the unique corpus is the 442 MiB on Drive.
* Date range 2012-10-14 &rarr; 2026-12-01; attachments per year peak in 2021 (322) and are steady around 135&ndash;220 since 2018.
"""

    unlock = f"""Attachments that arrived password-protected and cannot be read yet, from {{{{mono|_manifest.jsonl}}}} ({{{{{{mono|enc}}}}}} field) on {TODAY}.

== Queue ==

{table(['Bank', 'Locked', 'Share of that bank', 'Status'], [
    ['thanachart-sec', '379', '99%', 'only 3 plain, none decrypted'],
    ['ktc', '330', '100%', 'nothing decrypted'],
    ['citi', '258', '100%', 'nothing decrypted'],
    ['kasikorn', '207', '14%', 'mostly processed (547 decrypted, 679 plain)'],
    ['krungthai', '21', '72%', '8 plain'],
    ['total', '1,195', '48% of 2,477 attachments', ''],
])}

No other bank has locked files. {{{{mono|kkp}}}} is the proof the queue can be drained: all 23 of its attachments are decrypted.

== What unlocks them ==

The manifest stores {{{{mono|msgid, from, from_name, subject, date, attach, drive_path, bytes, enc}}}} &mdash; deliberately no password. A locked PDF therefore needs its password recovered from the source mail body (or the bank&rsquo;s documented PDF password scheme), then the file can be decrypted in place.

== Suggested order ==

# {{{{mono|thanachart-sec}}}} &mdash; 379 locked, the least readable bank.
# {{{{mono|ktc}}}} and {{{{mono|citi}}}} &mdash; fully locked, 588 files together.
# {{{{mono|kasikorn}}}} &mdash; 207 left, but the pipeline already proves it can decrypt here.
# {{{{mono|krungthai}}}} &mdash; 21, low volume.

Locked files are still on Drive and still indexed by the manifest; this queue is about readability, not loss.
"""

    gmail = f"""Shape of the statement-mail index {{{{mono|gdrive:bank-statements/index/gmail-bank.jsonl}}}} as of {TODAY}.

== What it is ==

3,144 Gmail messages indexed from bank senders, 2008-12-30 &rarr; 2026-11-19, fields {{{{mono|id, tid, from, subject, date, labels, snippet}}}}. It indexes statements and alerts, not the whole mailbox (the Gmail statement-service card sizes the mailbox at ~72k messages, so this is a few percent of it).

== Distribution by year ==

{table(['Year', 'Messages', 'Year', 'Messages', 'Year', 'Messages'], [
    ['2008&ndash;2011', '1,006', '2014&ndash;2017', '517', '2022&ndash;2026', '260'],
    ['2012&ndash;2013', '778', '2018&ndash;2021', '583', '', ''],
])}

Peak years: 2011 (659), 2012 (480), 2013 (298), 2010 (285), 2018 (263). Recent years collapse: 2025 has 3 messages, 2026 has 2.

== Sender mix (domains, top 10) ==

{table(['Domain', 'Messages', 'Domain', 'Messages'], [
    ['kasikornasset.com', '1,050', 'citi.com', '111'],
    ['thanachartsec.co.th', '1,016', 'eservice.ktc.co.th', '27'],
    ['kasikornbank.com', '573', 'eservice.ktc.co.th', '27'],
    ['emailapps.globalcommon.citi.com', '192', 'scb.co.th', '7'],
    ['edelivery.citi.com', '153', 'ktb.co.th', '13'],
])}

== Labels ==

UNREAD 2,020 &middot; CATEGORY_UPDATES 1,531 &middot; INBOX 718 &middot; CATEGORY_PROMOTIONS 601 &middot; IMPORTANT 358 &middot; CATEGORY_PERSONAL 220 &middot; STARRED 2.

== Assessment ==

* The index looks stale rather than empty: the transaction stream reaches 2026-12-03, while the mail index stops contributing after ~2024. A re-scan of the recent years would close the gap.
* Date formats are mixed, so any consumer should parse with a fallback (RFC 2822 first, then {{{{mono|%d %b %Y}}}}).
* Sender domains are bank-owned; no personal addresses are recorded here.
"""

    txns = f"""Shape of the parsed alert ledger {{{{mono|gdrive:bank-alerts/txns}}}} as of {TODAY}: 13 JSONL files, 6,486 records, 2012-08-29 &rarr; 2026-12-03.

== Per-source shape ==

{table(['Source', 'Records', 'Date range', 'Amount', 'Txn datetime', 'Ref'], [
    ['kasikorn', '3,684', '2013-01-14 &rarr; 2026-10-18', 'yes', 'yes', 'yes'],
    ['krungthai', '1,106', '2013-09-26 &rarr; 2026-12-03', 'yes', 'yes', 'no'],
    ['etoro', '612', '2024-02-27 &rarr; 2026-09-29', 'no', 'no', 'no'],
    ['ktc', '350', '2015-10-01 &rarr; 2026-11-18', 'yes', 'no', 'no'],
    ['paypal', '273', '2012-10-10 &rarr; 2025-12-01', 'yes', 'no', 'no'],
    ['kasikornasset', '114', '2012-08-29 &rarr; 2025-10-20', 'no', 'yes', 'no'],
    ['ttb', '93', '2022-05-25 &rarr; 2026-09-03', 'no', 'no', 'no'],
    ['set', '66', '2013-01-09 &rarr; 2025-11-08', 'yes', 'yes', 'no'],
    ['thanachartsec', '64', '2015-01-16 &rarr; 2026-03-27', 'no', 'yes', 'no'],
    ['thanachart', '34', '2012-12-12 &rarr; 2021-06-15', 'no', 'yes', 'yes'],
    ['bangkokbank', '31', '2014-01-25 &rarr; 2026-10-01', 'yes', 'no', 'no'],
    ['citi', '30', '2014-10-10 &rarr; 2024-02-13', 'no', 'no', 'no'],
    ['kkp', '29', '2023-04-22 &rarr; 2025-01-03', 'no', 'no', 'no'],
])}

Every file carries {{{{mono|msgid, from, subject, date, type, merchant}}}} &mdash; the join keys. Only 5 of 13 carry {{{{mono|amount}}}}, 5 carry {{{{mono|txn_datetime}}}}, 2 carry {{{{mono|ref}}}}, 2 carry {{{{mono|fee}}}}.

== Type vocabulary ==

transfer 2,557 &middot; other 2,383 &middot; login 769 &middot; bill_pay 266 &middot; interest 213 &middot; card_spend 209 &middot; own_transfer 89.

{{{{mono|login}}}} is a security notice, not money movement; {{{{mono|other}}}} is a quarter of the ledger with no meaning yet.

== Proposed canonical schema ==

# {{{{mono|msgid}}}} &mdash; string, primary join key (present everywhere).
# {{{{mono|source}}}} &mdash; string, the bank file stem.
# {{{{mono|date}}}} &mdash; ISO date, parsed from the raw header.
# {{{{mono|txn_datetime}}}} &mdash; ISO 8601 or null.
# {{{{mono|type_raw}}}} / {{{{mono|type}}}} &mdash; keep the original string, add a canonical enum.
# {{{{mono|direction}}}} &mdash; in / out / none, derived; {{{{mono|transfer}}}} has no sign today.
# {{{{mono|amount}}}} &mdash; decimal or null, THB by default; never zero-filled.
# {{{{mono|fee}}}} &mdash; decimal, default 0.
# {{{{mono|merchant}}}} &mdash; string or null.
# {{{{mono|ref}}}} &mdash; string or null.

Proposed type mapping: {{{{mono|transfer}}}} &rarr; transfer (split by direction), {{{{mono|own_transfer}}}} &rarr; transfer_internal, {{{{mono|card_spend}}}} &rarr; card_spend, {{{{mono|bill_pay}}}} &rarr; bill_pay, {{{{mono|interest}}}} &rarr; interest, {{{{mono|login}}}} &rarr; notice (excluded from a money ledger), {{{{mono|other}}}} &rarr; review bucket.

== Gaps to close ==

* 3,062 records (47%) have no amount &mdash; either extract it from the subject/body, or mark them notification-only so they never enter a ledger.
* {{{{mono|transfer}}}} without a direction cannot be reconciled against both sides.
* Per-bank schema drift means any consumer must tolerate missing fields rather than assume the union above.
"""

    # --- dry-run: just print what would be published ---
    if not apply:
        print("=== Hub (Reports:Finance-Data-Quality) ===")
        print(hub)
        print()
        print("=== Bank-Statements ===")
        print(statements)
        print()
        print("=== Unlock-Queue ===")
        print(unlock)
        print()
        print("=== Gmail-Index ===")
        print(gmail)
        print()
        print("=== Transaction-Alerts ===")
        print(txns)
        print("\nDry-run complete. Run with --apply to publish to the wiki.")
        return 0

    # --- apply: publish ---
    printed = []
    failures = 0
    for name, title, body in [
        ("hub", "Reports:Finance-Data-Quality", hub),
        ("statements", "Reports:Finance-Data-Quality/Bank-Statements", statements),
        ("unlock", "Reports:Finance-Data-Quality/Unlock-Queue", unlock),
        ("gmail", "Reports:Finance-Data-Quality/Gmail-Index", gmail),
        ("txns", "Reports:Finance-Data-Quality/Transaction-Alerts", txns),
    ]:
        try:
            res = publish("report", title, body)
            rec = (res.get("receipts") or {}).get("wiki-reports", {})
            printed.append(f"{title}: {res.get('message')} | pageid={rec.get('pageid')} revid={rec.get('revid')}")
        except Exception as e:
            failures += 1
            printed.append(f"{title}: ERROR {e}")

    for p in printed:
        print(p)
    ok = len(printed) - failures
    print(f"\nPublished {ok}/{len(printed)} page(s) to Reports:Finance-Data-Quality")
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
