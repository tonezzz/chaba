#!/usr/bin/env python3
"""info_find.py — shared planner + source adapters for the portable
info-find capability (card devnest-info-find-skill / DEV-0230).

One stdlib-only module shared by every surface:

  - the portable Agent Skill (.agents/skills/info-find/) — a
    conversational agent runs `plan`, executes the agent-tool sources
    (mcp call, web, github precedent) with its own tools, and merges
    them over the local sources this module executes directly;
  - the read-only OpenCode lane profile
    (evals/opencode-lane/profiles/info-find/) — its bash allowlist
    permits ONLY this script;
  - a future queued research executor — import the same functions,
    never re-implement routing.

Contract:
  plan      query -> intent -> per-source use_* flags + search specs.
  run       execute the locally-runnable sources; emit one unified,
            ranked, cited result JSON. Sources that need agent tools
            are 'deferred' (a conversational agent merges them) or
            'unavailable' (--offline).
  isolation cache + audit under
            ~/.cache/devin/info-find/<project>/sessions/<session>/ —
            project from the checkout basename, session from
            --session / $DEVIN_SESSION_ID / pid; both are sanitized so
            no session can escape or share another's dir.
  fail-safe every adapter returns a status envelope; a source that
            raises, times out or is denied is reported in `sources`
            and never crashes the run or starves the other sources.

CLI:
    plan  --query Q [--session S] [--project P] [--root DIR]
          [--quick] [--web] [--max-results N]
    run   --query Q [same] [--sources a,b,c] [--offline]
    record --session S --result '<json>' [--project P] [--root DIR]
    mddb-health [--url U]
    mcp-policy [domain] [--root DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "devnest.info-find/v1"
REPO = Path(__file__).resolve().parents[2]

# all sources the capability knows; local = runnable inside this
# process, agent = need the invoking agent's own tools
SOURCES_LOCAL = ("ssot", "code", "health", "mddb", "mcp", "fanout",
                 "ansible")
SOURCES_AGENT = ("web", "github")
SOURCES_ALL = SOURCES_LOCAL + SOURCES_AGENT

# rank order (SKILL step 12): semantic docs first, official web second,
# github precedent third, SSOT fourth, code last. fanout sits with web —
# it is the broad declared-source recall layer (OPS-2428); ansible sits
# with it — the board-api playbook catalog is a live structured index,
# not a repo grep (OPS-3657/OPS-3746).
RANK = {"mddb": 0, "web": 1, "github": 2, "fanout": 1, "ansible": 1,
        "ssot": 3, "health": 3, "mcp": 4, "code": 5}

STATUS_OK = "ok"
STATUS_SKIPPED = "skipped"       # planner did not route to it
STATUS_DEFERRED = "deferred"     # needs an agent tool the caller has
STATUS_UNAVAILABLE = "unavailable"  # reachable check failed / denied
STATUS_ERROR = "error"           # adapter raised

INTENTS = ("mcp", "service-health", "ssot", "code", "web", "explore",
           "ansible", "general-doc")

DEFAULT_MDDB_URL = os.environ.get(
    "INFO_FIND_MDDB_URL", "http://100.102.134.91:11027").rstrip("/")
DEFAULT_MDDB_COLLECTIONS = [
    c for c in os.environ.get(
        "INFO_FIND_MDDB_COLLECTIONS",
        "infrastructure-ssot,chaba-docs,chaba-lessons,devin-kb"
    ).split(",") if c.strip()]

# board-api base — the unified mutation+discovery door (OPS-3657). The
# ansible catalog adapter is read-only; override for other deployments.
BOARD_API_URL = os.environ.get(
    "INFO_FIND_BOARD_API",
    "https://idc03.taila0626a.ts.net:10000").rstrip("/")

MDDB_HEALTH_TIMEOUT = 5
MDDB_SEARCH_TIMEOUT = 15
MAX_FILE_BYTES = 512 * 1024
MAX_RESULTS_PER_SOURCE = 8

# dirs never searched — keep local adapters cheap and inside the
# project tree
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__",
             "dist", "build", ".cache", ".next", ".idea", ".tox",
             "coverage", ".mypy_cache",
             # bundled/minified app assets (stacks/web/public/apps/*/
             # assets/) — hundreds of term matches in generated JS
             # drowned real implementation files in code searches
             "assets"}
SKIP_FILES_RE = re.compile(r"template.*\.yml$|\.min\.js$|package-lock"
                           r"|yarn\.lock|\.pyc$")

CODE_EXTS = (".mjs", ".js", ".ts", ".py", ".sh", ".yml", ".yaml")

_STOP = {"the", "a", "an", "and", "or", "for", "with", "what", "whats",
         "is", "are", "was", "were", "how", "do", "does", "did", "can",
         "we", "our", "you", "your", "to", "of", "in", "on", "at",
         "it", "its", "that", "this", "any", "all", "use", "used",
         "tell", "me", "about", "show", "find", "get", "list", "give",
         "where", "when", "which", "who", "why", "there", "here",
         "from", "into", "out", "up", "down", "have", "has", "had",
         "be", "been", "being", "not", "no", "yes", "if", "then",
         "than", "so", "such", "as", "by"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_name(s, default: str) -> str:
    """Sanitize a project/session id into a single safe path component.
    '..', separators and empty results collapse to the default — no
    session may land in or traverse into another's directory."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(s or "")).strip(".-")
    if not s or s == "..":
        s = default
    return s[:64]


