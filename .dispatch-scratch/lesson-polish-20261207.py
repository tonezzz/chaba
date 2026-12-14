#!/usr/bin/env python3
"""Staged lesson-polish pass — card lesson-polish-run, audit 2026-12-07.

Flags (op:list content=1, 265 lessons): 6 polish rows / 5 unique slugs —
all R3:no-pointer, 0 R1, 0 R4:
  lesson-24fc5aef9410 Gold-Technical-Indicators-Field-Guide
  lesson-9d62a8a70731 merge-sweep-premature-close-gated-cards (Thai-free)
  lesson-a9832f331308 Gold-Lab-THB-Causality-How-To-Read
  lesson-e05e9a107305 Host standard utilities baseline (Ansible) — DUP:
      two Education: pages mint the same slug
        canonical  Education:Host Standard Utilities Baseline (Ansible)
                   (flattened body, no Thai, nr=2026-12-13)
        stray      Education:Host-standard-utilities-baseline-ansible
                   (proper wikitable body + a leftover duplicated
                   {{แม่แบบ:Education}} call in the body; 'thai' chars are
                   just แม่แบบ inside that stray template — content is EN)
      -> re-file canonical via /lesson with the stray page's cleaned
         wikitext body + pointer (content upgrade: real tables survive),
         then /wiki/page the stray title to #REDIRECT.
  lesson-f0907411b25a Fleet-Timer-Quadlet-Cataloging-2026-12-06 (16K
      cumulative log, two ไทย tails — pointer goes before the FIRST)

Conventions carried from lesson-polish-2026120{3,4,5}.py:
- nr kept at current 2026-12-13 (no R1 flags; passed explicitly anyway)
- no_th=True when the landed body already carries Thai; OMITTED on
  Thai-free non-exempt so the door's free LiteLLM lane appends Thai
  (also clears the R5 on the two Thai-free lessons when it succeeds)
- content html-escaped quote=False — verified byte-identical through
  pub.html_to_wikitext round-trip (re-verified 2026-12-07 on the
  wikitable body); all bodies << BODY_MAX=20000
- pointer lines carry literal 'SSOT' (audit regex is case-sensitive)
  and sit inside the EN body BEFORE the first === ไทย === tail

Usage:
  python3 .dispatch-scratch/lesson-polish-20261207.py --plan
  python3 .dispatch-scratch/lesson-polish-20261207.py --run
  python3 .dispatch-scratch/lesson-polish-20261207.py --verify
  python3 .dispatch-scratch/lesson-polish-20261207.py --redirect
"""
import hashlib
import html
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts/board"))
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "la", str(Path(__file__).resolve().parent.parent / "scripts/lessons-audit.py"))
la = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(la)

API = "https://idc03.taila0626a.ts.net:10000"
LESSON = API + "/lesson"
WIKIPAGE = API + "/wiki/page"
SNAPSHOT = Path(__file__).resolve().parent / "lessons-snapshot-20261207.json"
TODAY = date.today().isoformat()
NR_BASE = date.today() + timedelta(days=7)
NR_SPREAD = 7
SRC_ENUM = {"chat", "voice", "link"}

DUP_SLUG = "lesson-e05e9a107305"
DUP_CANONICAL = "Education:Host Standard Utilities Baseline (Ansible)"
DUP_STRAY = "Education:Host-standard-utilities-baseline-ansible"


def _ptr_gold_lab() -> str:
    return ("SSOT/KB pointer: the lab job + daily refresh pipeline are "
            "declared in docs/ssot/infrastructure/ssot.jobs.yml (job "
            "gold-thb-usd-lab); lab methodology, verdict history and "
            "scored windows live in "
            "docs/ssot/jobs/experiments/2026-08-26-gold-thb-usd-causality.yml "
            "(+ conclusion/scored-window follow-ups in the same dir); "
            "trade app surface in docs/ssot/apps/ssot.apps.trade.yml.\n\n")


def _ptr_gold_indicators(c: str) -> str:
    """R3:no-pointer — additive SSOT/KB pointer inside the EN body,
    before the ---- / === ไทย === tail. Idempotent."""
    if "SSOT/KB pointer" in c:
        return c
    anchor = "\n----\n\n=== ไทย ==="
    assert anchor in c, "thai tail anchor missing"
    return c.replace(anchor, "\n" + _ptr_gold_lab() + anchor, 1)


def _ptr_gold_thb(c: str) -> str:
    if "SSOT/KB pointer" in c:
        return c
    anchor = "\n----\n\n=== ไทย ==="
    assert anchor in c, "thai tail anchor missing"
    return c.replace(anchor, "\n" + _ptr_gold_lab() + anchor, 1)


