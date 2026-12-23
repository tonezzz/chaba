#!/usr/bin/env python3
"""verify-closeout — post-merge closeout runner for the verify: contract
(card goal-driven-auto-closeout-pipeline / OPS-1893).

Runs on idc03 (verify-closeout.timer, every 15min) from the exec
checkout ~/CascadeProjects/chaba — kept current by chaba-repo-sync, so
checks evaluate the MERGED tree, not a session worktree.

For every card in doing/review carrying a STRUCTURED verify: block
(scripts/board/verify_contract.py — prose scalars stay with the
release-lifecycle gate) with action.type=dispatch and
action.verified=true (merge-sweep's proven-on-origin stamp):

  1. resolve the card's repo exec checkout (dispatch_repos.repos() —
     repos.conf on this host; chaba -> ~/CascadeProjects/chaba)
  2. require origin/<default> to be an ancestor of the checkout HEAD —
     i.e. repo-sync already landed the merge. Behind -> defer silently
     (pending_since in the state file; one comms note after
     VERIFY_CLOSEOUT_SYNC_GRACE_S so a stuck repo-sync is visible)
  3. run the declared checks via scripts/lib/goals.py — read-only /
     --check-first per the card spec
  4. POST /verify-close {id, results} — board-api re-checks the lane /
     recoverability / review_kind / open-request gates under the card
     flock, then closes (all green, [verify] comms) or holds in review
     naming the failing checks. Never silent done.

Env: BOARD_API (default http://127.0.0.1:8787), CHABA_REPO,
VERIFY_CLOSEOUT_DRY_RUN=1, VERIFY_CLOSEOUT_SYNC_GRACE_S (default 7200),
VERIFY_CLOSEOUT_STATE (default ~/.local/state/verify-closeout.json).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_repos as dr          # noqa: E402
import verify_contract as vc         # noqa: E402 — pulls scripts/lib
import goals as goallib              # noqa: E402

API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
STATE = Path(os.environ.get(
    "VERIFY_CLOSEOUT_STATE",
    str(Path.home() / ".local" / "state" / "verify-closeout.json")))
SYNC_GRACE_S = int(os.environ.get("VERIFY_CLOSEOUT_SYNC_GRACE_S", "7200"))
DRY = os.environ.get("VERIFY_CLOSEOUT_DRY_RUN") == "1"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def api_get(path: str):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
        return json.load(r)


def api_post(path: str, payload: dict):
    req = urllib.request.Request(
        f"{API}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"pending": {}, "notes": {}}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
        tmp.replace(STATE)
    except Exception as e:
        print(f"verify-closeout: state write failed: {e}", file=sys.stderr)


def checkout_for(card: dict) -> tuple[Path | None, str]:
    """Exec checkout for the card's repo -> (path, default_branch) or
    (None, reason)."""
    a = card.get("action") or {}
    repo_name = str(a.get("repo") or "chaba")
    table = dr.repos()
    ent = table.get(repo_name)
    if ent is None:
        return None, f"repo {repo_name!r} not in repos() whitelist"
    path = ent["path"]
    if not (path / ".git").exists():
        return None, f"exec checkout {path} missing on this host"
    return path, ent.get("default_branch") or "master"


def merge_present(path: Path, branch: str) -> bool:
    """origin/<branch> is an ancestor of the checkout's HEAD — the exec
    checkout has synced past the merge (post-repo-sync precondition)."""
    r = dr.sh(["git", "-C", str(path), "fetch", "-q", "origin", branch],
              timeout=60)
    if r.returncode != 0:
        # offline/unreachable — treat as not-present rather than guess
        return False
    r = dr.sh(["git", "-C", str(path), "merge-base", "--is-ancestor",
               f"origin/{branch}", "HEAD"], timeout=30)
    return r.returncode == 0


def note_once(st: dict, cid: str, sig: str, text: str) -> bool:
    """POST /comment at most once per (card, signature) — gate-visibility
    without sweep spam. Returns True when it posted."""
    key = f"{cid}:{sig}"
    if st["notes"].get(key):
        return False
    if DRY:
        print(f"  [dry] would note {cid}: {text[:120]}")
        return True
    try:
        api_post("/comment", {"id": cid, "from": "verify-closeout",
                              "text": text})
    except Exception as e:
        print(f"verify-closeout: comment {cid} failed: {e}",
              file=sys.stderr)
        return False
    st["notes"][key] = _iso(_now())
    # bound the notes map — drop entries older than 30d
    cutoff = _now().timestamp() - 30 * 86400
    st["notes"] = {k: v for k, v in st["notes"].items()
                   if k == key or _parse_ts(v) > cutoff}
    return True


def _parse_ts(s: str) -> float:
    try:
        return datetime.fromisoformat(str(s)).timestamp()
    except Exception:
        return 0.0


def candidates(cards: list[dict]) -> list[dict]:
    out = []
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("column") or "") not in ("doing", "review"):
            continue
        if not vc.is_structured(c) or vc.verify_block(c) is None:
            continue
        a = c.get("action") or {}
        if not isinstance(a, dict):
            continue
        if str(a.get("type") or "") != "dispatch":
            continue
        if a.get("verified") is not True:
            continue
        out.append(c)
    return out


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", help="single card id (debug)")
    args = ap.parse_args()

    try:
        payload = api_get("/cards")
    except Exception as e:
        print(f"verify-closeout: /cards fetch failed: {e}",
              file=sys.stderr)
        return 1
    cards = payload.get("cards") if isinstance(payload, dict) else payload
    if args.card:
        cards = [c for c in (cards or []) if c.get("id") == args.card]

    st = load_state()
    st.setdefault("pending", {})
    st.setdefault("notes", {})

    # malformed structured verify: on a verified dispatch card — merge-
    # sweep holds it in review forever and verify-closeout can't run it;
    # surface once per card so the spec bug is visible, never silent.
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("column") or "") not in ("doing", "review"):
            continue
        a = c.get("action") or {}
        if (isinstance(a, dict)
                and str(a.get("type") or "") == "dispatch"
                and a.get("verified") is True
                and vc.is_structured(c) and vc.verify_block(c) is None):
            note_once(st, str(c.get("id") or "?"), "bad-verify",
                      "verify-closeout: card's verify: block failed "
                      "validation — fix the card (checks[] of {id, "
                      "check} in goals grammar); held in review, "
                      "never auto-closed")

    cands = candidates(cards or [])
    acted = deferred = 0
    touched_pending = set()

    for card in cands:
        cid = str(card.get("id") or "?")
        block = vc.verify_block(card)
        path, branch = checkout_for(card)
        if path is None:
            note_once(st, cid, "no-checkout",
                      f"verify-closeout: cannot run verify: — {branch}")
            deferred += 1
            continue
        if not merge_present(path, branch):
            # exec checkout hasn't synced the merge yet — defer. Surface
            # only after the grace window so a stuck repo-sync is loud.
            first = st["pending"].get(cid)
            if not first:
                st["pending"][cid] = _iso(_now())
                first = st["pending"][cid]
            touched_pending.add(cid)
            try:
                age = _now().timestamp() - _parse_ts(first)
            except Exception:
                age = 0
            if age > SYNC_GRACE_S:
                note_once(
                    st, cid, "sync-stuck",
                    f"verify-closeout: merged but {path} still lacks "
                    f"origin/{branch} after {int(age // 3600)}h — "
                    "chaba-repo-sync may be stuck; verify: checks deferred")
            deferred += 1
            continue
        st["pending"].pop(cid, None)

        results = goallib.run_goals(block["checks"], cwd=path)
        n_ok = sum(1 for r in results if r.get("ok") is True)
        if DRY:
            print(f"  [dry] {cid}: {n_ok}/{len(results)} green — "
                  f"would POST /verify-close")
            for r in results:
                print(f"        {r['id']}: ok={r['ok']} — "
                      f"{r['evidence'][:100]}")
            acted += 1
            continue
        try:
            res = api_post("/verify-close", {
                "id": cid, "from": "verify-closeout",
                "results": results})
            msg = res.get("message") or res.get("error") or "?"
            print(f"  {cid}: {msg}")
            acted += 1
        except Exception as e:
            print(f"  {cid}: /verify-close failed: {e}", file=sys.stderr)
            deferred += 1

    # prune pending entries for cards no longer candidates (closed,
    # verify removed, unverified) so the map can't grow forever
    live = {str(c.get("id")) for c in cands}
    for cid in list(st["pending"]):
        if cid not in live:
            st["pending"].pop(cid, None)
    save_state(st)
    print(f"verify-closeout: {len(cands)} candidate(s), {acted} acted, "
          f"{deferred} deferred")
    return 0


if __name__ == "__main__":
    sys.exit(main())