def project_of(root: Path) -> str:
    """Project = repo name. In a linked worktree the `.git` pointer file
    names the main checkout (`<main>/.git/worktrees/<name>`), so all
    worktrees of one repo share the project's cache namespace while
    sessions stay isolated beneath it."""
    try:
        git = root / ".git"
        if git.is_file():
            for ln in git.read_text().splitlines():
                if ln.startswith("gitdir:"):
                    gd = Path(ln.split(":", 1)[1].strip())
                    if gd.parent.name == "worktrees" and \
                            gd.parents[1].name == ".git":
                        return _safe_name(gd.parents[2].name, "unknown")
    except (OSError, IndexError):
        pass
    return _safe_name(root.resolve().name, "unknown")


def session_of(cli_session: str | None) -> str:
    return _safe_name(
        cli_session or os.environ.get("DEVIN_SESSION_ID")
        or str(os.getpid()), "anon")


def cache_base(project: str) -> Path:
    return Path(os.environ.get(
        "INFO_FIND_CACHE",
        str(Path.home() / ".cache" / "devin" / "info-find"))) / project


def session_dir(project: str, session: str) -> Path:
    return cache_base(project) / "sessions" / session


def query_terms(query: str, limit: int = 8) -> list:
    terms, seen = [], set()
    for w in re.findall(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", query.lower()):
        if len(w) < 3 or w in _STOP or w in seen:
            continue
        seen.add(w)
        terms.append(w)
        if len(terms) >= limit:
            break
    return terms or [query.lower()[:40]]


def _term_re(query: str):
    return re.compile("|".join(re.escape(t) for t in query_terms(query)),
                      re.IGNORECASE)


# ------------------------------------------------------------ intent

# Trade-specific terms only route to `web` inside the trade project —
# the trade app retired 2026-12-12 and these words ("split", "swap",
# "dividend") misfire on ordinary chaba queries (OPS-3746).
_TRADE_TERMS = (r"stock|swap|restructuring|corporate action|dividend"
                r"|split|amalgamation|settrade|banpu|ptt|price jump")
_WEB_GENERIC = (r"news|current event|google|web search|web|external")


def classify(query: str, project: str = "") -> str:
    """query -> intent. Same routing table as the original
    .devin/skills/info-find planner plus the documented `explore`
    intent (feature/option expansion -> internal first, then the
    GitHub precedent rung, then generic web) and the `ansible`
    intent (playbook/inventory discovery -> board-api catalog first,
    OPS-3657). `project` gates the retired-trade terms."""
    q = query.lower()
    if re.search(r"(\b|^)(mcp|mcp-call|mcp-tool|mcp server)(\b|$)", q):
        return "mcp"
    # bare "inventory" is NOT ansible — host inventories live in SSOT;
    # only ansible/playbook vocabulary routes here (OPS-3746 test: "fleet
    # host inventory and tailscale addresses" misclassified as ansible)
    if re.search(
        r"(\b|^)(ansible|playbook|playbooks|ansible-run)(\b|$)"
        r"|ansible/playbooks|playbooks/", q):
        return "ansible"
    if re.search(
        r"(\b|^)(service|down|restart|status|health|container|podman"
        r"|docker|systemctl|systemd|logs)(\b|$)", q):
        return "service-health"
    web_terms = _WEB_GENERIC
    if project == "trade":
        web_terms = _TRADE_TERMS + "|" + _WEB_GENERIC
    if re.search(r"(\b|^)(" + web_terms + r")(\b|$)", q):
        return "web"
    if re.search(
        r"(\b|^)(ssot|config/ssot|docs/ssot|focus|jobs|infrastructure"
        r"|services|terminology|health|improvements|playlive|preset)"
        r"(\b|$)", q):
        return "ssot"
    if re.search(
        r"(what exists|what's out there|whats out there|any tool|"
        r"any library|any option|options? for|alternatives?|"
        r"standard procedure|precedent|who else|prior art|explore|"
        r"can we use|could we use|should we adopt|expand|extend)"
        , q):
        return "explore"
    if re.search(
        r"(\b|^)(file|function|class|script|code|where|grep|"
        r"search.*code|implementation|bug)(\b|$)", q):
        return "code"
    return "general-doc"


def build_plan(query: str, session: str, project: str, *,
               quick: bool = False, force_web: bool = False,
               max_results: int = 5) -> dict:
    intent = "web" if force_web else classify(query, project)
    doc_intents = ("ssot", "general-doc", "code", "explore", "ansible")
    use = {
        "use_mddb": not quick and intent in doc_intents,
        "use_ssot": intent in ("ssot", "general-doc", "service-health",
                               "code", "explore", "ansible"),
        "use_grep": intent in ("code", "general-doc", "service-health",
                               "explore", "ansible"),
        "use_health": intent == "service-health",
        "use_mcp": intent == "mcp",
        # the board-api playbook catalog is the authoritative index for
        # ansible-discovery queries (OPS-3657); remote -> quick skips it
        "use_ansible": intent == "ansible" and not quick,
        # fanout is the declared-source recall layer — every non-quick
        # intent benefits (OPS-2428); quick stays local-only
        "use_fanout": not quick,
        # explore adds the GitHub precedent rung between internal
        # sources and generic web (SKILL step 4a)
        "use_github": intent == "explore" and not quick,
        "use_web": intent in ("web", "explore") and not quick,
    }
    return {
        "schema": SCHEMA,
        "query": query,
        "session": session,
        "project": project,
        "intent": intent,
        **use,
        "web_query": query,
        "quick": quick,
        "max_results": max_results,
        "cache_dir": str(session_dir(project, session)),
        "audit_path": str(session_dir(project, session)
                          / "audit.ndjson"),
        "ssot_glob": "**/ssot/**/*.yml",
        "code_glob": "**/*.{" + ",".join(e.lstrip(".")
                                        for e in CODE_EXTS) + "}",
        "health_glob": "**/ssot*health*.yml",
        "mcp_policy_glob": "**/ssot.mcp-tools.yml",
        "board_api": BOARD_API_URL,
        "mddb_url": DEFAULT_MDDB_URL,
        "mddb_collections": list(DEFAULT_MDDB_COLLECTIONS),
    }


# --------------------------------------------------------- adapters

def _env(source: str, status: str, **kw) -> dict:
    return {"source": source, "status": status, "results": [], **kw}


def _walk_files(root: Path, want) -> "list[Path]":
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if SKIP_FILES_RE.search(fn):
                continue
            p = Path(dirpath) / fn
            if want(p):
                out.append(p)
    return out


def _scan(p: Path, term_rxs, root: Path, hits: list,
          per_file_cap: int = 80) -> None:
    """Record matching lines with the SET of query terms each line
    hits — distinct-term coverage is the relevance signal (a verbose
    report mentioning 'deploy' 140x must not outrank the file that
    implements deploy+lock)."""
    try:
        if p.stat().st_size > MAX_FILE_BYTES:
            return
        n = 0
        with p.open("r", errors="replace") as f:
            for i, line in enumerate(f, 1):
                terms = [ti for ti, rx in term_rxs if rx.search(line)]
                if terms:
                    hits.append({"path": str(p.relative_to(root)),
                                 "line": i, "terms": terms,
                                 "excerpt": line.strip()[:300]})
                    n += 1
                    if n >= per_file_cap:
                        break
    except (OSError, UnicodeError):
        return


GIT_GREP_LINE_CAP = 200_000      # total parsed lines, memory bound


def _git_grep_lines(root: Path, term: str) -> "dict | None":
    """`git grep -n -i -F -e <term>` -> {path: [(lineno, text)]}.
    One call per query term; git does the whole-repo scan in C, so
    coverage is complete (no walk-order truncation) and no file is
    re-read in python. None = git unavailable -> caller falls back."""
    args = ["git", "-C", str(root), "grep", "-n", "-i", "-F",
            "-e", term]
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           timeout=60)
    except Exception:
        return None
    if r.returncode == 1:
        return {}                       # term absent repo-wide
    if r.returncode != 0:
        return None
    out: dict = {}
    for ln in r.stdout.splitlines():
        m = re.match(r"^([^:]+):(\d+):(.*)$", ln)
        if not m:
            continue
        path, num, text = m.group(1), int(m.group(2)), m.group(3)
        out.setdefault(path, []).append((num, text))
    return out


