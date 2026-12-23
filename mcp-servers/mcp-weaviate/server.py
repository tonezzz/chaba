#!/usr/bin/env python3
"""mcp-weaviate — FastMCP wrapper for the Weaviate hybrid search API.

Calls the local Weaviate search API (port 3002) which embeds queries and
performs hybrid BM25 + vector search over the SSOTDocument collection.
"""
import json
import os
import urllib.error
import urllib.request
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mcp-weaviate")

SEARCH_URL = os.environ.get("WEAVIATE_SEARCH_URL", "http://localhost:3002").rstrip("/")


def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    url = f"{SEARCH_URL}{path}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get(path: str) -> dict[str, Any]:
    url = f"{SEARCH_URL}{path}"
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


@mcp.tool()
def search_kb(
    query: str,
    limit: int = 10,
    type: str = "",
    category: str = "",
) -> str:
    """Semantic search over the KB/SSOT knowledge base.

    Uses hybrid BM25 + vector search with all-MiniLM-L6-v2 embeddings.

    Args:
        query: Natural language search query.
        limit: Max results to return (default 10, max 50).
        type: Optional filter by document type: ssot, kb, docs, architecture, session.
        category: Optional filter by category: infrastructure, apps, sessions, etc.

    Returns:
        JSON array of matching documents with title, path, type, similarity score,
        content snippet, and tags.
    """
    if not query or not query.strip():
        return json.dumps({"error": "query is required"})

    filters: dict[str, str] = {}
    if type:
        filters["type"] = type
    if category:
        filters["category"] = category

    try:
        payload: dict[str, Any] = {
            "query": query,
            "limit": min(limit, 50),
            "filters": filters,
        }
        return json.dumps(_post("/search", payload), ensure_ascii=False, indent=2)
    except urllib.error.HTTPError as exc:
        return json.dumps({
            "error": f"Search API HTTP {exc.code}",
            "body": exc.read().decode("utf-8", errors="replace")[:500],
            "search_url": SEARCH_URL,
        })
    except Exception as exc:
        return json.dumps({"error": str(exc), "search_url": SEARCH_URL})


@mcp.tool()
def search_kb_status() -> str:
    """Check health of the Weaviate search service."""
    try:
        return json.dumps(_get("/health"))
    except urllib.error.URLError as e:
        return json.dumps({"error": str(e), "search_url": SEARCH_URL})


TRADING_WEAVIATE_URL = os.environ.get(
    "TRADING_WEAVIATE_URL", "http://100.123.163.11:8084").rstrip("/")
TRADING_EMBEDDING_URL = os.environ.get(
    "TRADING_EMBEDDING_URL", "http://100.123.163.11:5000").rstrip("/")


def _embed(text: str) -> list:
    req = urllib.request.Request(
        f"{TRADING_EMBEDDING_URL}/embed-single",
        data=json.dumps({"text": text[:1800]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))["embedding"]


def _graphql_weaviate(query: str) -> dict[str, Any]:
    url = f"{TRADING_WEAVIATE_URL}/v1/graphql"
    data = json.dumps({"query": query}).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


@mcp.tool()
def search_trading_verdicts(
    query: str,
    limit: int = 10,
    verdict_class: str = "",
) -> str:
    """Semantic search over the TradingVerdict graveyard/evidence collection.

    Hybrid BM25 + vector search (all-MiniLM-L6-v2) over every trading
    strategy verdict: edge-exhaust studies, vi-eval scoreboards, TRL
    artifacts, the strategy registry, card comms verdicts and set-eval
    paper ledgers. Use BEFORE proposing any new trading strategy or
    factor — answers 'has anything like this died?'.

    Args:
        query: Natural language query, e.g. 'momentum small cap'.
        limit: Max results (default 10, max 25).
        verdict_class: Optional filter: dead | marginal | alive | unknown.

    Returns:
        JSON array of verdict records with slug, strategy, verdict labels,
        verdict_class, universe, key_metrics, failure_mode, date, sources
        and a content snippet.
    """
    if not query or not query.strip():
        return json.dumps({"error": "query is required"})
    if verdict_class and verdict_class not in (
            "dead", "marginal", "alive", "unknown"):
        return json.dumps({"error": "verdict_class must be one of "
                                     "dead|marginal|alive|unknown"})
    try:
        vector = _embed(query.strip())
        where = ""
        if verdict_class:
            where = ('where: {path:["verdict_class"] operator:Equal '
                     f'valueText:"{verdict_class}"}}')
        gql = (
            "{ Get { TradingVerdict("
            f"hybrid: {{query: {json.dumps(query.strip())}, "
            f"vector: {json.dumps(vector)}, alpha: 0.5}}, "
            f"limit: {min(int(limit), 25)} {where}) {{ "
            "slug strategy verdict verdict_class universe mechanism "
            "key_metrics failure_mode date source_kind sources "
            "content _additional { score } } } }")
        data = _graphql_weaviate(gql)
        if data.get("errors"):
            return json.dumps({"error": "; ".join(
                e.get("message", "?") for e in data["errors"])})
        rows = data.get("data", {}).get("Get", {}).get("TradingVerdict", [])
        out = []
        for r in rows:
            snippet = " ".join((r.get("content") or "").split())[:500]
            out.append({
                "slug": r.get("slug"),
                "strategy": r.get("strategy"),
                "verdict": r.get("verdict"),
                "verdict_class": r.get("verdict_class"),
                "universe": r.get("universe"),
                "score": round(float(
                    (r.get("_additional") or {}).get("score", 0)), 4),
                "key_metrics": (r.get("key_metrics") or [])[:6],
                "failure_mode": (r.get("failure_mode") or "")[:300],
                "date": r.get("date"),
                "source_kind": r.get("source_kind"),
                "sources": (r.get("sources") or [])[:8],
                "snippet": snippet,
            })
        return json.dumps({"query": query, "mode": "hybrid",
                           "total": len(out), "results": out},
                          ensure_ascii=False, indent=2)
    except urllib.error.URLError as e:
        return json.dumps({"error": f"trading verdicts service "
                                     f"unavailable: {e}",
                           "weaviate": TRADING_WEAVIATE_URL})
    except Exception as e:
        return json.dumps({"error": str(e),
                           "weaviate": TRADING_WEAVIATE_URL})


if __name__ == "__main__":
    mcp.run(transport="stdio")
