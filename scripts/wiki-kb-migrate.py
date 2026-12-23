#!/usr/bin/env python3
"""Migrate human-grade CMS/MDDB content to the wiki KB: namespace
(card cms-to-wiki-human-content-migration, batch 2 of the
wiki-canonical-review-surface decision; batch 1 = lessons+reports).

Scope (2026-11-19 assessment inventory, audience boundary = human reads
to review/learn/reference; machine telemetry stays CMS):

  kb-operations/*    -> KB:Operations/*
  kb-features/*      -> KB:Features/*
  kb-system/*        -> KB:System/*
  kb-development/*   -> KB:Development/*
  documents/*        -> KB:Documents/*
  ada-cms-pages "Research & notes" nav section (domains research,
    architecture, ada, chaba-core, memory, direction; digests/archive/
    memory-inspect excluded) -> KB:Research/*
  ada-cms-pages "Bench" nav section (domains bench, lab; same
    exclusions, plus per-host nest-<host> machine reports) -> KB:Bench/*

Writes go through the board-api /wiki/page door (KB: allowlisted since
wiki-kb-namespace-registration; every write is readback-verified
server-side, OPS-2450). Sources are stamped meta-only via
PATCH /v1/update (meta map is REPLACED — existing meta is merged
client-side first).

  default: dry-run — build the full page plan, print counts + samples.
  --apply:   POST each page + stamp each source meta.
  --out FILE: write the inventory->namespace mapping JSONL.
  --only FAM: restrict to one family (Operations|Features|System|
              Development|Documents|Research|Bench).
  --limit N / --sleep S / --state FILE (resume: applied keys skipped).
"""
import argparse, json, re, sys, time, urllib.error, urllib.request
from pathlib import Path

try:
    import dispatch_repos as dr
    API = dr.board_api_base()
except Exception:
    API = "https://idc03.taila0626a.ts.net:10000"

MDDB = "http://100.102.134.91:11027/v1"
MIGRATED_AT = "2026-12-19"

FAMILIES = {
    "Operations":  {"collection": "kb-operations"},
    "Features":    {"collection": "kb-features"},
    "System":      {"collection": "kb-system"},
    "Development": {"collection": "kb-development"},
    "Documents":   {"collection": "documents"},
}
RESEARCH_DOMAINS = {"research", "architecture", "ada", "chaba-core",
                    "memory", "direction"}
BENCH_DOMAINS = {"bench", "lab"}
# per-host nest bench pages are regenerated machine reports — telemetry
# class, excluded from the human surface (keeps Bench ~ spec's ~21).
BENCH_HOST_RE = re.compile(r"^nest-(con01|idc02|idc03|mn01|tony-)")
EXCLUDED_STATUS = {"superseded", "archived", "retracted", "expired"}


# ---------------------------------------------------------------- http

def post_json(url, payload, timeout=120, method="POST"):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method=method,
        headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(
            f"{url} -> {e.code}: {e.read()[:300].decode('utf-8', 'replace')}")


