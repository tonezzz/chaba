#!/usr/bin/env python3
"""news-retention.py — retention policy for the WP `news` CPT + lab JSONL.

Card news-retention-prune (OPS-2297). Two scopes, dry-run by default:

  wp      Trash `news` posts older than --retention-days (default 90).
          Reversible — status=trash, never delete. Exempt: digest
          parents (slug d-* — the curated summary layer news-digest
          maintains), sticky posts, and news-situation flags
          (meta.situation watching|pinned, or the situation-watching /
          situation-pinned tag mirror that covers flags written before
          chaba-boards 0.6.0 registered the meta keys). Report: counts
          per category x age-bucket. --apply writes, capped at
          --max-apply per run; a nonzero apply posts one summary line
          to the card.

  jsonl   Gzip experiments/gold-thb-usd-causality/data/
          news_headlines_YYYY-MM.jsonl files whose month is more than
          --older-than-months (default 12) old — the month-index rule
          means every record in the file is already >N months old —
          with a hard floor of --min-age-days (default 90) so the ~30d
          eval window and OPS-2290 alignment are never touched.
          Archives to <name>.jsonl.gz in place; the original is removed
          only after the archive verifies byte-identical.

Usage:
    news-retention.py --scope wp                      # dry-run report
    news-retention.py --scope wp --apply              # trash old items
    news-retention.py --scope wp --retention-days 60  # tighter policy
    news-retention.py --scope jsonl                   # dry-run report
    news-retention.py --scope jsonl --apply           # gzip old months
    news-retention.py --scope jsonl --data-dir /tmp/x # elsewhere

Env:
    WP_BOARDS_ENV        path to wp-boards.env (parsed, never sourced)
    LAB_NEWS_DATA_DIR    override the jsonl data dir (default: the gold
                         lab's data/ under this repo)
    NEWS_RETENTION_CARD  board card id for the apply summary comment
                         (default news-retention-prune; empty disables)
    BOARD_API            board-api base (default idc03 tailscale :10000)
"""
import argparse
import base64
import gzip
import json
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ENV_PATH = os.environ.get(
    "WP_BOARDS_ENV",
    os.path.expanduser("~/.config/secrets/wp-boards.env"))
_HERE = Path(__file__).resolve()
# scripts/ada/news-retention.py -> repo root is two levels up; a bare
# /tmp copy (ad-hoc verification runs) has no repo root — the jsonl
# scope then relies on --data-dir / LAB_NEWS_DATA_DIR.
REPO = _HERE.parents[2] if len(_HERE.parents) > 2 else _HERE.parent
LAB_DATA = Path(os.environ.get(
    "LAB_NEWS_DATA_DIR",
    REPO / "experiments/gold-thb-usd-causality/data"))
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = os.environ.get("NEWS_RETENTION_CARD", "news-retention-prune")
SITUATION_STATES = {"watching", "pinned"}
SITUATION_TAGS = {"situation-watching", "situation-pinned"}
DIGEST_SLUG_RE = re.compile(r"^d-")
JSONL_RE = re.compile(r"^news_headlines_(\d{4})-(\d{2})\.jsonl$")
FIELDS = ("id,slug,date,date_gmt,parent,status,categories,tags,sticky,"
          "link,title,meta")


def log(msg):
    print(msg, flush=True)


# ------------------------------------------------------------------ WP scope

