#!/usr/bin/env python3
"""gmail-mail-triage — apply ssot.apps.mail-triage.yml rules to mail data.

Phase A consumer for card gmail-old-mail-triage-plan (OPS-2680): proves
the SSOT rules file classifies senders into tier A/B/C + topic the same
way the hardcoded tables in gmail-mail-archive.py do, and produces the
tier histogram the Phase-C approval report needs.

Usage:
  gmail-mail-triage.py --check                  # self-test vs fixtures
  gmail-mail-triage.py census --in rows.jsonl [--rules PATH] [--json]
  echo "Name <a@b.com>" | gmail-mail-triage.py classify

Input rows: JSONL with a "from" (or "sender") field — the shape emitted
by gmail-mail-census.py / gmail-index.py scan.

Rules file: docs/ssot/apps/ssot.apps.mail-triage.yml (override with
--rules or MAIL_TRIAGE_RULES). Needs PyYAML; falls back to a tiny
subset parser error if absent.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from email.utils import parseaddr
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
DEFAULT_RULES = (REPO / "docs/ssot/apps/ssot.apps.mail-triage.yml")


def load_rules(path):
    try:
        import yaml
    except ImportError:
        sys.exit("PyYAML required: pip install pyyaml")
    cfg = yaml.safe_load(Path(path).read_text())
    rules = []
    for r in cfg.get("rules") or []:
        rules.append({
            "id": r.get("id", "?"),
            "tier": r.get("tier", "?"),
            "topic": r.get("topic", ""),
            "group": r.get("group", ""),
            "fuse_days": r.get("fuse_days"),
            "sender": r.get("sender") or [],
            "domain": r.get("domain") or [],
        })
    for r in rules:
        for k in ("sender", "domain"):
            if isinstance(r[k], str):
                r[k] = [r[k]]
    return cfg.get("defaults") or {}, rules


def addr_of(frm):
    m = re.search(r"<([^>]+)>", frm or "")
    a = (m.group(1) if m else (frm or "")).strip().lower()
    return a if "@" in a else (frm or "?").strip().lower()


def domain_of(frm):
    a = addr_of(frm)
    return a.rsplit("@", 1)[1] if "@" in a else "?"


def classify(frm, defaults, rules):
    """-> dict(tier, topic, group, fuse_days, rule_id). First match wins."""
    f = (frm or "").lower()
    d = domain_of(frm)
    for r in rules:
        if any(n in f for n in r["sender"]):
            return {"tier": r["tier"], "topic": r["topic"],
                    "group": r["group"], "fuse_days": r["fuse_days"],
                    "rule_id": r["id"]}
        if any(d == v or d.endswith("." + v) for v in r["domain"]):
            return {"tier": r["tier"], "topic": r["topic"],
                    "group": r["group"], "fuse_days": r["fuse_days"],
                    "rule_id": r["id"]}
    return {"tier": defaults.get("tier", "B"),
            "topic": defaults.get("topic", "General"),
            "group": "", "fuse_days": None, "rule_id": "default"}


FIXTURES = [
    # (from, expected_tier_prefix, why)
    ("KBank <no-reply@kasikornbank.com>", "A", "bank statement domain"),
    ("k-emailstatement@kasikornbank.com", "A", "bank sender"),
    ("ka.enews@kasikornasset.com", "B", "broker research sender beats "
     "bank domain A"),
    ("kyc@kasikornasset.com", "A", "non-research kasikornasset -> domain A"),
    ("ebill@mea.or.th", "A", "MEA utility bill"),
    ("no-reply@accounts.google.com", "A", "google security alert"),
    ("payments-noreply@google.com", "A", "google payments receipt"),
    ("sc-noreply@google.com", "B", "search-console -> default B"),
    ("account-security-noreply@microsoft.com", "A", "ms security"),
    ("microsoft@e-mail.microsoft.com", "C", "ms events subdomain"),
    ("email@e-mails.microsoft.com", "C", "ms events subdomain"),
    ("noreply@redditmail.com", "C", "reddit digest"),
    ("newsletter@digitaltrends.com", "C", "marketing"),
    ("hello@mail.grammarly.com", "C", "grammarly subdomain"),
    ("transaction@notice.aliexpress.com", "C", "aliexpress subdomain"),
    ("team@mail.clickup.com", "C", "clickup marketing lane"),
    ("billing@clickup.com", "B", "clickup apex stays B"),
    ("alerts@netdata.cloud", "C", "netdata digest lane"),
    ("researchttbw@ttbbank.com", "B", "research sender -> B"),
    ("eTrade@thanachartsec.co.th", "B", "broker domain -> B"),
    ("random-person@localhost", "B", "unmatched -> default B"),
]


def cmd_check(defaults, rules):
    bad = 0
    for frm, want, why in FIXTURES:
        got = classify(frm, defaults, rules)
        ok = got["tier"].startswith(want)
        bad += not ok
        print(f"  {'OK ' if ok else 'FAIL'} {got['tier']} "
              f"{got['topic'] or '-':32s} {got['rule_id']:36s} "
              f"{frm[:52]:52s} ({why})")
    print(f"{len(FIXTURES) - bad}/{len(FIXTURES)} fixtures pass")
    return 1 if bad else 0


def cmd_census(args, defaults, rules):
    stride = None
    tiers = Counter()
    topics = Counter()
    rules_hit = Counter()
    by_domain = {}
    rows = 0
    for path in args.input:
        with open(path, errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("_meta"):
                    stride = row["_meta"].get("sample_every") or stride
                    continue
                frm = row.get("from") or row.get("sender") or ""
                if not frm:
                    continue
                rows += 1
                c = classify(frm, defaults, rules)
                tiers[c["tier"]] += 1
                topics[(c["tier"], c["topic"] or "-")] += 1
                rules_hit[c["rule_id"]] += 1
                d = domain_of(frm)
                by_domain.setdefault(d, Counter())[c["tier"]] += 1

    est = (lambda n: n * stride) if stride else (lambda n: n)
    out = {
        "rows": rows, "stride": stride,
        "tiers": {t: {"n": n, "est": est(n)}
                  for t, n in tiers.most_common()},
        "topics": [{"tier": t, "topic": tp, "n": n, "est": est(n)}
                   for (t, tp), n in topics.most_common()],
        "rules_hit": rules_hit.most_common(),
        "by_domain": {d: {"n": sum(c.values()),
                          "tiers": dict(c),
                          "est": est(sum(c.values()))}
                      for d, c in
                      sorted(by_domain.items(),
                             key=lambda kv: -sum(kv[1].values()))},
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    print(f"rows={rows} stride={stride}")
    for t, v in out["tiers"].items():
        print(f"  tier {t}: n={v['n']} est={v['est']:,}")
    print("\ntop domains by est volume:")
    for d, v in list(out["by_domain"].items())[: args.top]:
        print(f"  {v['est']:>9,}  {d:42s} {v['tiers']}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rules", default=os.environ.get(
        "MAIL_TRIAGE_RULES", str(DEFAULT_RULES)))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("classify")
    c = sub.add_parser("census")
    c.add_argument("--in", dest="input", action="append", required=True)
    c.add_argument("--json", action="store_true")
    c.add_argument("--top", type=int, default=50)
    args = ap.parse_args()
    defaults, rules = load_rules(args.rules)
    if args.cmd == "check":
        return cmd_check(defaults, rules)
    if args.cmd == "classify":
        for line in sys.stdin:
            frm = line.strip()
            if frm:
                print(json.dumps(classify(frm, defaults, rules),
                                 ensure_ascii=False))
        return 0
    return cmd_census(args, defaults, rules)


if __name__ == "__main__":
    sys.exit(main())