def _grep_results(root: Path, want, query: str, max_results: int) -> list:
    terms = query_terms(query)
    hits: list = []
    # git fast path: per-term grep -n gives file->lines directly;
    # merge into per-file {terms, count, excerpt} with NO file reads
    per_term = [_git_grep_lines(root, t) for t in terms]
    if all(d is not None for d in per_term):
        by_file: dict = {}
        total_lines = 0
        for ti, lines_map in enumerate(per_term):
            for path, lines in (lines_map or {}).items():
                p = root / path
                try:
                    if not p.is_file() or not want(p):
                        continue
                except (OSError, ValueError):
                    continue
                rel = path
                d = by_file.setdefault(rel, {"path": rel, "count": 0,
                                             "terms": set(), "lines": [],
                                             "excerpt": ""})
                d["terms"].add(ti)
                for num, text in lines[:80]:
                    d["count"] += 1
                    total_lines += 1
                    if len(d["lines"]) < 5:
                        d["lines"].append(num)
                    if not d["excerpt"]:
                        d["excerpt"] = text.strip()[:300]
                    if total_lines > GIT_GREP_LINE_CAP:
                        break
                if total_lines > GIT_GREP_LINE_CAP:
                    break
            if total_lines > GIT_GREP_LINE_CAP:
                break
        ranked = sorted(by_file.values(),
                        key=lambda d: (-len(d["terms"]), -d["count"]))
        for d in ranked:
            d.pop("terms")
        return ranked[:max_results]
    # non-git fallback: bounded walk — the 400-hit cap keeps it cheap
    # but truncates by walk order (known limitation)
    term_rxs = [(ti, re.compile(re.escape(t), re.IGNORECASE))
                for ti, t in enumerate(terms)]
    for p in _walk_files(root, want):
        _scan(p, term_rxs, root, hits)
        if len(hits) >= 400:
            break
    # group by file: relevance = distinct terms covered, then match
    # count; keep first excerpt + matched line numbers
    by_file: dict = {}
    for h in hits:
        d = by_file.setdefault(h["path"], {"path": h["path"],
                                           "excerpt": h["excerpt"],
                                           "lines": [], "count": 0,
                                           "terms": set()})
        d["count"] += 1
        d["terms"].update(h["terms"])
        if len(d["lines"]) < 5:
            d["lines"].append(h["line"])
    ranked = sorted(by_file.values(),
                    key=lambda d: (-len(d["terms"]), -d["count"]))
    for d in ranked:
        d.pop("terms")
    return ranked[:max_results]


