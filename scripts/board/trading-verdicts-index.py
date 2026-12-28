#!/usr/bin/env python3
"""trading-verdicts-index.py — trading-strategy verdict index for Weaviate.

Card: trading-verdicts-weaviate (OPS-2581). Builds the ``TradingVerdict``
Weaviate collection: one object per strategy slug, merging evidence from

  * experiments/trading-strategy-eval/strategy-registry.json (canonical gods)
  * docs/reports/trading-lifecycle/*/stage-*.json (TRL verdict artifacts)
  * docs/reports/edge-exhaust/*.md (edge-exhaustion study reports)
  * docs/reports/vi-eval-*.json|md (VI factor scoreboards, pillar findings)
  * docs/reports/vi-scoreboard-2026-12-15.json (forward-track scoreboard)
  * docs/reports/trading-strategy-eval/wave1-scorecards.json
  * docs/reports/trading-verdicts-src/set-eval-paper/*.json (scp'd from
    tony-dell:~/set-eval/paper — live paper-ledger summaries)
  * docs/ssot/kanban/cards/**/*.yml comms/briefs carrying verdicts

Reuses the mcp-weaviate hybrid pattern: query text is embedded via the
embedding service (all-MiniLM-L6-v2) and searched with Weaviate ``hybrid``
(alpha=0.5 BM25+vector). Upsert is by deterministic uuid5(slug) so re-runs
converge instead of duplicating.

Subcommands:
  ingest   build records from all sources and upsert into Weaviate
  search   hybrid-search the collection from the CLI
  serve    tiny HTTP endpoint: POST /trading-search, GET /health
  stats    collection object count

Env: WEAVIATE_URL (default http://100.123.163.11:8084 — idc02),
     EMBEDDING_URL (default http://100.123.163.11:5000 — idc02 embedding svc),
     TRADING_VERDICTS_PORT for serve (default 3012).
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEAVIATE_URL = os.environ.get("WEAVIATE_URL", "http://100.123.163.11:8084").rstrip("/")
EMBEDDING_URL = os.environ.get("EMBEDDING_URL", "http://100.123.163.11:5000").rstrip("/")
CLASS = "TradingVerdict"
NS = uuid.uuid5(uuid.NAMESPACE_URL, "chaba:trading-verdict")

REGISTRY = ROOT / "experiments/trading-strategy-eval/strategy-registry.json"
TRL_DIR = ROOT / "docs/reports/trading-lifecycle"
EDGE_DIR = ROOT / "docs/reports/edge-exhaust"
REPORTS = ROOT / "docs/reports"
VI_SCOREBOARD = REPORTS / "vi-scoreboard-2026-12-15.json"
WAVE1 = REPORTS / "trading-strategy-eval/wave1-scorecards.json"
SET_EVAL_DIR = REPORTS / "trading-verdicts-src/set-eval-paper"
CARDS_DIR = ROOT / "docs/ssot/kanban/cards"

MAX_SECTION = 14000      # chars kept per source section in `content`
MAX_CARD_LINE = 900
MAX_CARD_LINES = 8
MAX_CONTENT = 48000      # total content cap per object
MAX_EMBED = 1800         # chars sent to the embedding service

# ---------------------------------------------------------------------------
# slug aliases: source-local names -> canonical strategy slug
# ---------------------------------------------------------------------------

EDGE_SLUG = {
    "mom6-pit": "stock-mom6",
    "mai-dual-mom": "mai-dual-momentum",
    "sector-mom12-pit": "sector-mom12",
    "candlestick-screen": "candlestick-pattern-reversals",
    "gold-regime-map": "gold-regime",
    "vi-th-pit-book": "vi-th-book",
    "vi-th-pit-book-costv2": "vi-th-book",
    "vi-th-pit-book-raw": "vi-th-book",
    "vi-th-pit-book-tr": "vi-th-book",
    "vi-th-pit-book-tr-np": "vi-th-book",
    "vi-us-universe-bound": "vi-us-rank",
}

SET_EVAL_SLUG = {
    "summary_insample": "mai-dual-momentum",
    "summary_insample_dualmom": "stock-dualmom",
    "summary_insample_mom6": "stock-mom6",
    "summary_insample_trend": "stock-trend",
    "summary_oos": "mai-dual-momentum",
    "summary_oos_mom6": "stock-mom6",
    "summary_oos-liqgate_mom6": "stock-mom6",
    "summary_oos-mtf-g0": "mai-dual-momentum",
    "summary_sector_sector-mom12_mom12_regime6m": "sector-mom12",
    "summary_sector_global-overlay_mom12_regime6m_global": "sector-mom12",
    "mai_tradable_2026-12-15": "mai-dual-momentum",
    "mom6_stress_2026-12-15": "stock-mom6",
    "candle_screen_2026-12-15": "candlestick-pattern-reversals",
    "candle_screen_clustered_2026-12-15": "candlestick-pattern-reversals",
    "candle_screen_combined_2026-12-15": "candlestick-pattern-reversals",
    "lyapunov-2026-12-15": "lyapunov-screen",
    "ordinal-grammar-summary": "ordinal-grammar",
}

# vi-scoreboard `set-eval:<key>` variants -> file stem is summary_<key>
SCOREBOARD_SET_EVAL = {"sector-mom12-oos": "sector-mom12"}

# terms used to attribute card comms to a strategy slug
TERM_SLUG = [
    (r"\bmom6\b|stock-mom6|mom6-pit", "stock-mom6"),
    (r"\bdualmom\b|dual-mom|dual momentum|mai-dual", "mai-dual-momentum"),
    (r"\bsector-mom12\b|sector mom12|sector momentum", "sector-mom12"),
    (r"candlestick", "candlestick-pattern-reversals"),
    (r"mean.?reversion", "mean-reversion"),
    (r"neglect", "neglect-liquidity"),
    (r"liquidity.?gated", "liquidity-gated-momentum"),
    (r"gold.?regime|gold-eval|gold strategy", "gold-regime"),
    (r"vi-th|vi-th-pit", "vi-th-book"),
    (r"vi-us|vi-us-rank|vi-us-universe", "vi-us-rank"),
    (r"vi-quality|vi-v1|vi-v2|vi-score|vi-eval", "vi-quality-value"),
    (r"dividend.owner", "dividend-owner"),
    (r"quality.profit|quality.pillar|quality scor", "quality-profitability"),
    (r"consistency", "consistency-only"),
    (r"valuation", "valuation-only"),
    (r"balance.sheet", "balance-sheet-only"),
    (r"low.vol", "low-vol"),
    (r"momentum|\bmom\b|momentum factor", "stock-mom6"),
    (r"ordinal.grammar", "ordinal-grammar"),
    (r"lyapunov", "lyapunov-screen"),
    (r"intraday|session.god|gapfade", "session-intraday"),
    (r"survivorship|pit.universe|delisted", "pit-universe-delisted"),
    (r"multiple.testing|deflated sharpe|\bdsr\b", "multiple-testing"),
    (r"news.sentiment|news.event", "news-sentiment"),
]
TERM_RES = [(re.compile(p, re.I), s) for p, s in TERM_SLUG]

TRADING_PROGRAMS = {
    "edge-exhaust-program", "edge-exhaust-signal-geometry", "edge-exhaust",
    "trading-strategy-evaluation-program", "trading-strategy-evaluation",
    "trading-lifecycle", "set-trading-strategy", "trading-skill-gym",
    "vi-value-investor",
}
TRADING_CARD_RE = re.compile(
    r"(edge-extract|edge-exhaust|god[-_ ]|trading|backtest|momentum|"
    r"\bmom\d|sector-mom|gold[-_]|mai[-_]|candlestick|reversion|dividend|"
    r"valuation|liquidity-gated|neglect|vi-(eval|score|paper|th|us|quality|"
    r"quant|backtest|scoreboard|assess)|set-(factor|stock|eval|paper|"
    r"trading)|paper-(trade|ledger)|portfolio|sharpe|ordinal|lyapunov|"
    r"surrogate|tda[-_]|spectral|causality|determinism|intraday|"
    r"pit-(universe|review)|multiple-testing|cost-model|wave1|"
    r"scorecard|scoreboard|news-sentiment|gapfade|session-intraday|"
    r"ops-mom|stock-|mean-reversion|fund-index|industry-cluster|"
    r"mtf-trend|trading-lifecycle|skill-gym|liq-momentum|set-eval)",
    re.I,
)


def card_is_trading(d, cid):
    if (d.get("program") or "") in TRADING_PROGRAMS:
        return True
    hay = " ".join([
        str(cid), str(d.get("title") or ""), str(d.get("program") or ""),
        " ".join(str(t) for t in (d.get("tags") or []))])
    return bool(TRADING_CARD_RE.search(hay))

VERDICT_RE = re.compile(
    r"\b(retire|retired|dead|dying|survivor|survivors|survives|demote|demoted|"
    r"promote|promoted|promotion|marginal|conditional|verdict|needs-more-oos|"
    r"kill|killed|reject|rejected|incubat\w*|fail\w*|passed|pass\b|lead\b|"
    r"mirage|artifact|monitor-only|no adequate proxy|negative|positive)\b",
    re.I,
)
TRADING_RE = re.compile(
    r"(trading|strateg\w+|backtest|sharpe|edge|alpha|factor|momentum|\bmom\d|"
    r"sector|gold|\bmai\b|\bset\d*\b|vi[- ]|candlestick|reversion|dividend|"
    r"valuation|liquidity|neglect|excess|cagr|drawdown|\bic\b|\boos\b|"
    r"paper|\bgod\b|score|universe|benchmark|bench\b|turnover|regime)",
    re.I,
)
DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
METRIC_KEY_RE = re.compile(
    r"(ret|cagr|sharpe|dd|maxdd|ic|icir|excess|hit|turnover|win|trades?|"
    r"n_|count|cells|spread|rho|spearman|corr|bench|oos)",
    re.I,
)

STATUS_TO_VERDICT = {
    "retire": "retire",
    "dead": "dead",
    "reject": "reject",
    "candidate": "candidate",
    "incubate-paper": "incubate-paper",
    "incubate": "incubate",
}

DEAD_RE = re.compile(r"\b(dead|retire|retired|reject|rejected|kill|killed|"
                     r"fail|failed|negative|mirage|artifact|demote\w*)\b|"
                     r"monitor-only|no adequate", re.I)
MARGINAL_RE = re.compile(r"marginal|needs-more-oos|conditional|incubat|"
                         r"candidate|tracking|alive|accumulating|keep-racing|"
                         r"watch|eval-marginal", re.I)
ALIVE_RE = re.compile(r"survivor|\bpass\b|lead\b|promote|positive|"
                      r"eval-positive|incubate-paper", re.I)

CLASS_SCHEMA = {
    "class": CLASS,
    "description": "Trading strategy verdicts — graveyard + exemplar evidence "
                   "base (edge-exhaust, vi-eval, TRL, registry, card comms, "
                   "set-eval ledgers)",
    "vectorizer": "none",
    "vectorIndexType": "hnsw",
    "vectorIndexConfig": {"distance": "cosine", "m": 16, "efConstruction": 128},
    "invertedIndexConfig": {
        "bm25": {"b": 0.75, "k1": 1.2},
        "stopwords": {"preset": "en", "removals": None, "additions": None},
        "usingBlockMaxWAND": True,
    },
    "properties": [
        {"name": "slug", "dataType": ["text"], "tokenization": "field",
         "description": "Deterministic upsert key (strategy/eval slug)",
         "indexFilterable": True, "indexSearchable": False},
        {"name": "strategy", "dataType": ["text"],
         "description": "Human-readable strategy name", "indexSearchable": True},
        {"name": "mechanism", "dataType": ["text"],
         "description": "What the strategy bets on / how it works",
         "indexSearchable": True},
        {"name": "universe", "dataType": ["text"],
         "description": "Instrument universe / benchmark", "indexSearchable": True},
        {"name": "verdict", "dataType": ["text"],
         "description": "Primary verdict label(s), e.g. RETIRE / needs-more-OOS / "
                        "survivor / dead / marginal",
         "indexSearchable": True},
        {"name": "verdict_class", "dataType": ["text"], "tokenization": "field",
         "description": "Heuristic bucket: dead | marginal | alive | unknown",
         "indexFilterable": True, "indexSearchable": False},
        {"name": "key_metrics", "dataType": ["text[]"],
         "description": "Headline metrics strings (ret/sharpe/IC/excess/...)",
         "indexSearchable": True},
        {"name": "failure_mode", "dataType": ["text"],
         "description": "Why it died / what limits it (empty for clean survivors)",
         "indexSearchable": True},
        {"name": "date", "dataType": ["text"],
         "description": "Latest evidence date (ISO)", "indexSearchable": True},
        {"name": "source_kind", "dataType": ["text"],
         "description": "Primary evidence source kind", "indexSearchable": True},
        {"name": "sources", "dataType": ["text[]"],
         "description": "Repo paths / card ids the evidence came from",
         "indexSearchable": True},
        {"name": "content", "dataType": ["text"],
         "description": "Full merged evidence text for BM25/hybrid search",
         "indexSearchable": True},
        {"name": "tags", "dataType": ["text[]"],
         "description": "Asset class / program tags", "indexSearchable": True},
    ],
}


# ---------------------------------------------------------------------------
# record accumulator
# ---------------------------------------------------------------------------

class Rec:
    __slots__ = ("slug", "strategy", "mechanism", "universe", "verdicts",
                 "key_metrics", "failure_mode", "dates",
                 "source_kind", "sources", "sections", "tags", "_seq")

    def __init__(self, slug):
        self.slug = slug
        self.strategy = ""
        self.mechanism = ""
        self.universe = ""
        self.verdicts = []          # [{label, prio, seq}] — prio: higher wins
        self.key_metrics = []
        self.failure_mode = ""
        self.dates = []
        self.source_kind = ""
        self.sources = set()
        self.sections = []          # (kind, path, text)
        self.tags = set()
        self._seq = 0

    def add_verdict(self, label, prio):
        label = re.sub(r"\s+", " ", str(label)).strip(" .—-")[:160]
        if not label:
            return
        self._seq += 1
        self.verdicts.append({"label": label, "prio": prio, "seq": self._seq})

    def verdict_labels(self):
        """Distinct labels, highest-prio then most-recent first."""
        best = {}
        for v in self.verdicts:
            cur = best.get(v["label"])
            if cur is None or (v["prio"], v["seq"]) >= (cur["prio"], cur["seq"]):
                best[v["label"]] = v
        ordered = sorted(best.values(), key=lambda v: (-v["prio"], -v["seq"]))
        return [v["label"] for v in ordered]

    def primary_verdict(self):
        labels = self.verdict_labels()
        return labels[0] if labels else ""

    def add_metric(self, s):
        s = re.sub(r"\s+", " ", str(s)).strip()[:300]
        if s and s not in self.key_metrics and len(self.key_metrics) < 48:
            self.key_metrics.append(s)

    def add_section(self, kind, path, text):
        text = text.strip()
        if not text:
            return
        self.sections.append((kind, str(path), text[:MAX_SECTION]))
        self.sources.add(str(path))

    def add_date(self, d):
        if d:
            self.dates.append(str(d)[:10])


def label_class(label):
    l = label.lower()
    if DEAD_RE.search(l):
        return "dead"
    if ALIVE_RE.search(l):
        return "alive"
    if MARGINAL_RE.search(l):
        return "marginal"
    return "unknown"


def verdict_class(rec):
    """Class of the primary (highest-prio/latest) verdict label."""
    pv = rec.primary_verdict()
    return label_class(pv) if pv else "unknown"


def slugify(s):
    return re.sub(r"[^a-z0-9._-]+", "-", str(s).lower()).strip("-.")


def flatten_metrics(obj, prefix="", out=None, depth=0):
    """Collect 'path=value' strings for numeric leaves (bounded)."""
    if out is None:
        out = []
    if depth > 5 or len(out) >= 60:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            flatten_metrics(v, f"{prefix}{k}.", out, depth + 1)
    elif isinstance(obj, list):
        if obj and all(isinstance(x, (int, float)) and
                       not isinstance(x, bool) for x in obj[:20]):
            if len(obj) <= 12:
                out.append(f"{prefix}=[{','.join(str(x) for x in obj)}]")
        else:
            for i, v in enumerate(obj[:8]):
                flatten_metrics(v, f"{prefix}{i}.", out, depth + 1)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if METRIC_KEY_RE.search(prefix):
            out.append(f"{prefix.rstrip('.')}={obj}")
    return out


def first_text(*vals):
    for v in vals:
        if v:
            t = re.sub(r"\s+", " ", str(v)).strip()
            if t:
                return t[:600]
    return ""


def extract_verdict_section(text):
    """Pull the markdown section under a 'verdict' heading (bounded)."""
    lines = text.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if re.match(r"^#{1,4}\s", ln) and "verdict" in ln.lower():
            start = i
            break
    if start is None:
        for i, ln in enumerate(lines[:40]):
            if VERDICT_RE.search(ln):
                start = max(0, i - 1)
                break
    if start is None:
        return ""
    buf = []
    for ln in lines[start:]:
        if buf and re.match(r"^#{1,4}\s", ln) and "verdict" not in ln.lower():
            break
        buf.append(ln)
        if sum(len(x) for x in buf) > 2600:
            break
    return "\n".join(buf).strip()[:2600]


def clean_verdict_label(text):
    """First meaningful line/sentence of a verdict section, de-marked."""
    for ln in text.splitlines():
        ln = ln.strip().lstrip("#").strip()
        if not ln or ln.startswith("|") or set(ln) <= set("-: "):
            continue
        ln = re.sub(r"\*\*|__|`", "", ln)
        ln = re.sub(r"\s+", " ", ln).strip(" .—-")
        if len(ln) >= 12:
            return ln[:160]
    return ""


def classify_verdict_label(text):
    """Short canonical-ish label from free verdict text."""
    t = text.lower()
    # negations first — 'not retirement' / 'no collapse' must not read as dead
    if re.search(r"not\s+(retire|retirement|dead|retirable)|do not retire|"
                 r"no collapse|rather than retire", t):
        return "SURVIVOR/PASS"
    if re.search(r"\bnull\b|no (edge|alpha|signal|predictive)|"
                 r"not significant|documented negative", t) and not \
            re.search(r"survivor|promote|incubat|lead\b|pass\b", t):
        return "NULL/NEGATIVE"
    if re.search(r"\bretire|retired|dead list|status.{0,15}dead|\bdead\b|"
                 r"\breject", t):
        return "RETIRE/DEAD"
    if re.search(r"needs.more.oos|needs more oos", t):
        return "needs-more-OOS"
    if re.search(r"no adequate proxy|monitor.only", t):
        return "MONITOR-ONLY"
    if re.search(r"\bdemote", t):
        return "DEMOTE"
    if re.search(r"\bmarginal", t):
        return "MARGINAL"
    if re.search(r"conditional|regime.conditional", t):
        return "CONDITIONAL"
    if re.search(r"\bsurvivors?\b|do not retire|no collapse|\bpass\b|"
                 r"promote|\bincubat\w*|\blead\b", t):
        return "SURVIVOR/PASS"
    if re.search(r"\bfail", t):
        return "FAIL"
    return ""


# ---------------------------------------------------------------------------
# source collectors — each appends into recs[slug]
# ---------------------------------------------------------------------------

def rec(recs, slug, strategy=""):
    slug = slugify(slug)
    if slug not in recs:
        recs[slug] = Rec(slug)
    r = recs[slug]
    if strategy and not r.strategy:
        r.strategy = strategy
    return r


def src_registry(recs):
    if not REGISTRY.exists():
        return
    data = json.loads(REGISTRY.read_text())
    for s in data.get("strategies", []):
        slug = s.get("id") or slugify(s.get("name", "unknown"))
        r = rec(recs, slug, s.get("name", slug))
        r.tags.update(t for t in ["registry", s.get("asset_class", ""),
                                  f"wave{s['wave']}" if s.get("wave") else ""]
                      if t)
        status = str(s.get("status", ""))
        r.add_verdict(STATUS_TO_VERDICT.get(status, status), prio=5)
        dec = s.get("decision") or {}
        if dec.get("verdict"):
            r.add_verdict(dec["verdict"], prio=6)
        if dec.get("outcome"):
            r.add_verdict(dec["outcome"], prio=6)
        r.mechanism = first_text(r.mechanism, s.get("edge_hypothesis"))
        uni = s.get("universe") or {}
        if isinstance(uni, dict):
            r.universe = first_text(
                r.universe,
                ", ".join(filter(None, [uni.get("primary"),
                                        ",".join(uni.get("sensitivity") or [])])))
        else:
            r.universe = first_text(r.universe, uni)
        ev = s.get("evidence") or {}
        if ev.get("finding"):
            r.add_metric(f"evidence: {first_text(ev['finding'], 300)}")
        for key in ("pit_rescore", "v3_rescore"):
            block = s.get(key) or {}
            for mk in flatten_metrics(block):
                if any(x in mk for x in ("ret_pct", "sharpe", "maxdd",
                                         "excess", "ic")):
                    r.add_metric(f"{key}: {mk}")
        for note in (s.get("execution_notes") or [])[:4]:
            r.add_section("registry", REGISTRY,
                          f"[{s.get('id')}] execution_note: {note}")
        payload = {k: s.get(k) for k in
                   ("id", "name", "status", "status_reason", "edge_hypothesis",
                    "exact_rules", "evidence", "decision")}
        r.add_section("registry", REGISTRY,
                      json.dumps(payload, indent=1, ensure_ascii=False,
                                 default=str)[:MAX_SECTION])
        r.add_date(dec.get("date") or s.get("registered"))
        for dd in DATE_RE.findall(json.dumps(payload, default=str)):
            r.add_date(dd)
        r.source_kind = r.source_kind or "registry"


def src_trl(recs):
    if not TRL_DIR.exists():
        return
    for f in sorted(TRL_DIR.glob("*/stage-*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        slug = d.get("strategy") or f.parent.name
        r = rec(recs, slug, slug)
        r.add_verdict(d.get("verdict"), prio=6)
        if d.get("decision_rationale"):
            r.add_section("trl", f, d["decision_rationale"])
            label = classify_verdict_label(d["decision_rationale"])
            if label:
                r.add_verdict(label, prio=5)
        mets = d.get("metrics") or {}
        for mk in flatten_metrics(mets):
            r.add_metric(f"trl-stage{d.get('stage')}: {mk}")
        r.add_section("trl", f,
                      json.dumps(d, indent=1, ensure_ascii=False,
                                 default=str)[:MAX_SECTION])
        for dd in DATE_RE.findall(json.dumps(d, default=str)):
            r.add_date(dd)
        if not r.source_kind:
            r.source_kind = "trl"
        r.tags.add("trl")


def src_edge_exhaust(recs):
    if not EDGE_DIR.exists():
        return
    for f in sorted(EDGE_DIR.glob("*.md")):
        text = f.read_text(errors="replace")
        stem = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", f.stem)
        slug = EDGE_SLUG.get(stem, stem)
        title = ""
        for ln in text.splitlines()[:6]:
            if ln.startswith("# "):
                title = ln[2:].strip()
                break
        r = rec(recs, slug, title or stem)
        vsec = extract_verdict_section(text)
        if vsec:
            label = classify_verdict_label(vsec)
            if label:
                r.add_verdict(label, prio=4)
            raw = clean_verdict_label(vsec)
            if raw:
                r.add_verdict(raw, prio=3)
        body = text.split("\n", 1)[1] if "\n" in text else ""
        para = ""
        for blk in re.split(r"\n\s*\n", body):
            blk = blk.strip()
            if blk and not blk.startswith("#") and not blk.startswith("|"):
                para = blk
                break
        r.mechanism = first_text(r.mechanism, para)
        mu = re.search(r"(SET\s?50|SET\s?100|SET\s?index|MAI index|TH universe|"
                       r"S&P ?\d*|US universe|\d+-name)", text[:6000], re.I)
        if mu:
            r.universe = first_text(r.universe, mu.group(0))
        if vsec:
            for sent in re.split(r"(?<=[.!?])\s+|\n", vsec):
                if re.search(r"fail|dead|retire|collapse|artifact|anti-|"
                             r"breakeven|decay|negative", sent, re.I):
                    r.failure_mode = first_text(r.failure_mode, sent, 400)
                    break
        r.add_section("edge-exhaust", f, text)
        for dd in DATE_RE.findall(f.name + "\n" + text[:3000]):
            r.add_date(dd)
        if not r.source_kind:
            r.source_kind = "edge-exhaust"
        r.tags.update(["edge-exhaust", "trading"])


def src_vi_eval_json(recs):
    for f in sorted(REPORTS.glob("vi-eval-*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        date = (d.get("generated_at") or "")[:10] or f.name
        bc = d.get("base_cost")
        cost_key = (f"{bc:.4f}"
                    if isinstance(bc, (int, float)) else "0.0015")
        cost_pct = (f"{bc * 100:.2f}"
                    if isinstance(bc, (int, float)) else "0.15")
        for res in d.get("results", []):
            sid = res.get("id") or "unknown"
            r = rec(recs, sid, sid)
            r.mechanism = first_text(r.mechanism, res.get("desc"))
            uni = d.get("n_universe")
            if uni:
                r.universe = first_text(r.universe,
                                        f"TH universe {uni} names (vi-eval)")
            h = (res.get("horizons") or {}).get("12") or {}
            ps = res.get("portfolio_sim") or {}
            st = res.get("stats") or {}
            net = (ps.get("net") or {}).get(cost_key) or {}
            bits = []
            if h.get("ic_mean") is not None:
                bits.append(
                    f"IC12={h['ic_mean']:.3f} t={h.get('ic_t', 0):.1f} "
                    f"ICIR={h.get('icir', 0):.2f} "
                    f"IC+={h.get('ic_pos_frac', 0):.0%}")
            if h.get("spread_q5_q1") is not None:
                bits.append(f"Q5-Q1={h['spread_q5_q1']:.1%}")
            for label, v in ((f"excess_net@{cost_pct}%", net.get("excess")),
                             (f"cagr_net@{cost_pct}%", net.get("cagr")),
                             ("sharpe_q_ann", ps.get("sharpe_q_ann")),
                             ("max_drawdown", ps.get("max_drawdown")),
                             ("mean_turnover", ps.get("mean_turnover"))):
                if isinstance(v, (int, float)):
                    bits.append(f"{label}={v:.1%}" if abs(v) < 10
                                else f"{label}={v:.2f}")
            for b in bits:
                r.add_metric(f"vi-eval {date}: {b}")
            ex = net.get("excess")
            if ex is None:
                ex = ps.get("excess_cagr_gross")
            if isinstance(ex, (int, float)):
                ex = ex if abs(ex) < 10 else ex / 100.0
                if ex > 0.05:
                    r.add_verdict("eval-positive", prio=3)
                elif ex > 0.0:
                    r.add_verdict("eval-marginal", prio=3)
                else:
                    r.add_verdict("eval-negative", prio=3)
            payload = {"id": sid, "desc": res.get("desc"),
                       "kind": res.get("kind"), "horizons_12m": h,
                       "portfolio_sim": ps, "warnings": res.get("warnings")}
            r.add_section("vi-eval", f,
                          json.dumps(payload, indent=1, ensure_ascii=False,
                                     default=str)[:MAX_SECTION])
            r.add_date(date)
            if not r.source_kind:
                r.source_kind = "vi-eval"
            r.tags.update(["vi-eval", "factor-eval"])


def src_vi_eval_md(recs):
    for f in sorted(REPORTS.glob("vi-eval-*.md")):
        text = f.read_text(errors="replace")
        m = re.search(r"(20\d{2}-\d{2}-\d{2})", f.name)
        date = m.group(1) if m else ""
        slug = f"vi-eval-board-{date or f.stem}"
        r = rec(recs, slug, f"vi-eval scoreboard {date or f.stem}")
        r.mechanism = ("Cross-sectional factor/strategy scoreboard over the TH "
                       "universe — per-date PIT fundamentals, identical eval "
                       "path, random-control baseline.")
        r.universe = "TH universe ~80 names, quarterly score dates"
        r.add_section("vi-eval-md", f, text)
        r.add_date(date)
        if not r.source_kind:
            r.source_kind = "vi-eval-md"
        r.tags.update(["vi-eval", "scoreboard"])


def src_vi_scoreboard(recs):
    if not VI_SCOREBOARD.exists():
        return
    d = json.loads(VI_SCOREBOARD.read_text())
    date = (d.get("generated_at") or "")[:10]
    for v in d.get("variants", []):
        vid = v.get("id") or "variant"
        if vid.startswith("set-eval:"):
            key = vid.split(":", 1)[1]
            slug = (SCOREBOARD_SET_EVAL.get(key)
                    or SET_EVAL_SLUG.get(f"summary_{key}")
                    or SET_EVAL_SLUG.get(key)
                    or f"set-eval-{slugify(key)}")
        elif vid.startswith("vi-th:"):
            slug = "vi-th-" + slugify(vid.split(":", 1)[1])
        elif vid.startswith("vi-us:"):
            slug = "vi-us-" + slugify(vid.split(":", 1)[1])
        elif vid.startswith("gold-eval:"):
            slug = "gold-eval-" + slugify(vid.split(":", 1)[1])
        else:
            slug = vid
        r = rec(recs, slug, v.get("label") or vid)
        r.add_verdict(v.get("status"), prio=4)
        kill = v.get("kill") or {}
        if kill.get("status"):
            r.add_verdict(f"killbar-{kill['status']}", prio=4)
        for k in ("ret_pct", "bench_pct", "excess_pp", "sharpe", "maxdd_pct",
                  "days_live", "n_obs"):
            if isinstance(v.get(k), (int, float)):
                r.add_metric(f"scoreboard {date}: {k}={v[k]}")
        if v.get("holdings"):
            r.add_metric(f"holdings: {v['holdings'][:200]}")
        r.add_section("vi-scoreboard", VI_SCOREBOARD,
                      json.dumps(v, indent=1, ensure_ascii=False,
                                 default=str)[:MAX_SECTION])
        w = v.get("window") or []
        r.add_date(date or (w[-1] if w else ""))
        if not r.source_kind:
            r.source_kind = "vi-scoreboard"
        r.tags.update(["vi-scoreboard", "forward-track"])
    for kp in d.get("kill_promotion", []):
        name = kp.get("variant") or "variant"
        slug = "vi-scoreboard-bar-" + slugify(name)
        r = rec(recs, slug, name)
        r.mechanism = ("Live/forward paper-book promotion & kill bar tracking "
                       "(vi-paper.py criteria).")
        r.add_verdict(kp.get("distance"), prio=4)
        r.add_section("vi-scoreboard", VI_SCOREBOARD,
                      json.dumps(kp, indent=1, ensure_ascii=False)[:8000])
        r.add_date(date)
        if not r.source_kind:
            r.source_kind = "vi-scoreboard"
        r.tags.update(["vi-scoreboard", "promotion-bar"])


def src_wave1(recs):
    if not WAVE1.exists():
        return
    try:
        d = json.loads(WAVE1.read_text())
    except Exception:
        return
    date = (d.get("generated_at") or "")[:10]
    for s in d.get("strategies", []):
        slug = s.get("id") or slugify(s.get("name", "unknown"))
        r = rec(recs, slug, s.get("name", slug))
        for k in ("status", "verdict", "outcome", "decision"):
            v = s.get(k)
            if isinstance(v, dict):
                if v.get("state"):
                    r.add_verdict(v["state"], prio=4)
                for reason in (v.get("reasons") or [])[:3]:
                    r.add_metric(f"wave1 {date}: {first_text(reason, 200)}")
            elif isinstance(v, str) and (VERDICT_RE.search(v) or
                                         v in ("verified", "insample-only",
                                               "oos-pending", "holdout")):
                r.add_verdict(v, prio=4)
        r.mechanism = first_text(r.mechanism,
                                s.get("edge_hypothesis") or s.get("hypothesis")
                                or s.get("desc"))
        if s.get("universe"):
            r.universe = first_text(
                r.universe,
                s["universe"] if isinstance(s["universe"], str)
                else json.dumps(s["universe"])[:300])
        for mk in flatten_metrics(s):
            r.add_metric(f"wave1 {date}: {mk}")
        r.add_section("wave1-scorecard", WAVE1,
                      json.dumps(s, indent=1, ensure_ascii=False,
                                 default=str)[:MAX_SECTION])
        r.add_date(date)
        if not r.source_kind:
            r.source_kind = "wave1-scorecard"
        r.tags.add("wave1")
    notes = (d.get("data") or {}).get("notes") or []
    if notes:
        r = rec(recs, "wave1-program-notes", "Wave-1 scoring program notes")
        r.add_section("wave1-scorecard", WAVE1, "\n".join(notes))
        r.add_date(date)
        if not r.source_kind:
            r.source_kind = "wave1-scorecard"


def src_set_eval(recs):
    if not SET_EVAL_DIR.exists():
        return
    for f in sorted(SET_EVAL_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        stem = f.stem
        slug = SET_EVAL_SLUG.get(stem, slugify(stem))
        r = rec(recs, slug, slug)
        strat_desc = d.get("strategy") or ""
        if strat_desc:
            r.mechanism = first_text(r.mechanism, strat_desc)
        if d.get("instrument"):
            r.universe = first_text(r.universe, d["instrument"])
        elif d.get("universe"):
            r.universe = first_text(r.universe, d["universe"])
        win = d.get("window")
        if isinstance(win, list) and win:
            extra = f"window {win[0]}..{win[-1]}"
            r.universe = first_text(r.universe,
                                    f"{r.universe} {extra}" if r.universe
                                    else extra)
        for mk in flatten_metrics(d):
            r.add_metric(f"set-eval {stem}: {mk}")
        for k, v in d.items():
            if isinstance(v, dict):
                for mk in flatten_metrics(v, prefix=k + "."):
                    r.add_metric(f"set-eval {stem}: {mk}")
        r.add_section("set-eval", f,
                      json.dumps(d, indent=1, ensure_ascii=False,
                                 default=str)[:MAX_SECTION])
        for dd in DATE_RE.findall(f.name + json.dumps(d, default=str)[:4000]):
            r.add_date(dd)
        if not r.source_kind:
            r.source_kind = "set-eval"
        r.tags.update(["set-eval", "paper-ledger"])


def src_card_comms(recs):
    if not CARDS_DIR.exists():
        return
    try:
        import yaml
    except ImportError:
        print("warn: PyYAML missing — skipping card-comms source",
              file=sys.stderr)
        return
    paths = sorted(CARDS_DIR.glob("*.yml")) + \
        sorted((CARDS_DIR / "archive").glob("*.yml"))
    for f in paths:
        try:
            raw = f.read_text(errors="replace")
        except Exception:
            continue
        if not (VERDICT_RE.search(raw) and TRADING_RE.search(raw)):
            continue
        try:
            d = yaml.safe_load(raw)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        cid = d.get("id") or f.stem
        lines = []
        for key in ("title", "brief"):
            v = d.get(key)
            if isinstance(v, str):
                lines.append(v)
        for c in d.get("comms") or []:
            if isinstance(c, dict) and c.get("text"):
                lines.append(str(c["text"]))
        for q in d.get("requests") or []:
            if isinstance(q, dict) and q.get("ask"):
                lines.append(str(q["ask"]))
        hits = []
        for text in lines:
            for part in re.split(r"(?<=[.;])\s+|\n", text):
                part = part.strip()
                if len(part) < 20 or len(part) > 1200:
                    continue
                if VERDICT_RE.search(part) and TRADING_RE.search(part):
                    hits.append(part[:MAX_CARD_LINE])
                    if len(hits) >= MAX_CARD_LINES:
                        break
            if len(hits) >= MAX_CARD_LINES:
                break
        if not hits:
            continue
        if not card_is_trading(d, cid):
            continue
        blob = " ".join(hits).lower()
        matched = []
        for rx, slug in TERM_RES:
            if rx.search(blob) and slug not in matched:
                matched.append(slug)
        targets = matched[:6] if 0 < len(matched) <= 6 else [f"card/{cid}"]
        for slug in targets:
            r = rec(recs, slug, cid)
            for h in hits[:MAX_CARD_LINES]:
                r.add_section("card-comms", f"card:{cid}", h)
            # per-slug verdict: classify on a window around the term match
            # so comparative lines ('X dead, Y leads') don't cross-attribute
            is_card_rec = slug.startswith("card/")
            for h in hits[:MAX_CARD_LINES]:
                hl = h.lower()
                if is_card_rec:
                    win = h
                else:
                    span = None
                    for rx, rslug in TERM_RES:
                        if rslug != slug:
                            continue
                        m = rx.search(hl)
                        if m:
                            span = m
                            break
                    if span is None:
                        continue  # hit doesn't mention this strategy
                    win = h[max(0, span.start() - 160):span.end() + 260]
                label = classify_verdict_label(win)
                if label:
                    r.add_verdict(label, prio=2)
                    break
                m = VERDICT_RE.search(win)
                if m:
                    r.add_verdict(m.group(0), prio=1)
                    break
            for c in (d.get("comms") or [])[:60]:
                if isinstance(c, dict) and c.get("at"):
                    r.add_date(str(c["at"])[:10])
            if d.get("updated"):
                r.add_date(str(d["updated"])[:10])
            if not r.source_kind:
                r.source_kind = "card-comms"
            r.tags.update(["card-comms", "kanban"])


SOURCES = [
    ("registry", src_registry),
    ("trl", src_trl),
    ("edge-exhaust", src_edge_exhaust),
    ("vi-eval-json", src_vi_eval_json),
    ("vi-eval-md", src_vi_eval_md),
    ("vi-scoreboard", src_vi_scoreboard),
    ("wave1", src_wave1),
    ("set-eval", src_set_eval),
    ("card-comms", src_card_comms),
]


def build_records(only=None, source_filter=None):
    recs = {}
    for name, fn in SOURCES:
        if source_filter and name not in source_filter:
            continue
        fn(recs)
    if only:
        wanted = {slugify(s) for s in only}
        recs = {k: v for k, v in recs.items() if k in wanted}
    return recs


# ---------------------------------------------------------------------------
# weaviate io
# ---------------------------------------------------------------------------

def _req(url, payload=None, method=None, timeout=60):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method or ("POST" if data else "GET"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode()
        return resp.status, json.loads(body) if body else {}


def embed(text):
    _, d = _req(f"{EMBEDDING_URL}/embed-single",
                {"text": text[:MAX_EMBED]}, timeout=60)
    return d["embedding"]


def ensure_schema():
    try:
        _req(f"{WEAVIATE_URL}/v1/schema/{CLASS}", timeout=15)
        return False
    except urllib.error.HTTPError as e:
        if e.code == 404:
            _req(f"{WEAVIATE_URL}/v1/schema", CLASS_SCHEMA, timeout=30)
            return True
        raise


def object_id(slug):
    return str(uuid.uuid5(NS, slug))


def upsert(rec):
    oid = object_id(rec.slug)
    vec = embed(embed_text(rec))
    props = finalize(rec)
    body = {"class": CLASS, "properties": props, "vector": vec}
    try:
        _req(f"{WEAVIATE_URL}/v1/objects/{CLASS}/{oid}", timeout=15)
        exists = True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            exists = False
        else:
            raise
    if exists:
        _req(f"{WEAVIATE_URL}/v1/objects/{CLASS}/{oid}", body,
             method="PUT", timeout=30)
    else:
        body["id"] = oid
        _req(f"{WEAVIATE_URL}/v1/objects", body, timeout=30)


def embed_text(rec):
    head = (f"{rec.strategy or rec.slug} | slug={rec.slug} | "
            f"verdict: {'; '.join(rec.verdict_labels()[:4])} | "
            f"mechanism: {rec.mechanism[:240]} | universe: {rec.universe[:160]} | "
            f"metrics: {'; '.join(rec.key_metrics[:3])[:400]}")
    body = "\n".join(t for _, _, t in rec.sections)[:900]
    return (head + "\n" + body)[:MAX_EMBED]


def finalize(rec):
    labels = rec.verdict_labels()
    content_parts = [
        f"# {rec.strategy or rec.slug} (slug: {rec.slug})",
        f"verdict: {' | '.join(labels)}",
        f"verdict_class: {verdict_class(rec)}",
        f"universe: {rec.universe}",
        f"mechanism: {rec.mechanism}",
        f"key_metrics: {'; '.join(rec.key_metrics)}",
        f"failure_mode: {rec.failure_mode}",
        f"date: {max(rec.dates) if rec.dates else ''}",
        f"sources: {', '.join(sorted(rec.sources))}",
        "",
    ]
    for kind, path, text in rec.sections:
        content_parts.append(f"## [{kind}] {path}\n{text}\n")
    content = "\n".join(content_parts)
    return {
        "slug": rec.slug,
        "strategy": rec.strategy or rec.slug,
        "mechanism": rec.mechanism[:2000],
        "universe": rec.universe[:1000],
        "verdict": " | ".join(labels)[:1800],
        "verdict_class": verdict_class(rec),
        "key_metrics": rec.key_metrics[:48],
        "failure_mode": rec.failure_mode[:2000],
        "date": max(rec.dates) if rec.dates else "",
        "source_kind": rec.source_kind,
        "sources": sorted(rec.sources)[:60],
        "content": content[:MAX_CONTENT],
        "tags": sorted(t for t in rec.tags if t)[:30],
    }


def count_objects():
    try:
        _, d = _req(f"{WEAVIATE_URL}/v1/graphql",
                    {"query": "{Aggregate{TradingVerdict{meta{count}}}}"},
                    timeout=30)
        return d["data"]["Aggregate"]["TradingVerdict"][0]["meta"]["count"]
    except Exception:
        return 0


SEARCH_FIELDS = ("slug strategy verdict verdict_class universe mechanism "
                 "key_metrics failure_mode date source_kind sources content "
                 "tags")


def hybrid_search(query, limit=10, verdict_class_filter=""):
    vec = embed(query)
    where = ""
    if verdict_class_filter and re.fullmatch(r"[a-z-]+", verdict_class_filter):
        where = ('where: {path:["verdict_class"] operator:Equal '
                 f'valueText:"{verdict_class_filter}"}}')
    gql = ("{ Get { TradingVerdict("
           f"hybrid: {{query: {json.dumps(query)}, vector: {json.dumps(vec)}, "
           f"alpha: 0.5}}, limit: {int(limit)} {where}) {{ "
           + " ".join(SEARCH_FIELDS.split()) + " _additional { score } } } }")
    _, d = _req(f"{WEAVIATE_URL}/v1/graphql", {"query": gql}, timeout=60)
    if d.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?")
                                     for e in d["errors"]))
    return d["data"]["Get"]["TradingVerdict"]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cmd_ingest(args):
    if not args.dry_run:
        ensure_schema()
    recs = build_records(only=args.only, source_filter=args.source)
    print(f"built {len(recs)} verdict records")
    ok = fail = 0
    for slug in sorted(recs):
        r = recs[slug]
        props = finalize(r)
        if args.dry_run:
            ok += 1
            print(f"  [dry] {slug}: class={props['verdict_class']} "
                  f"verdict={props['verdict'][:100]!r} "
                  f"metrics={len(props['key_metrics'])} "
                  f"sections={len(r.sections)} content={len(props['content'])}c")
            continue
        try:
            upsert(r)
            ok += 1
        except Exception as e:
            fail += 1
            print(f"  FAIL {slug}: {e}", file=sys.stderr)
    print(f"ingest done: {ok} upserted, {fail} failed, "
          f"collection={count_objects()}")
    return 0 if fail == 0 else 1


def shape_result(r, content_cap):
    return {
        "slug": r.get("slug"),
        "strategy": r.get("strategy"),
        "verdict": r.get("verdict"),
        "verdict_class": r.get("verdict_class"),
        "universe": r.get("universe"),
        "score": round(float((r.get("_additional") or {}).get("score", 0)), 4),
        "key_metrics": (r.get("key_metrics") or [])[:8],
        "failure_mode": (r.get("failure_mode") or "")[:400],
        "date": r.get("date"),
        "source_kind": r.get("source_kind"),
        "sources": (r.get("sources") or [])[:10],
        "content": (r.get("content") or "")[:content_cap],
    }


def cmd_search(args):
    res = hybrid_search(args.query, args.limit, args.verdict_class)
    out = []
    for r in res:
        o = shape_result(r, 500)
        o["snippet"] = o.pop("content")
        o["snippet"] = re.sub(r"\s+", " ", o["snippet"])[:500]
        out.append(o)
    print(json.dumps({"query": args.query, "total": len(out),
                      "results": out}, ensure_ascii=False, indent=2))
    return 0


def cmd_stats(_args):
    print(json.dumps({"collection": CLASS, "objects": count_objects(),
                      "weaviate": WEAVIATE_URL, "embedding": EMBEDDING_URL},
                     indent=2))
    return 0


def cmd_serve(args):
    port = args.port or int(os.environ.get("TRADING_VERDICTS_PORT", "3012"))

    class H(BaseHTTPRequestHandler):
        def _json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods",
                             "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            if self.path == "/health":
                try:
                    _req(f"{WEAVIATE_URL}/v1/.well-known/ready", timeout=10)
                    w = "ok"
                except Exception:
                    w = "error"
                try:
                    _, ed = _req(f"{EMBEDDING_URL}/health", timeout=10)
                    e = "ok" if ed.get("status") == "healthy" else "error"
                except Exception:
                    e = "error"
                self._json(200, {"status": "healthy" if w == "ok" and e == "ok"
                                 else "degraded",
                                 "mode": "hybrid", "weaviate": w,
                                 "embedding": e, "collection": CLASS,
                                 "objects": count_objects()})
            elif self.path in ("/", "/trading-search"):
                self._json(200, {"service": "trading-verdicts-index",
                                 "endpoints": [
                                     "POST /trading-search "
                                     "{query,limit,verdict_class}",
                                     "GET /health"]})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/trading-search":
                self._json(404, {"error": "not found"})
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                self._json(400, {"error": "bad json"})
                return
            q = (body.get("query") or "").strip()
            if not q:
                self._json(400, {"error": "query is required"})
                return
            try:
                res = hybrid_search(q, int(body.get("limit") or 10),
                                    body.get("verdict_class") or "")
                out = [shape_result(r, 3000) for r in res]
                self._json(200, {"query": q, "mode": "hybrid",
                                 "total": len(out), "results": out})
            except Exception as e:
                self._json(500, {"error": str(e)})

        def log_message(self, fmt, *a):
            sys.stderr.write("trading-search " + fmt % a + "\n")

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    print(f"trading-verdicts search API on :{port} "
          f"(weaviate={WEAVIATE_URL} embed={EMBEDDING_URL})")
    srv.serve_forever()
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest", help="build records and upsert to Weaviate")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--only", nargs="*", help="restrict to these slugs")
    p.add_argument("--source", nargs="*",
                   help="restrict to source names: " +
                        ",".join(n for n, _ in SOURCES))
    p.set_defaults(fn=cmd_ingest)

    p = sub.add_parser("search", help="hybrid search the collection")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--verdict-class", default="",
                   choices=["", "dead", "marginal", "alive", "unknown"])
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("serve", help="HTTP /trading-search endpoint")
    p.add_argument("--port", type=int, default=0)
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("stats", help="collection stats")
    p.set_defaults(fn=cmd_stats)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