def mddb_export(collection):
    """Yield doc dicts from POST /v1/export (JSONL)."""
    req = urllib.request.Request(
        f"{MDDB}/export", data=json.dumps({"collection": collection}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            line = line.strip()
            if line:
                yield json.loads(line)


def mddb_update_meta(collection, key, lang, meta):
    return post_json(f"{MDDB}/update", method="PATCH", timeout=60, payload={
        "collection": collection, "key": key, "lang": lang, "meta": meta})


# ------------------------------------------------------- markdown->wiki

_ENT = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}


def _esc(text):
    return "".join(_ENT.get(c, c) for c in text)


def _unscape_braces(text):
    # literal {{ }} outside code/fences would invoke templates
    return text.replace("{{", "&#123;&#123;").replace("}}", "&#125;&#125;")


_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_MD_LINK_RE = re.compile(r"!?\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
_ITALIC_RE = re.compile(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])")
_UNDER_RE = re.compile(r"(?<![\w])_([^_\n]+?)_(?![\w])")


def _md_link(m):
    label, url = m.group(1), m.group(2)
    if m.group(0).startswith("!"):
        return f"[{url} {label or url}]"
    if url.startswith(("http://", "https://", "mailto:")):
        return f"[{url} {label or url}]" if label else url
    # relative/internal md link — target doesn't exist on the wiki
    return f"''{label}''" if label else ""


def inline(text):
    """Markdown inline -> wikitext inline. `code` spans are stashed
    first so markdown emphasis inside them can't fire; restored as
    <code><nowiki>…</nowiki></code> so templates/links stay literal."""
    codes = []

    def _stash(m):
        codes.append(m.group(1))
        return f"\x00C{len(codes) - 1}\x00"

    t = _INLINE_CODE_RE.sub(_stash, text)
    t = _esc(t)
    t = _MD_LINK_RE.sub(_md_link, t)
    t = _BOLD_RE.sub(r"'''\1'''", t)
    t = _ITALIC_RE.sub(r"''\1''", t)
    t = _UNDER_RE.sub(r"''\1''", t)
    t = _unscape_braces(t)

    def _restore(m):
        raw = codes[int(m.group(1))].replace("</nowiki>", "")
        return f"<code><nowiki>{raw}</nowiki></code>"

    return re.sub("\x00C(\\d+)\x00", _restore, t)


def _convert_table(block):
    rows = []
    for ln in block:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells):
            continue  # separator row
        rows.append(cells)
    if not rows:
        return [""]
    out = ["{| class=\"wikitable\""]
    header, body = rows[0], rows[1:]
    out.append("|-\n! " + " !! ".join(inline(c) for c in header))
    for r in body:
        out.append("|-\n| " + " || ".join(inline(c) for c in r))
    out.append("|}")
    return out


def _convert_list(block):
    out = []
    depth = 0
    for raw in block:
        m = re.match(r"^(\s*)(?:(\d+)\.|([-*+]))\s+(.*)$", raw)
        if not m:
            break
        indent = len(m.group(1)) // 2
        ordered = bool(m.group(2))
        want = min(indent + 1, 6)
        while depth > want:
            depth -= 1
        while depth < want:
            depth += 1
        marker = ("#" if ordered else "*") * depth
        out.append(f"{marker} {inline(m.group(4))}")
    return out


_LIST_RE = re.compile(r"^\s*(?:(\d+)\.|([-*+]))\s+")


def md_to_wikitext(md):
    md = md or ""
    lines = md.split("\n")
    # strip YAML frontmatter
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() in ("---", "..."):
                lines = lines[j + 1:]
                break
    out, i = [], 0
    in_fence = False
    fence_lang = ""
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            if not in_fence:
                in_fence, fence_lang = True, stripped[3:].strip()
                out.append("<mermaid>" if fence_lang == "mermaid" else "<pre>")
            else:
                in_fence = False
                out.append("</mermaid>" if fence_lang == "mermaid" else "</pre>")
                fence_lang = ""
            i += 1
            continue
        if in_fence:
            out.append(_esc(line))
            i += 1
            continue
        if not stripped:
            out.append("")
            i += 1
            continue
        if re.match(r"^\s*\|", line):
            block = []
            while i < len(lines) and re.match(r"^\s*\|", lines[i]):
                block.append(lines[i])
                i += 1
            out.extend(_convert_table(block))
            continue
        if _LIST_RE.match(line):
            block = []
            while i < len(lines) and (_LIST_RE.match(lines[i])
                                      or not lines[i].strip()):
                if lines[i].strip():
                    block.append(lines[i])
                i += 1
            out.extend(_convert_list(block))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            lvl = len(m.group(1))
            out.append("=" * lvl + " " + inline(m.group(2).strip())
                       + " " + "=" * lvl)
            i += 1
            continue
        if re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", line):
            out.append("----")
            i += 1
            continue
        if re.match(r"^\s*>", line):
            block = []
            while i < len(lines) and re.match(r"^\s*>", lines[i]):
                block.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = "<br>\n".join(inline(b) for b in block)
            out.append(f"<blockquote>\n{inner}\n</blockquote>")
            continue
        out.append(inline(line))
        i += 1
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # strip C0 controls (except \n\t) — e.g. ANSI \x1b[31m escapes inside
    # log snippets; MediaWiki normalizes them away on save and the
    # OPS-2450 readback then fails on a same-length diff
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    return text.strip()


# ------------------------------------------------------------- selection