def load_wp_env(path):
    env = {}
    for line in open(path):
        m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
        if m:
            env[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    for k in ("WP_SITE_URL", "WP_APP_USER", "WP_APP_PASSWORD"):
        if k not in env:
            sys.exit(f"missing {k} in {path}")
    return env


class WP:
    def __init__(self):
        env = load_wp_env(ENV_PATH)
        self.base = env["WP_SITE_URL"].rstrip("/")
        tok = base64.b64encode(
            f'{env["WP_APP_USER"]}:{env["WP_APP_PASSWORD"]}'.encode()).decode()
        self.h = {"Authorization": f"Basic {tok}",
                  "Content-Type": "application/json",
                  "User-Agent": "chaba-news-retention/1.0"}

    def api(self, route, data=None):
        u = (f"{self.base}/index.php?rest_route="
             f"{urllib.parse.quote(route, safe='/&=')}")
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(
            u, data=body, headers=self.h,
            method="POST" if data is not None else "GET")
        return json.loads(urllib.request.urlopen(req, timeout=60).read())

    def get_all(self, route, cap=200):
        """Paginate a WP REST collection route (per_page=100) to the end.
        Params ride as real query args (&-joined, per the sibling
        scripts' convention — rest_route carries only the path)."""
        out = []
        for page in range(1, cap + 1):
            r = self.api(f"{route}&per_page=100&page={page}")
            if not isinstance(r, list) or not r:
                break
            out.extend(r)
            if len(r) < 100:
                break
        return out


def age_days(post):
    """Whole days since publish, from date_gmt (unambiguous UTC)."""
    d = (post.get("date_gmt") or post.get("date") or "")[:19]
    try:
        dt = datetime.strptime(d, "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - dt).days


def card_comment(text):
    if not CARD_ID:
        return
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/comment",
            data=json.dumps({"id": CARD_ID, "from": "chaba",
                             "text": text[:900]}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        log(f"  ! card comment failed: {e}")


def scope_wp(args):
    wp = WP()
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=args.retention_days)
              ).isoformat(timespec="seconds")
    route = (f"/wp/v2/news&status=publish&before={cutoff}"
             f"&_fields={FIELDS}")
    posts = wp.get_all(route)
    log(f"scope=wp {'APPLY' if args.apply else 'DRY-RUN'} "
        f"retention={args.retention_days}d cutoff={cutoff} "
        f"publish-posts-before-cutoff={len(posts)}")

    cats = {c["id"]: c.get("slug") or str(c["id"])
            for c in wp.get_all("/wp/v2/categories&_fields=id,slug")}
    tag_names = {t["id"]: (t.get("name") or "").lower()
                 for t in wp.get_all("/wp/v2/tags&_fields=id,name")}
    sit_tag_ids = {i for i, n in tag_names.items() if n in SITUATION_TAGS}

    exempt = Counter()
    candidates = []
    for p in posts:
        slug = p.get("slug") or ""
        if DIGEST_SLUG_RE.match(slug):
            exempt["digest-parent(d-*)"] += 1
            continue
        if p.get("sticky"):
            exempt["sticky"] += 1
            continue
        st = str((p.get("meta") or {}).get("situation") or ""
                 ).strip().lower()
        if st in SITUATION_STATES:
            exempt[f"situation-meta:{st}"] += 1
            continue
        if set(p.get("tags") or []) & sit_tag_ids:
            exempt["situation-tag"] += 1
            continue
        candidates.append(p)

    r = args.retention_days
    edges = [(r, 2 * r - 1, f"{r}-{2 * r - 1}d"),
             (2 * r, 4 * r - 1, f"{2 * r}-{4 * r - 1}d"),
             (4 * r, None, f"{4 * r}d+")]

    def bucket(days):
        if days is None:
            return "?"
        for lo, hi, label in edges:
            if days >= lo and (hi is None or days <= hi):
                return label
        return f"<{r}d"  # unreachable — `before` already filtered

    matrix = {}
    totals = Counter()
    for p in candidates:
        b = bucket(age_days(p))
        cat_slugs = [cats.get(c, str(c))
                     for c in (p.get("categories") or [])] or ["(none)"]
        for cs in cat_slugs:
            matrix.setdefault(cs, Counter())[b] += 1
            totals[b] += 1

    buckets = [label for _, _, label in edges] + ["?"]
    log(f"exempt: {dict(exempt) or '{}'}")
    log(f"trash candidates: {len(candidates)}")
    header = f"{'category':<22}" + "".join(f"{b:>12}" for b in buckets) \
        + f"{'total':>8}"
    log(header)
    for cs in sorted(matrix):
        row = matrix[cs]
        log(f"{cs:<22}" + "".join(f"{row.get(b, 0):>12}" for b in buckets)
            + f"{sum(row.values()):>8}")
    log(f"{'TOTAL':<22}" + "".join(f"{totals.get(b, 0):>12}"
                                  for b in buckets)
        + f"{len(candidates):>8}")
    for p in sorted(candidates,
                    key=lambda p: p.get("date_gmt") or "")[:5]:
        t = re.sub(r"<[^>]+>", "", (p.get("title") or {})
                   .get("rendered", "")).strip()
        log(f"  oldest: {p.get('date_gmt', '?')[:10]} id={p['id']} "
            f"{t[:70]!r}")

    if not args.apply:
        log("dry-run — rerun with --apply to trash "
            f"(cap --max-apply={args.max_apply}/run)")
        return 0

    candidates.sort(key=lambda p: p.get("date_gmt") or p.get("date") or "")
    todo = candidates[:args.max_apply]
    trashed = failed = 0
    for p in todo:
        try:
            wp.api(f"/wp/v2/news/{p['id']}", {"status": "trash"})
            trashed += 1
        except Exception as e:
            failed += 1
            log(f"  ! trash {p['id']} failed: {e}")
    log(f"apply: trashed={trashed} failed={failed} "
        f"deferred={(len(candidates) - len(todo))}")
    if trashed:
        ex = ", ".join(f"{k}={v}" for k, v in exempt.most_common()) or "none"
        card_comment(
            f"wp-news-retention --apply: trashed {trashed} news items "
            f"older than {r}d (scanned {len(posts)} publish posts; "
            f"exempt: {ex}; failed {failed}; deferred "
            f"{len(candidates) - len(todo)} to next run). Reversible via "
            f"WP admin trash / REST status=publish.")
    return 1 if failed else 0


# ---------------------------------------------------------------- jsonl scope

def month_end(y, m):
    nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return nxt - timedelta(days=1)


def gzip_in_place(path):
    """Archive path -> path.gz; verify byte-identical, then unlink."""
    gz_path = path.with_name(path.name + ".gz")
    st = path.stat()
    tmp = gz_path.with_name(gz_path.name + ".tmp")
    with open(path, "rb") as fin, open(tmp, "wb") as raw:
        with gzip.GzipFile(filename=path.name, mode="wb", fileobj=raw,
                           mtime=int(st.st_mtime)) as gz:
            shutil.copyfileobj(fin, gz, 1024 * 1024)
    with gzip.open(tmp, "rb") as f:
        if f.read() != path.read_bytes():
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"gzip verify failed for {path.name}")
    tmp.replace(gz_path)
    path.unlink()
    return st.st_size, gz_path.stat().st_size