def ad_ssot(root: Path, query: str, plan: dict) -> dict:
    def want(p: Path) -> bool:
        rel = p.relative_to(root).as_posix()
        return p.suffix in (".yml", ".yaml") and "/ssot/" in "/" + rel
    res = _grep_results(root, want, query, plan["max_results"])
    for r in res:
        r["citation"] = {"path": r["path"], "lines": r.pop("lines")}
    return _env("ssot", STATUS_OK, results=res, count=len(res))


def ad_code(root: Path, query: str, plan: dict) -> dict:
    # docs/** is prose territory owned by ssot/health/mddb/fanout —
    # reports and session dumps matching 'deploy|lock' by volume were
    # drowning the actual implementation files (OPS-3746 test finding)
    def want(p: Path) -> bool:
        rel = p.relative_to(root).as_posix()
        return (p.suffix in CODE_EXTS
                and not rel.startswith("docs/")
                and "/assets/" not in rel)   # bundled/minified apps
    res = _grep_results(root, want, query, plan["max_results"])
    for r in res:
        r["citation"] = {"path": r["path"], "lines": r.pop("lines")}
    return _env("code", STATUS_OK, results=res, count=len(res))


def ad_health(root: Path, query: str, plan: dict) -> dict:
    def want(p: Path) -> bool:
        n = p.name.lower()
        return p.suffix in (".yml", ".yaml") and "ssot" in n and (
            "health" in n or "services" in n)
    res = _grep_results(root, want, query, plan["max_results"])
    for r in res:
        r["citation"] = {"path": r["path"], "lines": r.pop("lines")}
    return _env("health", STATUS_OK, results=res, count=len(res))


def mddb_health(url: str = DEFAULT_MDDB_URL,
                timeout: int = MDDB_HEALTH_TIMEOUT) -> dict:
    try:
        with urllib.request.urlopen(f"{url}/health",
                                    timeout=timeout) as r:
            body = r.read()[:4096].decode("utf-8", "replace")
        return {"status": STATUS_OK, "http": 200, "body": body[:500]}
    except urllib.error.HTTPError as e:
        return {"status": STATUS_UNAVAILABLE,
                "reason": f"http {e.code}"}
    except Exception as e:
        return {"status": STATUS_UNAVAILABLE,
                "reason": f"{type(e).__name__}: {e}"}


def ad_mddb(root: Path, query: str, plan: dict) -> dict:
    if plan.get("offline"):
        return _env("mddb", STATUS_UNAVAILABLE,
                    reason="offline mode — remote probes skipped")
    h = mddb_health(plan["mddb_url"])
    if h["status"] != STATUS_OK:
        return _env("mddb", STATUS_UNAVAILABLE,
                    reason=h.get("reason", "health check failed"))
    results = []
    for coll in plan["mddb_collections"]:
        try:
            # /v1/search ignores 'query' (filter/list only) — semantic
            # matching is /v1/vector-search (card
            # mddb-search-query-param-ignored).
            req = urllib.request.Request(
                f"{plan['mddb_url']}/v1/vector-search",
                data=json.dumps({"collection": coll, "query": query,
                                 "topK": plan["max_results"],
                                 "includeContent": True}).encode(),
                headers={"content-type": "application/json"},
                method="POST")
            with urllib.request.urlopen(
                    req, timeout=MDDB_SEARCH_TIMEOUT) as r:
                payload = json.loads(r.read())
            docs = (payload.get("results") or []) \
                if isinstance(payload, dict) else (payload or [])
        except urllib.error.HTTPError as e:
            # a missing collection is a skip, not a failure of the
            # source — the plane may simply not carry it
            if e.code in (400, 404):
                continue
            return _env("mddb", STATUS_UNAVAILABLE,
                        reason=f"http {e.code}", results=results,
                        count=len(results))
        except Exception as e:
            return _env("mddb", STATUS_UNAVAILABLE,
                        reason=f"{type(e).__name__}: {e}",
                        results=results, count=len(results))
        for it in docs or []:
            score = it.get("score") if isinstance(it, dict) else None
            d = (it.get("document") or it) \
                if isinstance(it, dict) else {}
            if not isinstance(d, dict):
                continue
            meta = d.get("meta") or {}

            def m1(k):   # meta values are single-element lists
                v = meta.get(k)
                return v[0] if isinstance(v, list) and v else v

            text = (d.get("contentMd") or d.get("text")
                    or d.get("content") or "")
            path = m1("original_path") or m1("path") or d.get("key")
            results.append({
                "path": path or coll,
                "title": m1("title"),
                "excerpt": str(text).strip().replace("\n", " ")[:300],
                "relevance": score if score is not None
                else d.get("score") or d.get("distance"),
                "citation": {"collection": coll,
                             "id": d.get("id") or d.get("key"),
                             "path": path}})
    return _env("mddb", STATUS_OK, results=results, count=len(results))