def _m1(meta, name):
    v = (meta or {}).get(name) or []
    return v[0] if v else ""


def _leaf(key):
    leaf = re.sub(r"\.md$", "", key)
    leaf = re.sub(r"[#<>\[\]{}|]", "-", leaf).strip("-.")
    return leaf[:1].upper() + leaf[1:] if leaf else ""


def select_cms_pages():
    """ada-cms-pages -> {family: [doc,...]} for the two human subsets.
    One doc per key, en preferred."""
    by_key = {}
    for d in mddb_export("ada-cms-pages"):
        k = d.get("key", "")
        if not k:
            continue
        cur = by_key.get(k)
        if cur is None or (d.get("lang") == "en"
                           and cur.get("lang") != "en"):
            by_key[k] = d
    out = {"Research": [], "Bench": []}
    for k, d in sorted(by_key.items()):
        meta = d.get("meta") or {}
        kind, role = _m1(meta, "kind"), _m1(meta, "report_role")
        status, domain = _m1(meta, "status"), _m1(meta, "domain")
        if kind not in ("report", "page") or kind == "archive":
            continue
        if role == "digest" or status in EXCLUDED_STATUS:
            continue
        if domain in RESEARCH_DOMAINS:
            out["Research"].append(d)
        elif domain in BENCH_DOMAINS and not BENCH_HOST_RE.match(k):
            out["Bench"].append(d)
    return out


def iter_sources(only=None):
    """Yields (family, doc) pairs."""
    for fam, cfg in FAMILIES.items():
        if only and fam != only:
            continue
        for d in mddb_export(cfg["collection"]):
            if d.get("key"):
                yield fam, cfg["collection"], d
    if not only or only in ("Research", "Bench"):
        pages = select_cms_pages()
        for fam in ("Research", "Bench"):
            if only and fam != only:
                continue
            for d in pages[fam]:
                yield fam, "ada-cms-pages", d


def wiki_title(family, key):
    return f"KB:{family}/{_leaf(key)}"


def page_for(family, collection, doc):
    meta = doc.get("meta") or {}
    key, lang = doc.get("key", ""), doc.get("lang") or "en"
    title = wiki_title(family, key)
    if collection == "documents":
        names = meta.get("page_names") or []
        display = names[0] if names else key
    else:
        display = _m1(meta, "title") or key
    body = md_to_wikitext(doc.get("contentMd") or "")
    cats = f"[[Category:KB-{family}]] [[Category:KB-Migrated]]"
    footer = (
        "\n\n----\n"
        f"<!-- src:{collection}/{key} -->\n"
        f"''Migrated from CMS (MDDB {collection}/{key}, lang {lang}) on "
        f"{MIGRATED_AT} — the wiki is the canonical human surface "
        "(decision wiki-canonical-review-surface); the CMS doc is "
        "stamped meta.wiki_title.''\n"
        f"[[KB:{family}/Index|{family} index]] · [[KB:Index|KB index]]\n"
        f"{cats}")
    return {
        "wiki_title": title,
        "collection": collection, "key": key, "lang": lang,
        "display": display,
        "meta": meta,
        "wikitext": (body + footer).strip(),
    }


def index_page(family, pages):
    lines = [f"Machine-generated index of KB:{family} — rebuilt by "
             "scripts/wiki-kb-migrate.py; do not hand-edit.\n"]
    for p in sorted(pages, key=lambda p: p["display"].lower()):
        leaf = p["wiki_title"].split("/", 1)[1]
        lines.append(f"* [[{p['wiki_title']}|{p['display']}]]"
                     f" — {p['collection']}/{p['key']}")
    text = "\n".join(lines) + \
        f"\n\n[[Category:KB-{family}]] [[Category:KB-Index]]"
    return {"wiki_title": f"KB:{family}/Index", "collection": "",
            "key": "", "lang": "en", "display": f"{family} index",
            "meta": {}, "wikitext": text}


def kb_index(families):
    parts = ["KB: — human-grade content migrated from CMS/MDDB "
             "(card cms-to-wiki-human-content-migration). Machine "
             "telemetry stays in CMS.\n"]
    for fam in families:
        parts.append(f"* [[KB:{fam}/Index|KB:{fam}]]")
    parts.append("\n[[Category:KB-Index]]")
    return {"wiki_title": "KB:Index", "collection": "", "key": "",
            "lang": "en", "display": "KB index", "meta": {},
            "wikitext": "\n".join(parts)}


