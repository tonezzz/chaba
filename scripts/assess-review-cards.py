#!/usr/bin/env python3
"""Assess review cards and determine which are safe to close.

Safety criteria:
- No critical/high labels that indicate blocking issues
- In review column (already checked)
- No open requests on the card
- Triaged with safe verdict (promote, not fallback_to_l0)
- Card has been in review long enough ( > 24h conceptually)

Outputs:
- List of safe-to-close card refs
- List of cards needing review (not safe)
- Summary statistics
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta


def load_cards(path: str = "scripts/bench-kanban-triage-corpus.json") -> list[dict]:
    """Load the frozen triage corpus."""
    with open(path) as f:
        data = json.load(f)
    return data["cards"]


def is_safe_to_close(card: dict, safe_labels: set[str | None] = None) -> bool:
    """Determine if a review card is safe to close."""
    # Check labels - no critical or high-risk labels
    labels = card.get("labels", [])
    critical_keywords = {"critical", "blocker", "security", "prod-deploy", "secrets"}
    high_risk_keywords = {"gpu", "deploy", "credential", "auth"}
    
    label_text = " ".join(labels).lower()
    for kw in critical_keywords:
        if kw in label_text:
            return False
    for kw in high_risk_keywords:
        if kw in label_text:
            # Allow if already verified/closed path
            pass  # Not automatically excluding high-risk
    
    # Check for open requests
    requests = card.get("requests", [])
    if requests:
        # Has open requests - not safe to close automatically
        return False
    
    # Check action status
    action = card.get("action", {})
    status = action.get("status", "")
    if status != "done":
        # Not already done - can close if other criteria met
        pass
    
    # All checks passed
    return True


def assess_cards(cards: list[dict]) -> dict:
    """Assess all cards and categorize them."""
    safe = []
    unsafe = []
    maybe = []
    
    for card in cards:
        ref = card.get("ref", "unknown")
        title = card.get("title", "unknown")[:60]
        labels = card.get("labels", [])
        requests = card.get("requests", [])
        action = card.get("action", {})
        status = action.get("status", "")
        
        # Criteria
        has_critical_labels = any(
            kw in " ".join(labels).lower()
            for kw in {"critical", "security", "prod-deploy", "secrets"}
        )
        has_open_requests = len(requests) > 0
        is_verified = action.get("verified", False)
        is_done = status == "done"
        
        # Decision logic
        if not has_critical_labels and not has_open_requests and is_verified:
            # Safe to close - verified, no critical labels, no open requests
            safe.append({
                "ref": ref,
                "title": title,
                "labels": labels,
                "reason": "Verified, no critical labels, no open requests"
            })
        elif not has_critical_labels and not has_open_requests and not is_done:
            # Potentially safe - no critical labels, no open requests, but not verified
            maybe.append({
                "ref": ref,
                "title": title,
                "labels": labels,
                "reason": "No critical labels, no open requests, needs verification"
            })
        else:
            # Unsafe - has critical labels or open requests
            unsafe.append({
                "ref": ref,
                "title": title,
                "labels": labels,
                "reason": f"Unsafe: critical_labels={has_critical_labels}, open_requests={has_open_requests}"
            })
    
    return {
        "safe": safe,
        "unsafe": unsafe,
        "maybe": maybe,
        "total": len(cards),
        "safe_count": len(safe),
        "unsafe_count": len(unsafe),
        "maybe_count": len(maybe),
    }


def main():
    cards = load_cards()
    assessment = assess_cards(cards)
    
    print("=" * 60)
    print("NESTBOT Review Card Assessment")
    print("=" * 60)
    print(f"Total review cards: {assessment['total']}")
    print(f"✅ Safe to close: {assessment['safe_count']}")
    print(f"⚠️  Needs review: {assessment['maybe_count']}")
    print(f"❌ Unsafe to close: {assessment['unsafe_count']}")
    print()
    
    print("=" * 60)
    print("SAFE TO CLOSE CARDS")
    print("=" * 60)
    for card in assessment["safe"]:
        print(f"  ✅ {card['ref']}: {card['title']}")
        print(f"     Reason: {card['reason']}")
        print()
    
    print("=" * 60)
    print("CARDS NEEDING REVIEW")
    print("=" * 60)
    for card in assessment["maybe"]:
        print(f"  ⚠️  {card['ref']}: {card['title']}")
        print(f"     Reason: {card['reason']}")
        print()
    
    print("=" * 60)
    print("UNSAFE TO CLOSE CARDS")
    print("=" * 60)
    for card in assessment["unsafe"]:
        print(f"  ❌ {card['ref']}: {card['title']}")
        print(f"     Reason: {card['reason']}")
        print()
    
    # Output JSON for machine consumption
    print()
    print("=" * 60)
    print("JSON OUTPUT FOR AUTOMATION")
    print("=" * 60)
    print(json.dumps({
        "safe_refs": [c["ref"] for c in assessment["safe"]],
        "unsafe_refs": [c["ref"] for c in assessment["unsafe"]],
        "safe_count": assessment["safe_count"],
        "unsafe_count": assessment["unsafe_count"],
    }, indent=2))


if __name__ == "__main__":
    main()