def _ptr_merge_sweep(c: str) -> str:
    """Thai-free lesson — pointer appends at the end of the EN body;
    the door's translation lane adds the ไทย tail on re-file."""
    if "SSOT/KB pointer" in c:
        return c
    return (c.rstrip() + "\n\nSSOT/KB pointer: merge-sweep job + cadence "
            "in docs/ssot/infrastructure/ssot.jobs.yml (job merge-sweep -> "
            "scripts/board/merge-sweep.py); the verify-by-surface rule "
            "behind 'producer proof is not consumer proof' lives in "
            "AGENTS.md sweep duty + docs/kb/host-migration-tony-dell.md "
            "(consumer-reference audit); gated-close hardening is card "
            "merge-sweep-zero-commit-gate-v2.\n")


def _ptr_fleet_timers(c: str) -> str:
    if "SSOT/KB pointer" in c:
        return c
    anchor = "\n----\n=== ไทย ==="
    assert anchor in c, "first thai tail anchor missing"
    ptr = ("SSOT/KB pointer: the census audits codify against "
           "docs/ssot/infrastructure/ssot.jobs.yml (the job catalog) + "
           "ansible/files; audit scripts live in scripts/ops/ "
           "(timer-catalog-audit.py, quadlet-catalog-audit.py, "
           "podman-census-audit.py, secrets-slot-audit.py, "
           "socket-census-audit.py, autostart-cron-audit.py, "
           "local-bin-census.py); host hygiene rules in "
           "docs/kb/host-hygiene-rules.md.\n\n")
    return c.replace(anchor, "\n" + ptr + anchor, 1)


def _t_ansible_baseline(c: str) -> str:
    """Dup slug — content comes from the STRAY kebab page: strip the
    leftover duplicated {{แม่แบบ:Education}} call, append the pointer.
    Result is Thai-free -> caller omits no_th so the door translates."""
    if c.startswith("{{"):
        c = c.split("}}", 1)[1].strip()
    if "SSOT/KB pointer" in c:
        return c
    return (c.rstrip() + "\n\nSSOT/KB pointer: host hygiene baseline "
            "rules in docs/kb/host-hygiene-rules.md + "
            "docs/kb/new-host-onboarding.md; the job/timer catalog SSOT "
            "is docs/ssot/infrastructure/ssot.jobs.yml; the Ansible "
            "tree is ansible/ (playbooks/, inventory/, roles/).\n")


TRANSFORMS = {
    "lesson-24fc5aef9410": _ptr_gold_indicators,
    "lesson-9d62a8a70731": _ptr_merge_sweep,
    "lesson-a9832f331308": _ptr_gold_thb,
    "lesson-f0907411b25a": _ptr_fleet_timers,
    "lesson-e05e9a107305": _t_ansible_baseline,
}

# slug -> (content_source_wiki_title or None for the row itself,
#           force_no_th_omit)
CONTENT_SOURCE = {DUP_SLUG: DUP_STRAY}
FORCE_NO_TH_OMIT = {DUP_SLUG}


def post(url: str, body: dict, timeout: int = 180) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def fetch_lessons() -> list:
    if SNAPSHOT.exists():
        return json.loads(SNAPSHOT.read_text())
    d = post(LESSON, {"op": "list", "content": 1}, timeout=300)
    return d.get("lessons", [])


def prepare_lessons(lessons: list) -> list:
    """Dedupe same-slug rows (the Ansible dup): keep ONE row per slug —
    the canonical-title row for meta, the stray row's content swapped
    in when CONTENT_SOURCE names it. Marks the kept row no_th=False so
    the runner omits no_th and the door's Thai lane runs."""
    by_slug = {}
    order = []
    for l in lessons:
        s = l["slug"]
        if s not in by_slug:
            order.append(s)
            by_slug[s] = l
        else:
            # prefer the canonical-title row as the meta carrier
            cur = by_slug[s]
            canon = (l.get("wiki_title") or "")
            if DUP_SLUG == s and canon == DUP_CANONICAL:
                by_slug[s] = l
    out = []
    for s in order:
        l = dict(by_slug[s])
        src_title = CONTENT_SOURCE.get(s)
        if src_title:
            donor = next((x for x in lessons
                          if x["slug"] == s
                          and x.get("wiki_title") == src_title), None)
            if donor is not None:
                l["content"] = donor.get("content", "")
        if s in FORCE_NO_TH_OMIT:
            l["no_th"] = False
            m = dict(l.get("meta") or {})
            m.pop("no_th", None)
            l["meta"] = m
        out.append(l)
    return out


def audit(lessons: list) -> list:
    return [la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                         l.get("next_review", ""), l.get("content", "") or "")
            for l in lessons]


def _src(meta_src: str) -> str:
    s = (meta_src or "chat").strip()
    return s if s in SRC_ENUM else "link"


def nr_for(slug: str) -> str:
    h = int(hashlib.sha1(slug.encode()).hexdigest()[:8], 16)
    return (NR_BASE + timedelta(days=h % NR_SPREAD)).isoformat()


def _thai_free(content: str) -> bool:
    return not any("\u0e00" <= ch <= "\u0e7f" for ch in content)