# ---------------------------------------------------------------- apply

def door_post(api, path, body):
    return post_json(f"{api}{path}", body, timeout=180)


def apply_page(api, p, sleep, retries=4):
    body = {"title": p["wiki_title"], "wikitext": p["wikitext"],
            "summary": f"cms->wiki batch2 migrate {p['collection']}/"
                       f"{p['key']}", "from": "devin"}
    if p["collection"]:
        body["markers"] = [f"src:{p['collection']}/{p['key']}"]
    last = None
    for attempt in range(retries):
        try:
            r = door_post(api, "/wiki/page", body)
            if sleep:
                time.sleep(sleep)
            return r
        except Exception as e:
            last = e
            msg = str(e)
            # 503 'remote write lock busy' + 502 upstream are transient —
            # the door serializes wiki writes behind a lock.
            if not re.search(r"\b(502|503|429)\b|lock busy|timed? ?out",
                             msg):
                raise
            wait = 10 * (attempt + 1)
            m = re.search(r"retry_after_s\"?: ?([0-9.]+)", msg)
            if m:
                wait = float(m.group(1)) + 2
            time.sleep(min(wait, 60))
    raise last


def _save_state(path, state):
    tmp = path + ".tmp"
    Path(tmp).write_text(json.dumps(state, indent=1))
    Path(tmp).replace(path)


def stamp_source(p):
    """Meta-only PATCH marking the CMS doc as migrated (meta map is
    replaced wholesale — merge onto the exported meta)."""
    meta = {}
    for k, v in (p["meta"] or {}).items():
        if v is None:
            continue  # null meta values (e.g. documents page_dhash)
        meta[k] = list(v) if isinstance(v, list) else [v]
    meta["wiki_title"] = [p["wiki_title"]]
    meta["migrated_at"] = [MIGRATED_AT]
    meta["migrated_by"] = ["wiki-kb-migrate batch2"]
    return mddb_update_meta(p["collection"], p["key"], p["lang"], meta)


# ------------------------------------------------------------------ main