def scope_jsonl(args):
    data_dir = Path(args.data_dir or LAB_DATA)
    if not data_dir.is_dir():
        sys.exit(f"data dir not found: {data_dir}")
    free_gb = shutil.disk_usage(data_dir).free / 1e9
    log(f"scope=jsonl {'APPLY' if args.apply else 'DRY-RUN'} "
        f"data-dir={data_dir} free={free_gb:.1f}GB "
        f"older-than-months={args.older_than_months} "
        f"min-age-days={args.min_age_days}")

    today = date.today()
    archived = kept = skipped = 0
    saved = 0
    for path in sorted(data_dir.glob("news_headlines_*.jsonl*")):
        name = path.name
        m = JSONL_RE.match(name)
        gz_path = path.with_name(name + ".gz")
        if name.endswith(".gz") or gz_path.exists():
            skipped += 1
            log(f"  ~ skip {name} (already archived or gz present)")
            continue
        if not m:
            skipped += 1
            log(f"  ~ skip {name} (not news_headlines_YYYY-MM.jsonl)")
            continue
        y, mo = int(m.group(1)), int(m.group(2))
        months_old = (today.year * 12 + today.month) - (y * 12 + mo)
        age_d = (today - month_end(y, mo)).days
        eligible = (months_old > args.older_than_months
                    and age_d >= args.min_age_days)
        if not eligible:
            kept += 1
            log(f"  ~ keep {name} (months_old={months_old} "
                f"age={age_d}d)")
            continue
        if args.apply:
            try:
                raw_sz, gz_sz = gzip_in_place(path)
                archived += 1
                saved += raw_sz - gz_sz
                log(f"  + gzipped {name} {raw_sz}B -> {gz_sz}B")
            except Exception as e:
                log(f"  ! gzip {name} failed: {e}")
                return 1
        else:
            archived += 1
            log(f"  ~ would gzip {name} ({path.stat().st_size}B, "
                f"months_old={months_old}, age={age_d}d)")
    log(f"summary: {'archived' if args.apply else 'would-archive'}="
        f"{archived} kept={kept} skipped={skipped} "
        f"reclaimed={saved / 1e6:.2f}MB")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scope", required=True, choices=["wp", "jsonl"])
    ap.add_argument("--apply", action="store_true",
                    help="write changes (default is dry-run report)")
    ap.add_argument("--retention-days", type=int, default=90,
                    help="wp: trash publish items older than this "
                         "(default 90)")
    ap.add_argument("--max-apply", type=int, default=500,
                    help="wp: cap trash writes per --apply run "
                         "(default 500; remainder next run)")
    ap.add_argument("--older-than-months", type=int, default=12,
                    help="jsonl: file month must be more than this many "
                         "months old (default 12)")
    ap.add_argument("--min-age-days", type=int, default=90,
                    help="jsonl: hard floor — never touch files whose "
                         "month ended less than this many days ago "
                         "(default 90; the ~30d eval window + OPS-2290)")
    ap.add_argument("--data-dir", help="jsonl: override data dir")
    args = ap.parse_args()
    if args.scope == "wp":
        return scope_wp(args)
    return scope_jsonl(args)


if __name__ == "__main__":
    sys.exit(main())
