"""Kanban MCP tools (read + guarded mutations)."""
from __future__ import annotations
import json, re
from .board import run, BoardError

REOPEN_RE = re.compile(r"\b(moved done -> backlog|reopen(ed)?|moved .* -> backlog)\b", re.I)
TRIAGE_MARKER = "Triage (2026-12-29):"


def _cards(payload):
    return payload.get('cards') or []


def kanban_list(column: str = 'backlog', limit: int = 100, status: str | None = None, tag: str | None = None):
    args = ['get', '--column', column, '--limit', str(limit)]
    data = run(*args)
    cards = _cards(data)
    if status:
        cards = [c for c in cards if ((c.get('action') or {}).get('status') or '').lower() == status.lower()]
    if tag:
        cards = [c for c in cards if tag in (c.get('tags') or [])]
    # compact
    out = []
    for c in cards:
        a = c.get('action') or {}
        out.append({
            'id': c.get('id'), 'title': c.get('title'), 'column': c.get('column'),
            'updated': c.get('updated'), 'status': a.get('status'), 'type': a.get('type'),
            'ansible': c.get('ansible'), 'spec_verified': c.get('spec_verified'), 'tags': c.get('tags') or [],
        })
    return {'column': column, 'count': len(out), 'cards': out}


def kanban_get(id: str, comms: int = 5):
    data = run('get', id)
    cards = _cards(data)
    if not cards:
        return {'ok': False, 'error': 'not found', 'id': id}
    c = cards[0]
    c = dict(c)
    if comms >= 0:
        c['comms'] = (c.get('comms') or [])[-comms:]
    return {'ok': True, 'card': c}


def kanban_next_untriaged(column: str = 'backlog', limit: int = 20, marker: str = TRIAGE_MARKER, from_: str = 'devin'):
    data = run('get', '--column', column, '--limit', '400')
    cards = _cards(data)
    out = []
    for c in cards:
        comms = c.get('comms') or []
        seen = any(marker in (cm.get('text') or '') and (cm.get('from') or '') == from_ for cm in comms[-8:])
        if seen:
            continue
        a = c.get('action') or {}
        out.append({'id': c.get('id'), 'title': c.get('title'), 'updated': c.get('updated'), 'status': a.get('status')})
        if len(out) >= limit:
            break
    return {'column': column, 'marker': marker, 'count': len(out), 'cards': out}


def kanban_close_candidates(column: str = 'backlog', min_score: int = 4, limit: int = 200):
    # reuse local scorer logic (inline, keep minimal)
    POS = re.compile(r"\b(done|complete|completed|fixed|landed|merged|resolved|deployed|verified|green|healthy|superseded|closed by|no longer|already done|stale|retired|satisfied)\b", re.I)
    NEG = re.compile(r"\b(blocked|needs[- ]owner|needs[- ]decision|needs[- ]fix|needs[- ]spec|waiting|defer|rate-limit|overloaded|failed|exit=1|unreachable|diverged|attention|pending|open question|still suspicious)\b", re.I)
    ACTIVE = {'queued','running','in_progress','dispatching','claimed','pending','waiting_approval','awaiting_approval'}
    data = run('get', '--column', column, '--limit', str(limit))
    rows=[]
    for c in _cards(data):
        s=0; sigs=[]; evidence=[]
        action=c.get('action') or {}; status=(action.get('status') or '').lower()
        comms=c.get('comms') or []; last=[(cm.get('text') or '') for cm in comms[-8:]]; blob='\n'.join(last)
        if c.get('column')=='backlog' and status in ('done','complete','completed','resolved'): s+=4; sigs.append('action.status=done but column=backlog')
        if status in ('failed','error'): s-=2; sigs.append(f'action.status={status}')
        if any(k in status for k in ACTIVE): s-=5; sigs.append(f'active status={status}')
        if action.get('last_failure') and 'superseded' not in blob.lower(): s-=2; sigs.append('has last_failure')
        pos=[t for t in last if POS.search(t)]
        if pos: s+=min(3,len(pos)); sigs.append('positive evidence'); evidence.append(pos[-1][:180])
        neg=[t for t in last if NEG.search(t)]
        if neg and s < 4: s-=2; sigs.append('recent blocker/needs-* signal')
        if REOPEN_RE.search(blob): s-=10; sigs.append('reopened/moved-back-after-close')
        if 'fp=cleared' in blob.lower() or 'all clear' in blob.lower(): s+=2; sigs.append('alert cleared')
        rows.append({'id':c.get('id'),'title':c.get('title'),'status':status,'score':s,'signals':sigs,'evidence':evidence[-1] if evidence else None})
    rows=[r for r in rows if r['score']>=min_score]
    rows.sort(key=lambda r:(-r['score'],r['id']))
    return {'column':column,'min_score':min_score,'count':len(rows),'candidates':rows}