FANOUT_TIMEOUT = 90
FANOUT_PER_SOURCE_CAP = 8


def ad_fanout(root: Path, query: str, plan: dict) -> dict:
    """fanout.py — the declared-source fan-out probe (OPS-2428).

    Runs scripts/search/fanout.py --json (mddb live-discovery, repo,
    board, gdrive, hotmail, pdf-index, alerts, bank-txns, yomi) and
    normalizes every sub-source's hits into this envelope. When it
    returns hits, run() supersedes the narrow ad_mddb leg — fanout's
    MDDB coverage (live /v1/stats discovery, both planes) strictly
    dominates ad_mddb's 4 hardcoded collections.
    """
    if plan.get("offline"):
        return _env("fanout", STATUS_UNAVAILABLE,
                    reason="offline mode — remote probes skipped")
    script = root / "scripts" / "search" / "fanout.py"
    if not script.exists():
        return _env("fanout", STATUS_UNAVAILABLE,
                    reason="scripts/search/fanout.py not in this checkout")
    try:
        r = subprocess.run(
            [sys.executable, str(script), query, "--json",
             "--limit", str(min(max(plan["max_results"], 5), 10))],
            capture_output=True, text=True, timeout=FANOUT_TIMEOUT)
    except Exception as e:
        return _env("fanout", STATUS_ERROR,
                    reason=f"{type(e).__name__}: {e}")
    if r.returncode != 0:
        return _env("fanout", STATUS_ERROR,
                    reason=(r.stderr or r.stdout).strip()[:200])
    try:
        data = json.loads(r.stdout)
    except Exception as e:
        return _env("fanout", STATUS_ERROR,
                    reason=f"unparseable fanout output: {e}")
    results, per_source = [], {}
    for name, blk in (data.get("sources") or {}).items():
        hits = blk.get("hits") or []
        fresh = blk.get("freshness") or {}
        per_source[name] = {
            "status": "error" if blk.get("error") else "ok",
            "count": len(hits),
            **({"reason": blk["error"]} if blk.get("error") else {}),
            "age_hours": fresh.get("age_hours"),
        }
        for h in hits[:FANOUT_PER_SOURCE_CAP]:
            ref = str(h.get("ref") or "")
            results.append({
                "path": f"fanout:{name}:{ref}",
                "title": h.get("title") or "",
                "excerpt": (h.get("snippet") or "")[:300],
                "date": h.get("date"),
                "citation": {"fanout_source": name, "ref": ref,
                             "freshness_kind": fresh.get("kind")},
            })
    if not results and per_source and all(
            v["status"] == "error" for v in per_source.values()):
        return _env("fanout", STATUS_UNAVAILABLE,
                    reason="all fanout sources unreachable",
                    sources=per_source)
    return _env("fanout", STATUS_OK, results=results,
                count=len(results), sources=per_source)


ANSIBLE_TIMEOUT = 15
# Meta-terms that substring-match nearly every catalog entry — drop them
# from the term-by-term fallback or the result is just "all playbooks".
ANSIBLE_META_TERMS = {
    "ansible", "playbook", "playbooks", "host", "hosts", "inventory",
    "which", "does", "run", "runs", "running", "use", "used", "the",
    "for", "with", "from", "into", "any", "all", "our", "we", "can",
}


def _ansible_terms(query: str) -> list:
    """Ordered probe terms for /ansible/catalog `q` (substring match):
    depluralized stem first ("reboots" -> "reboot" matches blobs that
    only carry the singular), then the raw term."""
    out = []
    for t in query_terms(query):
        if t in ANSIBLE_META_TERMS:
            continue
        if t.endswith("s") and len(t) > 4:
            out.append(t[:-1])
        out.append(t)
    return out