def restamp(state_path):
    """Idempotent re-stamp: for every applied key in the state file,
    GET the live doc meta and PATCH it only when wiki_title is absent.
    Used to recover stamps lost to mddb restarts / meta-shape bugs."""
    state = json.loads(Path(state_path).read_text())
    ok = skip = fail = 0
    for skey, info in sorted(state.items()):
        collection, key, lang = skey.split("|", 2)
        try:
            doc = post_json(f"{MDDB}/get",
                            {"collection": collection, "key": key,
                             "lang": lang}, timeout=60)
        except Exception as e:
            fail += 1
            print(f"GET-FAIL {skey}: {str(e)[:160]}", file=sys.stderr)
            continue
        meta = doc.get("meta") or {}
        if _m1(meta, "wiki_title"):
            skip += 1
            continue
        merged = {}
        for k, v in meta.items():
            if v is None:
                continue
            merged[k] = list(v) if isinstance(v, list) else [v]
        merged["wiki_title"] = [info["wiki_title"]]
        merged["migrated_at"] = [MIGRATED_AT]
        merged["migrated_by"] = ["wiki-kb-migrate batch2"]
        try:
            mddb_update_meta(collection, key, lang, merged)
            ok += 1
        except Exception as e:
            fail += 1
            print(f"STAMP-FAIL {skey}: {str(e)[:160]}", file=sys.stderr)
    print(f"restamp: {ok} stamped, {skip} already stamped, {fail} failed")
    return 1 if fail else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.15)
    ap.add_argument("--workers", type=int, default=1,
                    help="parallel /wiki/page writers (content pages only; "
                         "index pages still go last)")
    ap.add_argument("--state", default=".wiki-kb-migrate-state.json")
    ap.add_argument("--no-stamp", action="store_true",
                    help="skip the CMS meta stamp after a successful write")
    ap.add_argument("--api", default=API)
    ap.add_argument("--restamp", action="store_true",
                    help="re-stamp CMS meta for every key in --state "
                         "that lacks meta.wiki_title (idempotent)")
    a = ap.parse_args()

    if a.restamp:
        return restamp(a.state)

    state = {}
    if Path(a.state).exists():
        try:
            state = json.loads(Path(a.state).read_text())
        except json.JSONDecodeError:
            # a killed run can leave a torn write — keep a .bak and restart
            Path(a.state + ".torn").write_text(Path(a.state).read_text())
            state = {}

    pages, errors = [], []
    fam_pages = {}
    n = 0
    for family, collection, doc in iter_sources(a.only or None):
        n += 1
        if a.limit and n > a.limit:
            break
        try:
            p = page_for(family, collection, doc)
        except Exception as e:
            errors.append({"collection": collection,
                           "key": doc.get("key"), "error": str(e)[:200]})
            continue
        pages.append(p)
        fam_pages.setdefault(family, []).append(p)
    for fam in fam_pages:
        pages.append(index_page(fam, fam_pages[fam]))
    if fam_pages:
        pages.append(kb_index(sorted(fam_pages)))

    if a.out:
        Path(a.out).write_text(
            "\n".join(json.dumps(
                {"wiki_title": p["wiki_title"], "collection": p["collection"],
                 "key": p["key"], "lang": p["lang"],
                 "display": p["display"]}, ensure_ascii=False)
                for p in pages) + "\n")
        print(f"wrote {a.out}", file=sys.stderr)
    for e in errors:
        print(f"  BUILD-ERROR {e['collection']}/{e['key']}: {e['error']}",
              file=sys.stderr)

    if not a.apply:
        fams = {}
        for p in pages:
            fam = p["wiki_title"].split(":", 1)[1].split("/", 1)[0]
            fams[fam] = fams.get(fam, 0) + 1
        print(f"{len(pages)} pages planned ({len(errors)} build errors)")
        for f, c in sorted(fams.items()):
            print(f"  KB:{f}/*: {c}")
        for p in pages[:8]:
            print(f"  {p['wiki_title']}")
        print("dry-run — pass --apply to write via /wiki/page")
        return 1 if errors else 0

    todo = [p for p in pages
            if not (p["collection"] and
                    f"{p['collection']}|{p['key']}|{p['lang']}" in state)]
    skipped = len(pages) - len(todo)

    def _write(p):
        try:
            apply_page(a.api, p, a.sleep if a.workers == 1 else 0)
            return p, None
        except Exception as e:
            return p, str(e)[:200]

    ok = fail = stamp_fail = 0
    if a.workers > 1 and todo:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(
                max_workers=a.workers) as ex:
            for p, err in ex.map(_write, todo):
                if err:
                    fail += 1
                    print(f"FAIL {p['wiki_title']}: {err}",
                          file=sys.stderr)
                    continue
                ok += 1
                if p["collection"]:
                    state[f"{p['collection']}|{p['key']}|{p['lang']}"] = {
                        "wiki_title": p["wiki_title"], "at": MIGRATED_AT}
                    _save_state(a.state, state)
                if p["collection"] and not a.no_stamp:
                    try:
                        stamp_source(p)
                    except Exception as e:
                        stamp_fail += 1
                        print(f"STAMP-FAIL {p['collection']}/"
                              f"{p['key']}: {str(e)[:160]}",
                              file=sys.stderr)
    else:
        for p in todo:
            p2, err = _write(p)
            if err:
                fail += 1
                print(f"FAIL {p2['wiki_title']}: {err}", file=sys.stderr)
                continue
            ok += 1
            if p2["collection"]:
                state[f"{p2['collection']}|{p2['key']}|{p2['lang']}"] = {
                    "wiki_title": p2["wiki_title"], "at": MIGRATED_AT}
                _save_state(a.state, state)
            if p2["collection"] and not a.no_stamp:
                try:
                    stamp_source(p2)
                except Exception as e:
                    stamp_fail += 1
                    print(f"STAMP-FAIL {p2['collection']}/{p2['key']}: "
                          f"{str(e)[:160]}", file=sys.stderr)
    print(f"\n{ok} written, {skipped} already-applied, {fail} failed, "
          f"{stamp_fail} stamp failures, {len(errors)} build errors")
    return 1 if (fail or errors or stamp_fail) else 0


if __name__ == "__main__":
    sys.exit(main())
