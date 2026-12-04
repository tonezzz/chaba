#!/usr/bin/env python3
"""Staged lesson-polish pass — card lesson-polish-run, audit 2026-12-04.

Flags (op:list content=1, 243 lessons): 11 R1/R3/R4 —
  10x R1:overdue        -> /lesson re-file, STAGGERED next_review
                            2026-12-11..2026-12-17 (sha1(slug)%7)
  1x  R3:no-pointer      -> additive SSOT/KB pointer before the Thai
                            section on lesson-6b97f4617b12, then
                            /lesson re-file (nr preserved 2026-12-10)

Same conventions as .dispatch-scratch/lesson-polish-20261203.py:
- nr = today+7 + sha1(slug)%7 keeps mass-due cohorts spread ~daily
- no_th=True when the landed body already carries Thai (or a prior
  exemption exists); OMITTED on Thai-free non-exempt so the door's
  free LiteLLM translation lane still runs and mints no wrongful
  exemption
- content html-escaped quote=False (~25% shorter than quote=True,
  byte-identical html_to_wikitext output — verified 2026-12-03);
  every flagged body is <9K escaped, far under BODY_MAX=20000 so the
  silent-truncation bug (OPS-1672) cannot bite this pass
- learned_at/next_review/status preserved by the door on re-file;
  next_review passed explicitly as the spaced-review override

Usage:
  python3 .dispatch-scratch/lesson-polish-20261204.py --plan
  python3 .dispatch-scratch/lesson-polish-20261204.py --run
  python3 .dispatch-scratch/lesson-polish-20261204.py --verify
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
SNAPSHOT = Path(__file__).resolve().parent / "lessons-snapshot.json"
TODAY = date.today().isoformat()
NR_BASE = date(2026, 12, 11)          # today+7
NR_SPREAD = 7                        # stagger window in days
SRC_ENUM = {"chat", "voice", "link"}


def _t_omen_models_pointer(c: str) -> str:
    """R3:no-pointer — additive SSOT/KB pointer inside the EN body,
    before the ---- / === ไทย === tail. Idempotent."""
    if "SSOT/KB pointer" in c:
        return c
    anchor = "\n----\n\n=== ไทย ==="
    assert anchor in c, "thai tail anchor missing"
    ptr = ("\nSSOT/KB pointer: fleet model routing + tier policy lives in "
           "docs/ssot/infrastructure/ssot.model-routing.yml (t0/t1 local "
           "lanes incl. omen ollama :11434, omen GPU ceiling measured); "
           "gateway lanes + spend ledger in "
           "docs/ssot/infrastructure/ssot.llm-gateway.yml; tony-omen "
           "hardware inventory in "
           "docs/ssot/infrastructure/ssot.hardware.yml.\n")
    return c.replace(anchor, ptr + anchor, 1)


TRANSFORMS = {
    "lesson-6b97f4617b12": _t_omen_models_pointer,
}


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


def audit(lessons: list) -> list:
    return [la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                         l.get("next_review", ""), l.get("content", "") or "")
            for l in lessons]


def _src(meta_src: str) -> str:
    s = (meta_src or "chat").strip()
    return s if s in SRC_ENUM else "link"


def nr_for(slug: str) -> str:
    """Staggered spaced-review date: base+7d plus a deterministic
    0..6 day spread so mass-due cohorts never re-align on one date."""
    h = int(hashlib.sha1(slug.encode()).hexdigest()[:8], 16)
    return (NR_BASE + timedelta(days=h % NR_SPREAD)).isoformat()


def _thai_free(content: str) -> bool:
    return not any("\u0e00" <= ch <= "\u0e7f" for ch in content)


def build_ops(lessons: list) -> list:
    """-> [(slug, desc, body_dict)] for every R1/R3/R4-flagged lesson."""
    by_slug = {l["slug"]: l for l in lessons}
    rows = audit(lessons)
    ops = []
    for r in rows:
        pf = [f for f in r["flags"]
              if f.startswith(("R1:", "R3:", "R4:"))]
        if not pf:
            continue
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
        # next_review: overdue/no-next-review get the staggered fresh
        # date; anything else keeps its current value (explicit, so the
        # door's preserve-merge can't drift).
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
                f"flags={','.join(pf)}")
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
        except Exception as e:  # noqa: BLE001 — timeout/reset retry
            last = e
            time.sleep(15 * (i + 1))
    raise last


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--plan"
    if mode == "--verify":
        # fresh fetch, not the snapshot — verify against live state
        SNAPSHOT.unlink(missing_ok=True)
        lessons = fetch_lessons()
        rows = audit(lessons)
        prows = la.polish_rows(rows)
        counts = {}
        for r in rows:
            for f in r["flags"]:
                counts[f] = counts.get(f, 0) + 1
        print(f"verify: {len(rows)} lessons, {len(prows)} polish-flagged; "
              f"sig={la.flag_signature(prows)}")
        print(json.dumps(counts, indent=1))
        for r in prows:
            print(" ", r["slug"], r["topic"], r["flags"])
        return 0

    lessons = fetch_lessons()
    ops = build_ops(lessons)
    print(f"audit: {len(lessons)} lessons; polish-flagged ops={len(ops)}")
    if mode == "--plan":
        nr_dist = {}
        for _, desc, body in ops:
            if body:
                nr_dist[body["next_review"]] = \
                    nr_dist.get(body["next_review"], 0) + 1
        print("next_review distribution:", json.dumps(nr_dist, indent=1))
        for slug, desc, _ in ops:
            print(" -", desc)
        return 0
    if mode != "--run":
        print(__doc__)
        return 2

    # probe: first writeable op doubles as the health check (idempotent —
    # deterministic next_review means a re-run lands the same values).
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
            first = False          # probe already wrote this one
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
    # one retry sweep for transient failures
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