def ad_ansible(root: Path, query: str, plan: dict) -> dict:
    """board-api GET /ansible/catalog — the structured playbook index
    (OPS-3657). The endpoint's `q` is a substring match over
    name+description+hosts, so a natural-language query is retried
    term-by-term when the full string misses."""
    if plan.get("offline"):
        return _env("ansible", STATUS_UNAVAILABLE,
                    reason="offline mode — remote probes skipped")
    base = plan.get("board_api") or BOARD_API_URL

    def fetch(q: str) -> list:
        url = (f"{base}/ansible/catalog?q="
               f"{urllib.parse.quote(q)}&limit=25")
        req = urllib.request.Request(url, headers={
            "accept": "application/json",
            "user-agent": "info-find/1.0"})
        with urllib.request.urlopen(req, timeout=ANSIBLE_TIMEOUT) as r:
            data = json.loads(r.read())
        return data.get("playbooks") or [] if data.get("ok") else []

    try:
        pbs = fetch(query)
        if not pbs:
            seen = set()
            for term in _ansible_terms(query):
                for pb in fetch(term):
                    name = pb.get("name") or pb.get("path")
                    if name not in seen:
                        seen.add(name)
                        pbs.append(pb)
                    if len(pbs) >= plan["max_results"] * 2:
                        break
                if len(pbs) >= plan["max_results"] * 2:
                    break
    except urllib.error.HTTPError as e:
        return _env("ansible", STATUS_UNAVAILABLE,
                    reason=f"board-api http {e.code}")
    except Exception as e:
        return _env("ansible", STATUS_UNAVAILABLE,
                    reason=f"{type(e).__name__}: {e}")
    results = []
    for pb in pbs[:plan["max_results"] * 2]:
        plays = pb.get("plays") or []
        hosts = ", ".join(sorted(
            {str(p.get("hosts") or "") for p in plays} - {""}))
        # catalog paths are ansible/-relative ("playbooks/x.yml") —
        # normalize to repo-relative so citations resolve in a checkout
        raw = str(pb.get("path") or pb.get("name") or "")
        repo_path = raw if raw.startswith(("ansible/", "/")) \
            else f"ansible/{raw}"
        results.append({
            "path": repo_path,
            "title": pb.get("name"),
            "excerpt": ((pb.get("description") or "") +
                        (f" — hosts: {hosts}" if hosts else ""))[:300],
            "citation": {"endpoint": "/ansible/catalog",
                         "name": pb.get("name"),
                         "path": repo_path}})
    hints = {"run": "scripts/ansible-run.sh playbooks/<name>.yml "
                    "--limit <host> [--check --diff]",
             "controller": "tony-dell ~/CascadeProjects/chaba",
             "ledger": "ansible-ledger.py tail — controller-local "
                       "~/.local/state/chaba/ansible-runs.jsonl"}
    return _env("ansible", STATUS_OK, results=results,
                count=len(results), hints=hints)


def find_policy_file(root: Path) -> Path | None:
    for p in _walk_files(root, lambda p: p.name == "ssot.mcp-tools.yml"):
        return p
    return None


def mcp_policy_section(root: Path, domain: str | None) -> dict:
    """Extract policy.<domain> blocks from **/ssot.mcp-tools.yml with a
    structural slice (top-level `policy:` then `  <domain>:` keys) — no
    YAML dependency and no whole-file reads by callers."""
    p = find_policy_file(root)
    if not p:
        return _env("mcp", STATUS_UNAVAILABLE,
                    reason="no ssot.mcp-tools.yml under root")
    lines = p.read_text(errors="replace").splitlines()
    in_policy = False
    domains: dict = {}
    cur = None
    for ln in lines:
        if re.match(r"^policy:\s*$", ln):
            in_policy = True
            continue
        if in_policy:
            if ln and not ln.startswith((" ", "#")):
                break                      # left the policy block
            m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", ln)
            if m:
                cur = m.group(1)
                domains[cur] = []
                continue
            if cur:
                domains[cur].append(ln)
    rel = str(p.relative_to(root))
    if domain:
        if domain not in domains:
            return _env("mcp", STATUS_UNAVAILABLE,
                        reason=f"no policy.{domain} in {rel}",
                        known=sorted(domains))
        return {"source": "mcp", "status": STATUS_OK,
                "domain": domain,
                "citation": {"path": rel, "section":
                             f"policy.{domain}"},
                "policy": "\n".join(domains[domain]).strip()}
    return {"source": "mcp", "status": STATUS_OK,
            "citation": {"path": rel, "section": "policy"},
            "domains": sorted(domains)}


def ad_mcp(root: Path, query: str, plan: dict) -> dict:
    """MCP discovery is two-layer: local policy extraction (this
    adapter) + the tool list/call itself, which only the agent can do.
    The envelope reports the policy outcome and marks the live call
    deferred so the conversational layer merges it."""
    pol = mcp_policy_section(root, None)
    if pol["status"] != STATUS_OK:
        return _env("mcp", pol["status"], reason=pol.get("reason"))
    rx = _term_re(query)
    hits = [d for d in pol.get("domains", []) if rx.search(d)]
    if not hits:
        hits = pol.get("domains", [])[:3]
    res = [{"path": pol["citation"]["path"],
            "excerpt": f"policy.{d}",
            "citation": {"path": pol["citation"]["path"],
                         "section": f"policy.{d}"}}
           for d in hits]
    env = _env("mcp", STATUS_OK, results=res, count=len(res))
    env["call"] = {"status": STATUS_DEFERRED,
                   "tool": "mcp_list_tools + mcp_call_tool",
                   "note": "invoke the chosen server via the agent's "
                           "own MCP tools; policy domain(s) above are "
                           "the allowlist boundary"}
    return env


def _deferred(source: str, spec: dict) -> dict:
    return _env(source, STATUS_DEFERRED, spec=spec)


ADAPTERS = {
    "ssot": ad_ssot,
    "code": ad_code,
    "health": ad_health,
    "mddb": ad_mddb,
    "mcp": ad_mcp,
    "fanout": ad_fanout,
    "ansible": ad_ansible,
}

AGENT_SPECS = {
    "web": {"tool": "web_search", "args": ["query", "num_results"],
            "note": "cache raw JSON in the session dir; summarize top "
                    "3-5 with url citations"},
    "github": {"tool": "web_search/github MCP search_code+search_issues",
               "args": ["query"],
               "note": "explore precedent rung: per project collect "
                       "name/what/why/fit/maturity; findings go to the "
                       "card via board-api comment"},
}


