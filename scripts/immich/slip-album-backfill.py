#!/usr/bin/env python3
"""slip-album-backfill — add every registered slip/doc asset to its
Immich album ("Gold Slips" / "Other Docs"), once.

Reads the watcher's per-asset register rows from
gdrive:takeout-nest/classified/iphone-slips/*.json, maps each asset to
its album by extracted side (buy|sell -> Gold Slips, else Other Docs),
and PUTs them in batches. Idempotent — Immich ignores duplicate album
memberships, so re-runs are safe.

Run on con01 (needs ~/.config/secrets/immich.env + rclone gdrive:).
Card: iphone-slip-ingest-immich (OPS-1786).
"""
import json, os, subprocess, sys
import urllib.request

HOME = os.path.expanduser('~')
REGISTER_DIR = 'gdrive:takeout-nest/classified/iphone-slips'
RCLONE = os.path.join(HOME, '.local/bin/rclone')
if not os.path.exists(RCLONE):
    RCLONE = 'rclone'
BATCH = 200


def load_env():
    env = dict(os.environ)
    p = os.path.join(HOME, '.config/secrets/immich.env')
    for ln in open(p):
        ln = ln.strip()
        if ln and not ln.startswith('#') and '=' in ln:
            k, v = ln.split('=', 1)
            env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def api(env, path, data=None, method=None):
    url = env['IMMICH_BASE_URL'].rstrip('/') + path
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers={
        'x-api-key': env['IMMICH_API_KEY'],
        'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def rclone(args, timeout=300):
    r = subprocess.run([RCLONE] + args, capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f'rclone {args[0]}: {r.stderr.strip()[:200]}')
    return r


def album_key(row):
    side = ((row.get('fields') or {}).get('side') or '').lower()
    return 'gold' if side in ('buy', 'sell') else 'docs'


def main():
    env = load_env()
    names = rclone(['lsf', REGISTER_DIR]).stdout.split()
    rows = []
    for name in names:
        if not name.endswith('.json'):
            continue
        try:
            row = json.loads(rclone(['cat', f'{REGISTER_DIR}/{name}']).stdout)
            if row.get('asset_id'):
                rows.append(row)
        except Exception as e:
            print(f'WARN skip {name}: {e}')
    print(f'{len(rows)} register rows')

    albums = {a['albumName']: a['id'] for a in api(env, '/api/albums')}
    groups = {'gold': [], 'docs': []}
    for row in rows:
        groups[album_key(row)].append(row['asset_id'])

    name_of = {'gold': 'Gold Slips', 'docs': 'Other Docs'}
    total = 0
    for key, ids in groups.items():
        ids = sorted(set(ids))
        album_id = albums.get(name_of[key])
        if not album_id:
            album_id = api(env, '/api/albums',
                           {'albumName': name_of[key]}).get('id')
        print(f'{name_of[key]}: {len(ids)} assets -> {album_id}')
        for i in range(0, len(ids), BATCH):
            chunk = ids[i:i + BATCH]
            api(env, f'/api/albums/{album_id}/assets',
                {'ids': chunk}, method='PUT')
            total += len(chunk)
            print(f'  added {min(i + BATCH, len(ids))}/{len(ids)}')
    print(f'done: {total} asset-album links queued')
    return 0


if __name__ == '__main__':
    sys.exit(main())