def build_ops(lessons: list) -> list:
    by_slug = {l["slug"]: l for l in lessons}
    rows = audit(lessons)
    ops = []
    seen = set()
    for r in rows:
        pf = [f for f in r["flags"]
              if f.startswith(("R1:", "R3:", "R4:"))]
        if not pf or r["slug"] in seen:
            continue
        seen.add(r["slug"])
        slug = r["slug"]
        l = by_slug.get(slug)
        if l is None:
            ops.append((slug, "MISSING from op:list", None))
            continue
        m = l.get("meta") or {}
        content = l.get("content", "")
        transform = TRANSFORMS.get(slug)
        if transform:
            content = transform(content)
        level = l.get("level") or "working"
        if level not in ("intro", "working", "deep"):
            level = "working"
        if any(f.startswith("R1:") for f in pf):
            nr = nr_for(slug)
        else:
            nr = r.get("next_review") or l.get("next_review") or ""
        body = {"topic": l["topic"], "level": level,
                "source": _src(m.get("source", "")),
                "status": m.get("status") or l.get("status") or "open",
                "content": html.escape(content, quote=False),
                "next_review": nr, "from": "devin"}
        tf = _thai_free(content)
        prior_no_th = bool(m.get("no_th")) or bool(l.get("no_th"))
        if not tf or prior_no_th:
            body["no_th"] = True
        desc = (f"{slug} {l['topic']}: re-file level={level} "
                f"nr={nr} no_th={body.get('no_th', False)} "
                f"flags={','.join(pf)} wiki={l.get('wiki_title')}")
        ops.append((slug, desc, body))
    return ops


def do_write(body: dict, attempts: int = 3) -> dict:
    last = None
    for i in range(attempts):
        try:
            return post(LESSON, body)
        except urllib.error.HTTPError as e:
            last = e
            if e.code < 500:
                raise
            time.sleep(15 * (i + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(15 * (i + 1))
    raise last


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--plan"
    if mode == "--verify":
        SNAPSHOT.unlink(missing_ok=True)
        lessons = fetch_lessons()
        # verify against RAW rows (dups visible again)
        rows = audit(lessons)
        prows = la.polish_rows(rows)
        counts = {}
        for r in rows:
            for f in r["flags"]:
                counts[f] = counts.get(f, 0) + 1
        print(f"verify: {len(rows)} rows, {len(prows)} polish-flagged; "
              f"sig={la.flag_signature(prows)}")
        print(json.dumps(counts, indent=1))
        for r in prows:
            print(" ", r["slug"], r["topic"], r["flags"])
        from collections import Counter
        c = Counter(l["slug"] for l in lessons)
        dups = {s: n for s, n in c.items() if n > 1}
        print("dup slugs:", dups or "none")
        return 0

    lessons = prepare_lessons(fetch_lessons())
    ops = build_ops(lessons)
    print(f"audit: {len(lessons)} deduped lessons; polish ops={len(ops)}")
    if mode == "--plan":
        for slug, desc, _ in ops:
            print(" -", desc)
        return 0
    if mode == "--redirect":
        r = post(WIKIPAGE, {
            "title": DUP_STRAY,
            "wikitext": f"#REDIRECT [[{DUP_CANONICAL}]]",
            "from": "devin",
            "summary": "lesson-polish: redirect non-canonical dup to "
                       "canonical Education: page"})
        print("redirect:", json.dumps(r)[:300])
        return 0
    if mode != "--run":
        print(__doc__)
        return 2

    probe = next(((s, d, b) for s, d, b in ops if b), None)
    if probe is None:
        print("no writeable ops")
        return 0
    deadline = time.time() + 40 * 60
    while True:
        try:
            r = do_write(probe[2], attempts=1)
            print("probe write OK:", json.dumps(r)[:300])
            break
        except Exception as e:  # noqa: BLE001
            print(f"probe write failed: {str(e)[:200]}")
            if time.time() > deadline:
                print("write path never recovered inside window — "
                      "aborting, zero further writes")
                return 3
            print("sleeping 300s")
            time.sleep(300)

    done, failed = [], []
    first = True
    for slug, desc, body in ops:
        if body is None:
            failed.append((desc, "missing"))
            continue
        if first:
            first = False
            done.append((desc, "probe"))
            continue
        try:
            r = do_write(body)
            done.append((desc, r.get("message") or r.get("action") or "ok"))
            print("OK  ", desc[:110])
        except Exception as e:  # noqa: BLE001
            failed.append((desc, str(e)[:200]))
            print("FAIL", desc[:110], "->", str(e)[:120])
        time.sleep(0.7)
    if failed:
        retry = [(d, b) for s, d, b in ops
                 if b is not None and any(d == fd for fd, _ in failed)]
        still = []
        for desc, body in retry:
            try:
                r = do_write(body, attempts=2)
                print("RETRY-OK", desc[:110])
                failed = [f for f in failed if f[0] != desc]
            except Exception as e:  # noqa: BLE001
                still.append((desc, str(e)[:200]))
                print("RETRY-FAIL", desc[:110], "->", str(e)[:120])
            time.sleep(0.7)
        failed = still
    print(f"\nDONE {len(done)} ops, FAILED {len(failed)}")
    for d, e in failed:
        print("  FAIL:", d, "|", e)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