def wanted_sources(plan: dict) -> list:
    flag = {"mddb": plan["use_mddb"], "ssot": plan["use_ssot"],
            "code": plan["use_grep"], "health": plan["use_health"],
            "mcp": plan["use_mcp"], "fanout": plan["use_fanout"],
            "ansible": plan["use_ansible"],
            "web": plan["use_web"], "github": plan["use_github"]}
    return [s for s in SOURCES_ALL if flag.get(s)]


def rank(envelopes: list, max_results: int) -> list:
    """Dedupe by citation path/id and interleave sources round-robin in
    rank order — the citation contract is what makes a result
    gradeable. Strict rank-sort let one broad source (fanout returns
    up to ~34 hits) fill every slot and starve the precise legs
    (ssot/code/ansible); round-robin keeps rank priority for the first
    pick of each source while guaranteeing every routed source
    contributes before any source repeats (OPS-3746 follow-up)."""
    seen, by_src, order = set(), {}, []
    for env in sorted(envelopes, key=lambda e: RANK[e["source"]]):
        s = env["source"]
        order.append(s)
        by_src[s] = []
        for r in env.get("results") or []:
            cit = r.get("citation") or {}
            key = str(cit.get("path") or cit.get("id")
                      or r.get("path") or r.get("excerpt", "")[:60])
            if key in seen:
                continue
            seen.add(key)
            by_src[s].append({"source": s, **r})
    cap = max(10, max_results)
    out, idx = [], {s: 0 for s in order}
    while len(out) < cap:
        progressed = False
        for s in order:
            if len(out) >= cap:
                break
            if idx[s] < len(by_src[s]):
                out.append(by_src[s][idx[s]])
                idx[s] += 1
                progressed = True
        if not progressed:
            break
    return out


def _top_result_ref(results: list) -> str | None:
    """Top ranked citation ref for the run audit.

    Semantics (OPS-1368): this is "the top-ranked result HAS a citation",
    NOT verified correctness — resolved_pct read ~100% even on weak runs.
    A verified-resolution signal must come from the agent's `record`
    outcome (--resolved), never inferred here. `resolved_ref` is reserved
    for that future verified signal; do not reuse it for top-citation.
    """
    if not results:
        return None
    top = results[0]
    cit = top.get("citation") or {}
    return (str(cit.get("path") or cit.get("id") or top.get("path")
                or top.get("excerpt", "")[:60]) or None)