def kanban_comment(id: str, text: str, from_: str = 'devin', dry_run: bool = False):
    if not text or not text.strip():
        return {'ok': False, 'error': 'empty comment'}
    if dry_run:
        return {'ok': True, 'dry_run': True, 'action': 'comment', 'id': id, 'from': from_, 'text': text}
    return run('comment', id, text, '--from', from_)


def kanban_set_fields(id: str, from_: str = 'devin', ansible: str | None = None, spec_verified: str | None = None, reason: str | None = None, dry_run: bool = False):
    args = ['card-set', id]
    if ansible is not None: args += ['--ansible', ansible]
    if spec_verified is not None: args += ['--spec-verified', spec_verified]
    if reason: args += ['--reason', reason]
    args += ['--from', from_]
    if len(args) <= 4:
        return {'ok': False, 'error': 'no fields to set'}
    if dry_run:
        return {'ok': True, 'dry_run': True, 'argv': args}
    return run(*args)


MOVE_COLUMNS = ('backlog', 'doing', 'review', 'done')
CARD_ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,79}$')
CREATE_COLUMNS = ('backlog', 'doing', 'review')
PRIORITIES = ('high', 'medium', 'low')


def kanban_create(id: str, title: str, brief: str | None = None,
                  spec: str | None = None, column: str = 'backlog',
                  priority: str | None = None,
                  tags: list[str] | str | None = None,
                  program: str | None = None, from_: str = 'devin',
                  confirm: bool = False, dry_run: bool = False):
    """Create a Kanban card via board-cli `card` (POST /card).
    Requires confirm=true (unless dry_run); refuses existing ids and column=done."""
    if not isinstance(id, str) or not CARD_ID_RE.match(id):
        return {'ok': False, 'error': f'invalid card id: {id!r} (must match {CARD_ID_RE.pattern})'}
    if not title or not str(title).strip():
        return {'ok': False, 'error': 'title is required'}
    if column not in CREATE_COLUMNS:
        return {'ok': False, 'error': f'unsupported column: {column!r} (use {CREATE_COLUMNS})'}
    if priority is not None and priority not in PRIORITIES:
        return {'ok': False, 'error': f'unsupported priority: {priority!r} (use {PRIORITIES})'}
    if tags is None:
        tag_list: list[str] = []
    elif isinstance(tags, str):
        tag_list = [t.strip() for t in tags.split(',') if t.strip()]
    elif isinstance(tags, list):
        tag_list = [str(t).strip() for t in tags if str(t).strip()]
    else:
        return {'ok': False, 'error': 'tags must be a list of strings or comma-separated string'}
    argv = ['card', '--id', id, '--title', title, '--column', column]
    if priority is not None:
        argv += ['--priority', priority]
    if brief is not None:
        argv += ['--brief', brief]
    if spec is not None:
        argv += ['--spec', spec]
    if program is not None:
        argv += ['--program', program]
    for t in tag_list:
        argv += ['--tag', t]
    if not confirm and not dry_run:
        return {'ok': False, 'error': 'confirm=true required for mutations', 'id': id}
    if dry_run:
        return {'ok': True, 'dry_run': True, 'argv': argv}
    try:
        existing = kanban_get(id, comms=0)
    except BoardError as e:
        return {'ok': False, 'error': f'existence check failed: {e}', 'id': id}
    if existing.get('ok'):
        return {'ok': False, 'error': f'card exists: {id}', 'id': id}
    return run(*argv)


def kanban_move(id: str, action: str, column: str | None = None,
                from_: str = 'devin', confirm: bool = False,
                force: bool = False, dry_run: bool = False):
    """Guarded move/close. Actions mirror board-cli `action` verbs;
    `move` requires a target column. Refuses close when recent comms
    show reopen/moved-back unless force."""
    if action not in ('close', 'queue', 'move', 'release', 'claim',
                      'retry'):
        return {'ok': False,
                'error': f'unsupported action: {action} '
                         f'(use close|queue|move|release|claim|retry)'}
    if action == 'move':
        if column not in MOVE_COLUMNS:
            return {'ok': False,
                    'error': f'move requires column in {MOVE_COLUMNS}'}
    if not confirm and not dry_run:
        return {'ok': False, 'error': 'confirm=true required for mutations',
                'id': id, 'action': action}
    if action == 'close' and not force:
        detail = kanban_get(id, comms=8)
        card = (detail or {}).get('card') or {}
        blob = '\n'.join((cm.get('text') or '')
                         for cm in (card.get('comms') or [])[-8:])
        if REOPEN_RE.search(blob):
            return {'ok': False, 'error': 'refused: recent '
                    'reopen/moved-back-after-close detected; pass '
                    'force=true after owner confirmation', 'id': id}
    if dry_run:
        return {'ok': True, 'dry_run': True, 'id': id, 'action': action,
                'column': column, 'from': from_}
    args = ['action', id, action]
    if action == 'move':
        args.append(column)
    args += ['--from', from_]
    return run(*args)
