from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import hashlib
import importlib
import shadow_alerts as sa  # noqa: E402
from .util import LIVE, LOOP_DAEMON, PROGRAM_CARD, TG_PROJECT, WIKI_JOURNAL_URL, _now_iso


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- publish + telegram ---------------------------------------------------------------

def _tg_send(text: str, reply_to: int | None = None,
             thread_id: int | None = None) -> dict:
    """ChabaGold Telegram via tg_send.py — gold bot direct (market
    topic + reply-chain under the day's brief anchor), ssh-idc03 relay
    fallback. Never raises (Tony routing directive 2026-12-16: every
    loop output posts to ChabaGold)."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        resp = tg.send_gold_bot(text, thread_id=thread_id,
                                reply_to=reply_to)
        if resp is not None:
            return resp
        return tg.send_relay(8919, text, thread_id=287,
                             project_id="gold-trade") or {"ok": False}
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] chabagold tg failed: {e}", file=sys.stderr)
        return {"ok": False, "error": str(e)}


def _tg_send_photo(path, caption: str = "", thread_id=None,
                   reply_to=None):
    """ChabaGold photo via tg_send.send_gold_bot_photo — the market
    chart rides the 08:45 brief as a photo-with-caption. None when the
    gold-bot creds are absent (caller falls back to a text send);
    {ok, message_id} otherwise."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        return tg.send_gold_bot_photo(path, caption=caption,
                                      thread_id=thread_id,
                                      reply_to=reply_to)
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] chabagold photo failed: {e}",
              file=sys.stderr)
        return None


def market_topic_id() -> int | None:
    """ChabaGold 'market' forum topic id, or None — Topics not enabled
    on the group yet (board request pending); callers then reply-chain
    in the main chat instead."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        return tg.market_thread_id()
    except Exception:
        return None


def ensure_market_topic_id() -> int | None:
    """market_topic_id() plus createForumTopic self-heal — the 08:45
    brief (the day's anchor) owns topic creation; once Tony enables
    Topics on ChabaGold the first brief run creates + binds 'market'.
    None while the group is a plain chat (reply-chain covers it)."""
    tid = market_topic_id()
    if tid is not None:
        return tid
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        return tg.ensure_market_topic()
    except Exception:
        return None


def _market_anchor(loop: dict, day: str) -> dict:
    """Today's market-thread anchor — the 08:45 brief message
    {message_id, topic, at} that tracks + reconcile reply under."""
    return ((loop.get("market") or {}).get(day) or {})


def _market_anchor_set(loop: dict, day: str, resp: dict,
                       topic: int | None) -> None:
    mid = (resp or {}).get("message_id")
    if mid is None:
        return
    loop.setdefault("market", {})[day] = {
        "message_id": int(mid), "topic": topic, "at": _now_iso()}


def publish_event(title: str, body: str, idem: str, dry_run: bool,
                  meta_extra: dict | None = None,
                  freshness: dict | None = None,
                  sources: list | None = None,
                  parent: str | None = None) -> dict:
    meta = {"summary": title[:80], "daily_loop": True,
            "advisory_only": True}
    meta.update(meta_extra or {})
    payload = {
        "from": LOOP_DAEMON,
        "kind": "milestone",
        "title": title,
        "body": body,
        "source": LOOP_DAEMON,
        "confidence": "measured",
        "visibility": "members",
        "evidence": [WIKI_JOURNAL_URL],
        "project": TG_PROJECT,
        "card": PROGRAM_CARD,
        "sinks": ["board", "telegram", "json"],
        "idempotency_key": idem,
        "occurred_at": _now_iso(),
        "meta": meta,
    }
    # ReportEvent schema v2 (card tg-report-event-schema-freshness):
    # freshness{as_of,kind} drives the ·live/·EOD badge suffix the
    # TelegramSink renderer puts on every number line; sources names
    # the data provenance.
    if freshness:
        payload["freshness"] = freshness
    if sources:
        payload["sources"] = sources
    if parent:
        payload["parent"] = parent
    if dry_run:
        return {"dry_run": True, "would_post": title}
    return sa.post_json(f"{sa.board_api_base()}/publish", payload)


def push_journal_wiki(records: list[dict], marks: dict,
                      loop_state: dict):
    """Render + push the shared journal page. The dedupe hash lives in
    loop_state.json (this job's own state) — state.json stays purely
    shadow-alerts-owned; a redundant same-content push by the other job
    is cheap and rare."""
    text = sa.render_journal_page(records, marks)
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    wj = loop_state.setdefault("wiki_journal", {})
    if digest == wj.get("hash"):
        return None
    r = sa.post_json(f"{sa.board_api_base()}/wiki/page",
                     {"from": LOOP_DAEMON,
                      "title": sa.WIKI_JOURNAL_TITLE, "wikitext": text,
                      "summary": f"daily-loop journal regen "
                                 f"({len(records)} entries)"},
                     timeout=90)
    wj.update({"title": sa.WIKI_JOURNAL_TITLE, "hash": digest,
               "pushed_at": _now_iso(), "result": r})
    return r
