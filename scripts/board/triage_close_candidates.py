#!/usr/bin/env python3
"""Read-only close-candidate scorer for Kanban backlog/review cards.

Heuristic only — NEVER auto-closes. Use output as a review queue.
"""
from __future__ import annotations
import argparse, json, subprocess, sys, re
from pathlib import Path

BOARD = ['python3', 'scripts/board/board-cli.py']
POS = re.compile(r"\b(done|complete|completed|fixed|landed|merged|resolved|deployed|verified|green|healthy|superseded|closed by|no longer|already done|stale|retired|satisfied)\b", re.I)
NEG = re.compile(r"\b(blocked|needs[- ]owner|needs[- ]decision|needs[- ]fix|needs[- ]spec|waiting|defer|rate-limit|overloaded|failed|exit=1|unreachable|diverged|attention|pending|open question|still suspicious)\b", re.I)
REOPEN = re.compile(r"\b(moved done -> backlog|reopen(ed)?|moved .* -> backlog)\b", re.I)
ACTIVE = {'queued','running','in_progress','dispatching','claimed','pending','waiting_approval','awaiting_approval'}


def cli(*args):
    r = subprocess.run(BOARD + list(args), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr.strip() or r.stdout.strip(), file=sys.stderr)
        sys.exit(r.returncode)
    return json.loads(r.stdout)


def score(card):
    sigs=[]; evidence=[]
    s=0
    action = card.get('action') or {}
    status = (action.get('status') or '').lower()
    comms = card.get('comms') or []
    last = [(c.get('text') or '') for c in comms[-8:]]
    last_blob = " \n".join(last)

    if card.get('column') == 'backlog' and status in ('done','complete','completed','resolved'):
        s += 4; sigs.append('action.status=done but column=backlog')
    if status in ('failed','error'):
        s -= 2; sigs.append(f'action.status={status}')
    if any(k in status for k in ACTIVE):
        s -= 5; sigs.append(f'active status={status}')
    if action.get('last_failure') and 'superseded' not in last_blob.lower():
        s -= 2; sigs.append('has last_failure')

    pos = [t for t in last if POS.search(t)]
    if pos:
        s += min(3, len(pos)); sigs.append('positive evidence in recent comms'); evidence.append(pos[-1][:180])

    neg_hits = [t for t in last if NEG.search(t)]
    if neg_hits and s < 4:
        s -= 2; sigs.append('recent blocker/needs-* signal')

    if REOPEN.search(last_blob):
        s -= 10; sigs.append('reopened/moved back after close (owner signal)')

    if 'fp=cleared' in last_blob.lower() or 'all clear' in last_blob.lower():
        s += 2; sigs.append('alert cleared')
    if 'timer-alert-' in card.get('id','') and s >= 2:
        s += 1; sigs.append('timer-alert pattern')

    return s, sigs, evidence


def main():
    ap = argparse.ArgumentParser(description='Read-only kanban close-candidate scorer (no mutations).')
    ap.add_argument('--column', default='backlog')
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--min-score', type=int, default=4)
    ap.add_argument('--json', action='store_true', help='JSON output')
    ap.add_argument('--show-all', action='store_true', help='Show all scored cards, not just candidates')
    args = ap.parse_args()

    data = cli('get', '--column', args.column, '--limit', str(args.limit))
    cards = data.get('cards', [])
    rows=[]
    for c in cards:
        s, sigs, evidence = score(c)
        rows.append({'id': c['id'], 'title': c.get('title'), 'column': c.get('column'), 'status': (c.get('action') or {}).get('status'), 'score': s, 'signals': sigs, 'evidence': evidence})
    rows.sort(key=lambda r: (-r['score'], r['id']))
    out = rows if args.show_all else [r for r in rows if r['score'] >= args.min_score]

    if args.json:
        print(json.dumps({'column': args.column, 'total': len(cards), 'candidates': out}, ensure_ascii=False, indent=2))
        return

    print(f"# Close candidates ({args.column}, min-score={args.min_score})")
    print(f"Found {len(out)} / {len(cards)} cards\n")
    for r in out:
        print(f"- {r['id']} score={r['score']} status={r['status']}")
        print(f"  - title: {r['title']}")
        print(f"  - signals: {'; '.join(r['signals']) or '-'}")
        if r['evidence']:
            print(f"  - evidence: {r['evidence'][-1][:200]}")
        print(f"  - proposed (confirm first): `python3 scripts/board/board-cli.py action {r['id']} close --from devin`")

if __name__ == '__main__':
    main()