def audit_append(audit_path: str, rec: dict) -> None:
    p = Path(audit_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write(json.dumps({"t": now_iso(), **rec}) + "\n")


def run(query: str, session: str, project: str, root: Path, *,
        quick: bool = False, force_web: bool = False,
        max_results: int = 5, sources: list | None = None,
        offline: bool = False) -> dict:
    plan = build_plan(query, session, project, quick=quick,
                      force_web=force_web, max_results=max_results)
    plan["offline"] = offline
    want = sources or wanted_sources(plan)
    routed = set(wanted_sources(plan))
    envelopes, statuses = [], {}
    # fanout runs FIRST: its MDDB leg (live /v1/stats discovery, both
    # planes) strictly dominates ad_mddb's 4 hardcoded collections, so
    # mddb is superseded only when fanout actually returns OK — a failed
    # or absent fanout leaves the narrow leg as the fallback (OPS-2428).
    if "fanout" in want:
        want = [s for s in want if s != "fanout"]
        t0 = time.time()
        try:
            env = ADAPTERS["fanout"](root, query, plan)
        except Exception as e:
            env = _env("fanout", STATUS_ERROR,
                       reason=f"{type(e).__name__}: {e}")
        envelopes.append(env)
        statuses["fanout"] = {
            "status": env["status"],
            "count": env.get("count", 0),
            **({"reason": env["reason"]} if env.get("reason") else {}),
            "elapsed_ms": int((time.time() - t0) * 1000)}
        if env["status"] == STATUS_OK and "mddb" in want:
            want = [s for s in want if s != "mddb"]
            statuses["mddb"] = {
                "status": STATUS_SKIPPED,
                "reason": "superseded by fanout — live collection "
                          "discovery covers all MDDB planes"}
    for s in SOURCES_ALL:
        if s in statuses:
            continue
        if s not in want:
            statuses[s] = {"status": STATUS_SKIPPED,
                           "reason": "not in --sources"
                           if s in routed else "not routed by planner"}
            continue
        t0 = time.time()
        if s in ADAPTERS:
            try:
                env = ADAPTERS[s](root, query, plan)
            except Exception as e:   # fail-safe: never let one source
                env = _env(s, STATUS_ERROR,          # kill the run
                           reason=f"{type(e).__name__}: {e}")
            envelopes.append(env)
            statuses[s] = {"status": env["status"],
                           "count": env.get("count", 0),
                           **({"reason": env["reason"]}
                              if env.get("reason") else {})}
        else:
            st = STATUS_UNAVAILABLE if offline else STATUS_DEFERRED
            statuses[s] = {"status": st,
                           "spec": AGENT_SPECS[s]}
            if not offline:
                envelopes.append(_deferred(s, AGENT_SPECS[s]))
        statuses[s]["elapsed_ms"] = int((time.time() - t0) * 1000)
    results = rank(envelopes, max_results)
    Path(plan["cache_dir"]).mkdir(parents=True, exist_ok=True)
    out = {"schema": SCHEMA, "query": query, "intent": plan["intent"],
           "project": project, "session": session,
           "read_only": True, "plan": plan, "sources": statuses,
           "results": results, "cache_dir": plan["cache_dir"],
           "audit_path": plan["audit_path"]}
    key = hashlib.sha256(query.encode()).hexdigest()[:16]
    (Path(plan["cache_dir"]) / f"{key}-result.json").write_text(
        json.dumps(out, indent=1))
    # Phase D time-to-find telemetry: the per-source elapsed_ms already lived
    # in the result cache; surface the totals + resolved citation in the audit
    # so capture-metrics.py can aggregate without a second telemetry path.
    audit_append(plan["audit_path"],
                 {"kind": "run", "query": query,
                  "intent": plan["intent"],
                  "statuses": {s: v.get("status")
                               for s, v in statuses.items()},
                  "result_count": len(results),
                  "total_elapsed_ms": sum(v.get("elapsed_ms", 0)
                                          for v in statuses.values()),
                  "elapsed_by_source": {
                      s: v["elapsed_ms"] for s, v in statuses.items()
                      if "elapsed_ms" in v},
                  "source_sequence": [s for s in SOURCES_ALL
                                      if statuses.get(s, {}).get("status")
                                      != STATUS_SKIPPED],
                  "top_result_ref": _top_result_ref(results)})
    return out


# ---------------------------------------------------------------- cli

def _base_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--session")
    ap.add_argument("--project")
    ap.add_argument("--root", default=".")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--web", action="store_true")
    ap.add_argument("--max-results", type=int, default=5)


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(prog="info_find.py",
                                 description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--query", required=True)
    _base_args(p)
    r = sub.add_parser("run")
    r.add_argument("--query", required=True)
    r.add_argument("--sources")
    r.add_argument("--offline", action="store_true")
    _base_args(r)
    rec = sub.add_parser("record")
    rec.add_argument("--session", required=True)
    rec.add_argument("--result", required=True)
    rec.add_argument("--elapsed-ms", type=int,
                     help="agent-measured wall time for the whole find "
                          "(query -> answer); feeds the session-level "
                          "time-to-find sample in capture-metrics.py")
    rec.add_argument("--resolved", choices=("yes", "no", "unknown"),
                     default="unknown",
                     help="agent verdict: did the find actually resolve "
                          "the query (yes/no); unknown = not assessed. "
                          "This is the verified-resolution signal — "
                          "top_result_ref in run audits is only 'top "
                          "citation exists' (OPS-1368)")
    rec.add_argument("--project")
    rec.add_argument("--root", default=".")
    mh = sub.add_parser("mddb-health")
    mh.add_argument("--url", default=DEFAULT_MDDB_URL)
    mp = sub.add_parser("mcp-policy")
    mp.add_argument("domain", nargs="?")
    mp.add_argument("--root", default=".")
    args = ap.parse_args(argv)

    if args.cmd in ("plan", "run"):
        root = Path(args.root).resolve()
        project = _safe_name(
            args.project or os.environ.get("INFO_FIND_PROJECT"), "") \
            or project_of(root)
        session = session_of(args.session)
    if args.cmd == "plan":
        plan = build_plan(args.query, session, project,
                          quick=args.quick, force_web=args.web,
                          max_results=args.max_results)
        Path(plan["cache_dir"]).mkdir(parents=True, exist_ok=True)
        audit_append(plan["audit_path"],
                     {"kind": "plan", "query": args.query,
                      "intent": plan["intent"]})
        print(json.dumps(plan, indent=1))
        return 0
    if args.cmd == "run":
        srcs = [s.strip() for s in (args.sources or "").split(",")
                if s.strip()] or None
        bad = [s for s in (srcs or []) if s not in SOURCES_ALL]
        if bad:
            print(f"unknown source(s): {bad} — have {SOURCES_ALL}",
                  file=sys.stderr)
            return 2
        out = run(args.query, session, project, root,
                  quick=args.quick, force_web=args.web,
                  max_results=args.max_results, sources=srcs,
                  offline=args.offline)
        print(json.dumps(out, indent=1))
        return 0
    if args.cmd == "record":
        root = Path(args.root).resolve()
        project = _safe_name(
            args.project or os.environ.get("INFO_FIND_PROJECT"), "") \
            or project_of(root)
        session = session_of(args.session)
        d = session_dir(project, session)
        d.mkdir(parents=True, exist_ok=True)
        rec: dict = {"kind": "result", "result": args.result}
        if args.elapsed_ms is not None:
            rec["elapsed_ms"] = args.elapsed_ms
        if args.resolved != "unknown":
            rec["resolved"] = args.resolved == "yes"
        audit_append(str(d / "audit.ndjson"), rec)
        print(str(d / "audit.ndjson"))
        return 0
    if args.cmd == "mddb-health":
        print(json.dumps(mddb_health(args.url), indent=1))
        return 0
    if args.cmd == "mcp-policy":
        print(json.dumps(
            mcp_policy_section(Path(args.root).resolve(), args.domain),
            indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
