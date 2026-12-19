#!/usr/bin/env python3
"""fanout — one query, concurrent probes across every declared search index.

Card OPS-1843 phase C. The declared contract for WHAT is searched lives in
docs/ssot/infrastructure/ssot.search-indexes.yml; this script is the read
side — it fans the same query out to every reachable source in parallel
and merges the hits with per-source freshness stamps, so a find trusts
only indexes the weekly search-index-audit says are fresh.

Sources (all read-only, stdlib only):
  mddb      MDDB cross-search over live-discovered collections (each
            plane's /v1/stats, minus test/scratch noise; static fallback
            in MDDB_COLLECTIONS) — content plane :11027 (chaba-*/kb-*/
            ada-cms-*) + primary :11023 (banks, digests); :11023 copies
            of content collections are parked pre-split residue
            (MEM-0545)
  repo      git grep over docs/ssot/** + docs/ada-memory/** in this checkout
  board     grep over docs/ssot/kanban/cards/*.yml (the card substrate)
  gdrive    rclone cat of gdrive:bank-statements/{_manifest,index/*.jsonl}
  hotmail   ssh tony-dell grep over ~/hotmail-meta.jsonl (Graph sweep)
  pdf-index ssh tony-dell sqlite3 FTS5 over ~/bank-harvest/pdf-index.db
  alerts    ssh tony-dell grep over ~/bank-alerts/*.jsonl (body index)
  bank-txns ssh tony-dell sqlite3 LIKE probe over ~/bank-harvest/txns.db
            (structured txn rows — description/counterparty/channel/doc)
  yomi      ssh tony-dell sqlite3 FTS5 over
            ~/.local/share/yomi/search-index.db (LINE chats; private —
            excluded_chats filtered)

Remote sources degrade gracefully: unreachable host / missing tool marks
the source `error`, never kills the run. Sources are threads; each has
its own timeout.

Usage:
  fanout.py "Noble Park Zone A" [--sources mddb,repo,gdrive] [--limit 5]
          [--json] [--timeout 25]

Run from any chaba checkout (repo/board sources grep THIS checkout).

Query guidance: the grep/sqlite probes (repo, board, hotmail,
pdf-index, alerts, bank-txns, yomi) prefer every-term matches and fall
back to partial (all-but-one-term) matches marked `"partial": true`
when nothing matches fully — prefer full hits, treat partials as
leads. gdrive is the exception: its manifest lines are filenames, so
it OR-matches by design (loose leads, not verified hits). The probes
also cannot cross language: an English query will not match Thai
alert/message bodies (MDDB's semantic leg is the paraphrase/Thai
path). Exact tokens (counterparty names, refs, amounts) beat
descriptive phrases.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MDDB = os.environ.get("MDDB_URL", "http://100.102.134.91:11023/v1").rstrip("/")
MDDB_CMS = os.environ.get("MDDB_CMS_URL",
                          "http://100.102.134.91:11027/v1").rstrip("/")
# base -> collections FALLBACK, used only when a plane's /v1/stats is
# unreachable. Live discovery (mddb_collection_map) is the primary path:
# the hardcoded map drifted to ~11 of ~56 collections and missed
# ada-ha-bank-purchase, devin-lesson-bank, job-runs, infrastructure-ssot.
# Content-plane collections must query :11027 — their :11023 copies are
# frozen pre-split residue. ada-ha-bank-* memory banks and the digest
# collections live on the primary :11023; the ops plane :11025 has no
# embedding provider so cross-search can't reach it.
MDDB_COLLECTIONS = {
    MDDB: ["ada-ha-bank-projects-tony", "ada-ha-bank-general",
           "ada-ha-bank-people", "yomi-digest", "ops-digests"],
    MDDB_CMS: ["ada-cms-pages", "chaba-lessons", "kb-operations",
               "kb-system", "kb-development", "kb-features"],
}

# Near-empty and probe/test collections never deserve a cross-search slot.
MDDB_EXCLUDE = re.compile(
    r"(^|[-_])(test|scratch|probe|capacity|verify)([-_]|$)", re.I)
MDDB_MIN_DOCS = 3
DELL = os.environ.get("FANOUT_DELL_HOST", "tony-dell")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", DELL]

GREP_FILE_CAP = 12


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / ".git").exists():
            return p
    return Path.cwd()


def sh(args, timeout=25, inp=None):
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=timeout, input=inp)


def http_json(url, payload, timeout=25):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def terms_of(query):
    return [t for t in re.split(r"\s+", query.strip()) if t]


def esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _sub(code, **params):
    """Fill __NAME__ placeholders with json.dumps'd params — safe because
    json.dumps output is a valid python literal."""
    for k, v in params.items():
        code = code.replace("__%s__" % k, json.dumps(v))
    return code


# ---------------------------------------------------------------- sources

def _cross_search(base, collections, query, limit, timeout):
    payload = {"targetCollections": collections, "query": query,
               "limit": limit * 3}
    # cross-search embeds the query via ollama (:11436) which fails
    # ~1/3 of calls with a 400 — retry a few times, each attempt ~13s.
    data = None
    for attempt in range(3):
        try:
            data = http_json(f"{base}/cross-search", payload, timeout)
            break
        except urllib.error.HTTPError as e:
            if e.code not in (400, 429, 500, 502, 503) or attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    return data.get("results") or []


def _stats_collections(base):
    """Collection names holding >=MDDB_MIN_DOCS docs on one MDDB plane,
    or None when /v1/stats is unreachable (caller falls back)."""
    try:
        req = urllib.request.Request(f"{base}/stats")
        with urllib.request.urlopen(req, timeout=10) as r:
            stats = json.loads(r.read())
    except Exception:
        return None
    out = set()
    for c in stats.get("collections") or []:
        name = c.get("name") or ""
        if (c.get("documentCount") or 0) >= MDDB_MIN_DOCS \
                and not MDDB_EXCLUDE.search(name):
            out.add(name)
    return out


def mddb_collection_map():
    """base -> collections for src_mddb, discovered live per plane.

    New collections join finds without a code change. The CMS plane
    (:11027) is canonical for content collections — any name it serves
    is dropped from :11023, where frozen pre-split residue copies linger.
    Each plane falls back to its static MDDB_COLLECTIONS slice when
    /v1/stats is unreachable, so a stats outage never shrinks coverage
    below the old hardcoded floor.
    """
    cms = _stats_collections(MDDB_CMS)
    if cms is None:
        return dict(MDDB_COLLECTIONS)
    primary = _stats_collections(MDDB)
    if primary is None:
        primary = set()
    primary = (primary | set(MDDB_COLLECTIONS.get(MDDB, []))) - cms
    return {MDDB: sorted(primary), MDDB_CMS: sorted(cms)}


def src_mddb(query, limit, timeout):
    results, errors = [], []
    for base, collections in mddb_collection_map().items():
        if not collections:
            continue
        try:
            results.extend(_cross_search(base, collections, query,
                                         limit, timeout))
        except Exception as e:
            errors.append(e)
    if not results and errors:
        raise errors[0]
    hits = []
    ranked = sorted(results, key=lambda r: -(r.get("score") or 0))[:limit]
    for it in ranked:
        doc = it.get("document") or {}
        meta = doc.get("meta") or {}
        title = meta.get("title")
        hits.append({
            "ref": f"{it.get('collection')}:{doc.get('key')}",
            "title": (title[0] if isinstance(title, list) else title) or "",
            "snippet": re.sub(r"\s+", " ",
                              (doc.get("contentMd") or "")[:220]),
            "score": round(it.get("score") or 0, 3),
        })
    return {"hits": hits, "freshness": {"kind": "live-api"}}


def _grep_all_terms(root, globs, terms):
    """Files matching EVERY term (fixed-string, case-insensitive) under
    globs — one git grep -ilF per term, intersected. Returns
    ({path: score}, partial): score is match-line count on the full
    path, term-coverage on the near-miss fallback (partial=True),
    capped at GREP_FILE_CAP files."""
    sets = []
    for t in terms:
        r = sh(["git", "-C", str(root), "grep", "-ilF", t, "--"] + globs,
               timeout=30)
        if r.returncode not in (0, 1):
            raise RuntimeError(r.stderr.strip()[:200] or "git grep failed")
        sets.append(set(f for f in r.stdout.splitlines() if f.strip()))
    if not sets:
        return {}, False
    common = set.intersection(*sets)
    if not common and len(sets) > 1:
        # recall fallback: files matching MOST terms — coverage = in
        # how many per-term sets the file appears (all-but-one+)
        cov = {}
        for s in sets:
            for f in s:
                cov[f] = cov.get(f, 0) + 1
        need = max(1, len(sets) - 1)
        near = sorted((f for f, c in cov.items() if c >= need),
                      key=lambda f: (-cov[f], f))[:GREP_FILE_CAP]
        return {f: cov[f] for f in near}, True
    # rank by total matching lines (one alternation count per file)
    pat = "|".join(re.escape(t) for t in terms)
    scored = []
    for f in sorted(common):
        rr = sh(["git", "-C", str(root), "grep", "-icE", pat, "--", f],
                timeout=15)
        try:
            n = int(rr.stdout.strip() or 0)
        except ValueError:
            n = 0
        scored.append((n, f))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return {f: n for n, f in scored[:GREP_FILE_CAP]}, False


def src_repo(query, limit, timeout):
    root = repo_root()
    files, partial = _grep_all_terms(
        root, ["docs/ssot/**/*.yml", "docs/ada-memory/**/*.md"],
        terms_of(query))
    hits = [{"ref": f, "matches": n,
             **({"partial": True} if partial else {})}
            for f, n in files.items()]
    return {"hits": hits[:limit],
            "freshness": {"kind": "checkout", "ref": root.name}}


def src_board(query, limit, timeout):
    root = repo_root()
    card_dir = root / "docs/ssot/kanban/cards"
    terms = [t.lower() for t in terms_of(query)]
    hits = []
    partial = []
    need = max(1, len(terms) - 1) if len(terms) > 2 else 1
    for p in sorted(card_dir.glob("*.yml")):
        try:
            txt = p.read_text(errors="replace").lower()
        except OSError:
            continue
        cov = sum(1 for t in terms if t in txt)
        if cov == len(terms):
            hits.append({"ref": f"card:{p.stem}", "title": p.stem})
        elif cov >= need:
            partial.append((cov, p.stem))
        if len(hits) >= limit:
            break
    if len(hits) < limit:
        for cov, stem in sorted(partial, reverse=True):
            hits.append({"ref": f"card:{stem}", "title": stem,
                         "partial": True})
            if len(hits) >= limit:
                break
    return {"hits": hits,
            "freshness": {"kind": "checkout", "ref": root.name}}


def src_gdrive(query, limit, timeout):
    terms = terms_of(query)
    pat = re.compile("|".join(re.escape(t) for t in terms), re.I)
    hits = []
    idx = sh(["rclone", "lsf", "gdrive:bank-statements/index/",
              "--files-only"], timeout=timeout)
    files = ["gdrive:bank-statements/_manifest.jsonl"]
    if idx.returncode == 0:
        files += [f"gdrive:bank-statements/index/{n.strip()}"
                  for n in idx.stdout.splitlines() if n.strip()]
    for remote in files[:12]:
        r = sh(["rclone", "cat", remote], timeout=timeout * 2)
        if r.returncode != 0:
            continue
        for line in r.stdout.splitlines():
            if pat.search(line):
                hits.append({"ref": remote, "snippet": line.strip()[:240]})
                if len(hits) >= limit:
                    break
        if len(hits) >= limit:
            break
    return {"hits": hits, "freshness": {"kind": "gdrive-index"}}


def _remote_python(code, timeout):
    """Run python source on the remote host via `ssh host python3 -`
    (program on stdin — survives any quoting)."""
    r = sh(SSH + ["python3", "-"], timeout=timeout, inp=code)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200])
    return r.stdout


def src_hotmail(query, limit, timeout):
    code = _sub(r'''
import json, os, time
terms = __TERMS__
lim = __LIMIT__
path = os.path.expanduser("~/hotmail-meta.jsonl")
age_h = None
try:
    age_h = round((time.time() - os.stat(path).st_mtime) / 3600, 1)
except OSError:
    pass
hits = []
part = []
need = max(1, len(terms) - 1) if len(terms) > 2 else 1
try:
    with open(path, "r", errors="replace") as f:
        for line in f:
            low = line.lower()
            cov = sum(1 for t in terms if t in low)
            if cov == len(terms):
                try:
                    d = json.loads(line)
                    hits.append({"ref": str(d.get("id") or ""),
                                 "title": str(d.get("subject") or "")[:120],
                                 "snippet": str(d.get("from_name")
                                                 or d.get("from") or "")[:80],
                                 "date": str(d.get("date")
                                             or d.get("receivedDateTime") or "")})
                except Exception:
                    hits.append({"ref": "", "title": "",
                                 "snippet": line.strip()[:160]})
            elif cov >= need and len(terms) > 1:
                part.append((cov, line))
                if len(part) > 500:
                    part.sort(key=lambda x: -x[0])
                    del part[500:]
            if len(hits) >= lim:
                break
    for cov, line in sorted(part, key=lambda x: -x[0])[:lim]:
        if len(hits) >= lim:
            break
        try:
            d = json.loads(line)
            hits.append({"ref": str(d.get("id") or ""),
                         "title": str(d.get("subject") or "")[:120],
                         "snippet": str(d.get("from_name")
                                         or d.get("from") or "")[:80],
                         "date": str(d.get("date")
                                     or d.get("receivedDateTime") or ""),
                         "partial": True})
        except Exception:
            hits.append({"ref": "", "title": "",
                         "snippet": line.strip()[:160],
                         "partial": True})
except OSError as e:
    print(json.dumps({"error": str(e)[:160]}))
    raise SystemExit
print(json.dumps({"age_hours": age_h, "hits": hits}))
''', TERMS=[t.lower() for t in terms_of(query)], LIMIT=limit)
    data = json.loads(_remote_python(code, timeout))
    if data.get("error"):
        raise RuntimeError(data["error"])
    return {"hits": data.get("hits") or [],
            "freshness": {"kind": "file-jsonl",
                          "path": "tony-dell:~/hotmail-meta.jsonl",
                          "age_hours": data.get("age_hours")}}


def src_pdf_index(query, limit, timeout):
    match = " AND ".join('"%s"' % esc(t) for t in terms_of(query))
    code = _sub(r'''
import json, os, sqlite3, time
match = __MATCH__
lim = __LIMIT__
db = os.path.expanduser("~/bank-harvest/pdf-index.db")
age_h = None
try:
    age_h = round((time.time() - os.stat(db).st_mtime) / 3600, 1)
except OSError:
    pass
hits = []
err = None
try:
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    rows = con.execute(
        "SELECT path, snippet(fts, 1, char(171), char(187), "
        "char(8230), 12) FROM fts WHERE fts MATCH ? LIMIT ?",
        (match, lim)).fetchall()
    if not rows and " AND " in match:
        # recall fallback: OR-match ranked by bm25 — near-miss docs
        # still surface, marked partial
        orm = match.replace(" AND ", " OR ")
        rows = con.execute(
            "SELECT path, snippet(fts, 1, char(171), char(187), "
            "char(8230), 12) FROM fts WHERE fts MATCH ?"
            " ORDER BY rank LIMIT ?",
            (orm, lim)).fetchall()
        con.close()
        hits = [{"ref": r[0], "snippet": (r[1] or "")[:240],
                 "partial": True} for r in rows]
    else:
        con.close()
        hits = [{"ref": r[0], "snippet": (r[1] or "")[:240]}
                for r in rows]
except Exception as e:
    err = str(e)[:160]
print(json.dumps({"age_hours": age_h, "hits": hits, "error": err}))
''', MATCH=match, LIMIT=limit)
    data = json.loads(_remote_python(code, timeout))
    if data.get("error"):
        raise RuntimeError(data["error"])
    return {"hits": data.get("hits") or [],
            "freshness": {"kind": "sqlite-fts",
                          "path": "tony-dell:~/bank-harvest/pdf-index.db",
                          "age_hours": data.get("age_hours")}}


def src_alerts(query, limit, timeout):
    code = _sub(r'''
import glob, json, os, time
terms = __TERMS__
lim = __LIMIT__
hits = []
part = []
need = max(1, len(terms) - 1) if len(terms) > 2 else 1
def emit(d, partial=False):
    h = {"ref": os.path.basename(d.get("_file", "")),
         "title": str(d.get("subject") or d.get("title") or "")[:120],
         "snippet": str(d.get("from") or d.get("sender") or "")[:80]}
    if partial:
        h["partial"] = True
    return h
newest = 0
for p in sorted(glob.glob(os.path.expanduser("~/bank-alerts/*.jsonl"))):
    try:
        newest = max(newest, os.stat(p).st_mtime)
    except OSError:
        pass
    try:
        with open(p, "r", errors="replace") as f:
            for line in f:
                low = line.lower()
                cov = sum(1 for t in terms if t in low)
                if cov == len(terms):
                    try:
                        d = json.loads(line)
                        d["_file"] = p
                        hits.append(emit(d))
                    except Exception:
                        hits.append({"ref": os.path.basename(p),
                                     "title": "",
                                     "snippet": line.strip()[:160]})
                elif cov >= need and len(terms) > 1:
                    part.append((cov, p, line))
                    if len(part) > 500:
                        part.sort(key=lambda x: -x[0])
                        del part[500:]
                if len(hits) >= lim:
                    break
    except OSError:
        pass
    if len(hits) >= lim:
        break
for cov, p, line in sorted(part, key=lambda x: -x[0])[:lim]:
    if len(hits) >= lim:
        break
    try:
        d = json.loads(line)
        d["_file"] = p
        hits.append(emit(d, partial=True))
    except Exception:
        hits.append({"ref": os.path.basename(p), "title": "",
                     "snippet": line.strip()[:160], "partial": True})
age_h = round((time.time() - newest) / 3600, 1) if newest else None
print(json.dumps({"age_hours": age_h, "hits": hits}))
''', TERMS=[t.lower() for t in terms_of(query)], LIMIT=limit)
    data = json.loads(_remote_python(code, timeout))
    return {"hits": data.get("hits") or [],
            "freshness": {"kind": "dir-jsonl",
                          "path": "tony-dell:~/bank-alerts/",
                          "age_hours": data.get("age_hours")}}


def src_bank_txns(query, limit, timeout):
    terms = [t.lower() for t in terms_of(query)]
    code = _sub(r'''
import json, os, sqlite3, time
terms = __TERMS__
lim = __LIMIT__
db = os.path.expanduser("~/bank-harvest/txns.db")
age_h = None
try:
    age_h = round((time.time() - os.stat(db).st_mtime) / 3600, 1)
except OSError:
    pass
hits = []
err = None
try:
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    hay = ("lower(bank || ' ' || coalesce(account,'') || ' ' || "
           "coalesce(description,'') || ' ' || coalesce(counterparty,'')"
           " || ' ' || coalesce(channel,'') || ' ' || coalesce(doc,''))")
    where = " AND ".join(hay + " LIKE ?" for _ in terms)
    fuzzy = False
    rows = con.execute(
        "SELECT id, bank, posted_date, description, counterparty,"
        " debit, credit, channel, doc, currency FROM txns WHERE " + where
        + " ORDER BY posted_date DESC LIMIT ?",
        tuple("%" + t + "%" for t in terms) + (lim,)).fetchall()
    if not rows and len(terms) > 1:
        # recall fallback: any-term match ranked by term coverage
        cov = " + ".join("(%s LIKE ?)" % hay for _ in terms)
        anyw = " OR ".join("(%s LIKE ?)" % hay for _ in terms)
        rows = con.execute(
            "SELECT id, bank, posted_date, description, counterparty,"
            " debit, credit, channel, doc, currency, " + cov + " AS _cov"
            " FROM txns WHERE " + anyw +
            " ORDER BY _cov DESC, posted_date DESC LIMIT ?",
            tuple("%" + t + "%" for t in terms) * 2 + (lim,)).fetchall()
        fuzzy = True
    con.close()
    for r in rows:
        amt = ("%.2f" % r[5]) if r[5] else ("-%.2f" % r[6] if r[6] else "")
        if amt and r[9] and r[9] != "THB":
            amt += " " + r[9]
        desc = (r[3] or "")[:80]
        cpty = r[4] or ""
        h = {
            "ref": "txns:%d" % r[0],
            "title": ("%s %s %s" % (r[1], r[2], cpty or desc))[:120],
            "snippet": ("%s %s | %s" % (r[2], amt, desc))[:200],
            "date": str(r[2] or "")}
        if fuzzy:
            h["partial"] = True
        hits.append(h)
except Exception as e:
    err = str(e)[:160]
print(json.dumps({"age_hours": age_h, "hits": hits, "error": err}))
''', TERMS=terms, LIMIT=limit)
    data = json.loads(_remote_python(code, timeout))
    if data.get("error"):
        raise RuntimeError(data["error"])
    return {"hits": data.get("hits") or [],
            "freshness": {"kind": "sqlite",
                          "path": "tony-dell:~/bank-harvest/txns.db",
                          "age_hours": data.get("age_hours")}}


def src_yomi(query, limit, timeout):
    """LINE message index on tony-dell (yomi MCP's search-index.db).
    LIKE probe — NOT FTS MATCH: the FTS5 table uses the default
    tokenizer which can't split Thai (no spaces => one giant token),
    so MATCH misses Thai substrings entirely. 4.5k rows makes a LIKE
    scan trivial. excluded_chats filtered as cheap insurance."""
    terms = [t.lower() for t in terms_of(query)]
    code = _sub(r'''
import datetime, json, os, sqlite3, time
terms = __TERMS__
lim = __LIMIT__
db = os.path.expanduser("~/.local/share/yomi/search-index.db")
age_h = None
try:
    # writes land in the WAL — freshness is the newest of db/wal/shm
    mt = max(os.stat(db + s).st_mtime
             for s in ("", "-wal", "-shm")
             if os.path.exists(db + s))
    age_h = round((time.time() - mt) / 3600, 1)
except OSError:
    pass
hits = []
err = None
try:
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    hay = ("lower(coalesce(chatName,'') || ' ' ||"
           " coalesce(fromName,'') || ' ' || search_text)")
    where = " AND ".join(hay + " LIKE ?" for _ in terms)
    fuzzy = False
    rows = con.execute(
        "SELECT messageId, chatId, chatName, fromName, createdTime,"
        " substr(search_text, 1, 400)"
        " FROM messages"
        " WHERE " + where +
        " AND chatId NOT IN (SELECT chatId FROM excluded_chats)"
        " ORDER BY createdTime DESC LIMIT ?",
        tuple("%" + t + "%" for t in terms) + (lim,)).fetchall()
    if not rows and len(terms) > 1:
        cov = " + ".join("(%s LIKE ?)" % hay for _ in terms)
        anyw = " OR ".join("(%s LIKE ?)" % hay for _ in terms)
        rows = con.execute(
            "SELECT messageId, chatId, chatName, fromName, createdTime,"
            " substr(search_text, 1, 400), " + cov + " AS _cov"
            " FROM messages"
            " WHERE " + anyw +
            " AND chatId NOT IN (SELECT chatId FROM excluded_chats)"
            " ORDER BY _cov DESC, createdTime DESC LIMIT ?",
            tuple("%" + t + "%" for t in terms) * 2 + (lim,)).fetchall()
        fuzzy = True
    con.close()
    for r in rows:
        ts = r[4] or 0
        if ts > 1e12:
            ts /= 1000
        try:
            date = datetime.datetime.fromtimestamp(
                ts).strftime("%Y-%m-%d")
        except Exception:
            date = ""
        h = {
            "ref": "yomi:%s:%s" % (r[1], r[0]),
            "title": ("%s / %s" % (r[2] or "?", r[3] or "?"))[:120],
            "snippet": (r[5] or "")[:220],
            "date": date}
        if fuzzy:
            h["partial"] = True
        hits.append(h)
except Exception as e:
    err = str(e)[:160]
print(json.dumps({"age_hours": age_h, "hits": hits, "error": err}))
''', TERMS=terms, LIMIT=limit)
    data = json.loads(_remote_python(code, timeout))
    if data.get("error"):
        raise RuntimeError(data["error"])
    return {"hits": data.get("hits") or [],
            "freshness": {"kind": "sqlite-fts",
                          "path": "tony-dell:~/.local/share/yomi/search-index.db",
                          "age_hours": data.get("age_hours")}}


SOURCES = {
    "mddb": src_mddb,
    "repo": src_repo,
    "board": src_board,
    "gdrive": src_gdrive,
    "hotmail": src_hotmail,
    "pdf-index": src_pdf_index,
    "alerts": src_alerts,
    "bank-txns": src_bank_txns,
    "yomi": src_yomi,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("query")
    ap.add_argument("--sources", default=",".join(SOURCES),
                    help="comma list (default: all)")
    ap.add_argument("--limit", type=int, default=5,
                    help="max hits per source (default 5)")
    ap.add_argument("--timeout", type=int, default=25,
                    help="per-source seconds (default 25)")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable output")
    args = ap.parse_args()

    wanted = [s.strip() for s in args.sources.split(",") if s.strip()]
    unknown = [s for s in wanted if s not in SOURCES]
    if unknown:
        ap.error(f"unknown sources: {', '.join(unknown)} "
                 f"(have: {', '.join(SOURCES)})")

    t0 = time.time()
    results = {}
    with ThreadPoolExecutor(max_workers=len(wanted)) as ex:
        futs = {ex.submit(SOURCES[s], args.query, args.limit,
                          args.timeout): s for s in wanted}
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                results[name] = {"hits": [], "error": str(e)[:200],
                                 "freshness": {"kind": "unreachable"}}

    elapsed = round(time.time() - t0, 1)
    if args.json:
        print(json.dumps({"query": args.query, "elapsed_s": elapsed,
                          "sources": results}, indent=2,
                         ensure_ascii=False))
        return 0

    total = sum(len(r.get("hits") or []) for r in results.values())
    print(f'query: "{args.query}" — {len(wanted)} sources, {elapsed}s, '
          f"{total} hits\n")
    for name in wanted:
        r = results[name]
        fresh = r.get("freshness") or {}
        age = fresh.get("age_hours")
        age_s = f" age={age}h" if age is not None else ""
        err = f" ERROR: {r['error']}" if r.get("error") else ""
        print(f"[{name}] {len(r.get('hits') or [])} hits "
              f"({fresh.get('kind', '?')}{age_s}){err}")
        for h in (r.get("hits") or []):
            ref = h.get("ref") or ""
            title = h.get("title") or ""
            snip = h.get("snippet") or ""
            line = f"  - {ref}" + (f"  {title}" if title else "")
            print(line)
            if snip:
                print(f"      {snip[:180]}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
