#!/usr/bin/env python3
"""catalog-build — build gdrive:takeout-nest/catalog/photos.db, the
SQLite catalog + dedup ledger for the Takeout photo nest.

Sources (all on the store, read via rclone):
  extracted/photos/**            -> one row per media file; the
                                    -<hash8> filename suffix IS the
                                    content hash (sha1[:8] of bytes,
                                    written by tools/extract.py)
  index/rows-*.jsonl             -> taken_ts / lat / lon / source_zip,
                                    joined via (album dir, original
                                    basename)
  classified/index/<slug>.jsonl  -> slip verdicts, joined via the same
                                    hash8 embedded in each classified
                                    path's basename
  manifest/*-classify.json       -> slug -> album dir map (not needed
                                    for the hash join; kept for stats)

Outputs (uploaded back to <store>/catalog/):
  photos.db          SQLite: photos(PK content_hash), albums rollup,
                     slips view (is_slip AND conf >= 0.7)
  known-hashes.txt   'hash8<TAB>size_bytes' per line — the dedup
                     skip-list consumed by extract.py --skip-known
  stats-latest.json  build ledger (counts, collisions, join coverage)

content_hash is only 32 bits — collisions are possible at library
scale. known-hashes.txt therefore carries the byte size alongside the
hash and extract.py --skip-known requires BOTH to match before
skipping, which makes a false skip need hash8+size coincidence.

Canonical home: repo tools/catalog-build.py — run it on any host with
rclone gdrive: access (declared as the takeout-nest-catalog job).

Usage: catalog-build.py [--store gdrive:takeout-nest]
       [--workdir DIR] [--keep] [--limit N]
"""
import argparse, datetime, json, os, re, shutil, sqlite3, subprocess
import sys, tempfile, time

HASH_RE = re.compile(r'-([0-9a-fA-F]{8})\.[^.]+$')
SLIP_CONF = 0.7
ICT = datetime.timezone(datetime.timedelta(hours=7))


def say(msg):
    print(f'{time.strftime("%H:%M:%S")} {msg}', flush=True)


def resolve_rclone():
    r = shutil.which('rclone')
    if r:
        return r
    cand = os.path.expanduser('~/.local/bin/rclone')
    return cand if os.path.exists(cand) else 'rclone'


RCLONE = resolve_rclone()


def rc(args, check=True, timeout=7200, **kw):
    r = subprocess.run([RCLONE] + args, capture_output=True,
                       text=kw.pop('text', True), timeout=timeout, **kw)
    if check and r.returncode != 0:
        raise RuntimeError(
            f'rclone {args[0]}: {r.stderr.strip()[:300] or r.stdout.strip()[:300]}')
    return r


def media_relpath(name):
    """Same mapping extract.py uses: zip member path -> dir under
    extracted/photos/ (e.g. 'Takeout/Google Photos/A/x.jpg' ->
    'Google Photos/A')."""
    p = name
    for pre in ('Takeout/', 'Google Photos/', 'Google Photos'):
        if p.startswith(pre):
            p = p[len(pre):]
            break
    parts = [s for s in p.split('/')[:-1] if s not in ('', '.', '..')]
    return '/'.join(parts)


def split_hash_name(fn):
    """'<stem>-<hash8>.<ext>' -> (hash8, '<stem>.<ext>'); (None, fn)
    when the suffix is absent."""
    m = HASH_RE.search(fn)
    if not m:
        return None, fn
    return m.group(1).lower(), fn[:m.start(1) - 1] + fn[m.end(1):]


def album_of(rel_path):
    """Album rollup key: first dir under 'Google Photos/' (or the top
    dir for non-Google-Photos layouts); '(root)' for loose files."""
    parts = [p for p in rel_path.split('/')[:-1] if p]
    if not parts:
        return '(root)'
    if parts[0] == 'Google Photos':
        return parts[1] if len(parts) > 1 else '(root)'
    return parts[0]


def list_extracted(root):
    """{rel_path: size} for every file under <root> via one lsjson."""
    out = rc(['lsjson', root, '--recursive', '--files-only'],
             timeout=3600).stdout
    files = {}
    for ent in json.loads(out or '[]'):
        if ent.get('IsDir'):
            continue
        p = ent.get('Path') or ent.get('Name') or ''
        p = p.lstrip('/')
        if p:
            files[p] = int(ent.get('Size') or 0)
    return files


def load_jsonl_dir(d):
    rows = []
    if not os.path.isdir(d):
        return rows
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.jsonl'):
            continue
        with open(os.path.join(d, fn), encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def build_index_map(index_dir):
    """(album_rel, orig_basename) -> index row, for k=photo rows."""
    imap = {}
    dups = 0
    for r in load_jsonl_dir(index_dir):
        if r.get('k') != 'photo' or not r.get('m'):
            continue
        m = r['m']
        key = (media_relpath(m), os.path.basename(m))
        if key in imap:
            dups += 1
        imap[key] = r
    return imap, dups


def build_slip_map(cls_dir):
    """content_hash -> best (max conf) classified row."""
    slips = {}
    n_rows = 0
    for r in load_jsonl_dir(cls_dir):
        n_rows += 1
        p = r.get('p') or ''
        h8, _orig = split_hash_name(os.path.basename(p))
        if not h8:
            continue
        cur = slips.get(h8)
        if cur is None or float(r.get('c') or 0) > float(cur.get('c') or 0):
            slips[h8] = r
    return slips, n_rows


def merge_photo(dst, src):
    """Fold a duplicate-hash file into the kept row: prefer indexed /
    dated fields, remember the alternate path."""
    alt = json.loads(dst.get('alt_paths') or '[]')
    if src['rel_path'] not in alt:
        alt.append(src['rel_path'])
    dst['alt_paths'] = json.dumps(alt, ensure_ascii=False)
    for k in ('taken_ts', 'taken_iso', 'lat', 'lon', 'source_zip',
              'member', 'title', 'has_index'):
        if not dst.get(k) and src.get(k):
            dst[k] = src[k]
    for k in ('slip_is', 'slip_kind', 'slip_bank', 'slip_amount',
              'slip_date', 'slip_conf', 'slip_reason'):
        if not dst.get(k) and src.get(k):
            dst[k] = src[k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--store', default='gdrive:takeout-nest')
    ap.add_argument('--extract-root', default='',
                    help='default <store>/extracted/photos')
    ap.add_argument('--workdir', default='')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--limit', type=int, default=0,
                    help='debug: only first N extracted files')
    args = ap.parse_args()

    extract_root = args.extract_root or f'{args.store}/extracted/photos'
    t0 = time.time()
    host = os.uname().nodename
    if args.workdir:
        os.makedirs(args.workdir, exist_ok=True)
        work = tempfile.mkdtemp(prefix='cat-', dir=args.workdir)
    else:
        work = tempfile.mkdtemp(prefix='takeout-cat-')
    say(f'catalog-build on {host}: store={args.store}')

    stats = {'store': args.store, 'worker': host,
             'started': datetime.datetime.now(datetime.timezone.utc)
             .isoformat(timespec='seconds'),
             'errors': []}
    try:
        say('listing extracted/photos ...')
        ext_files = list_extracted(extract_root)
        stats['extracted_files_listed'] = len(ext_files)
        say(f'  {len(ext_files)} files')
        if args.limit:
            ext_files = dict(list(sorted(ext_files.items()))[:args.limit])

        say('fetching index shards ...')
        idx_dir = os.path.join(work, 'index')
        os.makedirs(idx_dir, exist_ok=True)
        rc(['copy', f'{args.store}/index', idx_dir,
            '--stats-one-line', '--stats', '60s'], timeout=3600)
        say('fetching classified shards ...')
        cls_dir = os.path.join(work, 'classified')
        os.makedirs(cls_dir, exist_ok=True)
        rc(['copy', f'{args.store}/classified/index', cls_dir,
            '--stats-one-line', '--stats', '60s'],
           check=False, timeout=3600)

        imap, idups = build_index_map(idx_dir)
        stats['index_photo_rows'] = len(imap)
        stats['index_key_duplicates'] = idups
        slips, n_cls = build_slip_map(cls_dir)
        stats['classified_rows'] = n_cls
        stats['classified_hashes'] = len(slips)
        say(f'  index map {len(imap)} keys ({idups} dup keys), '
            f'{len(slips)} slip hashes from {n_cls} rows')

        # ---- assemble photo rows -------------------------------------
        photos = {}
        no_hash = joined = slips_joined = 0
        for rel, size in sorted(ext_files.items()):
            fn = os.path.basename(rel)
            h8, orig = split_hash_name(fn)
            if not h8:
                no_hash += 1
                continue
            dpath = rel.rsplit('/', 1)[0] if '/' in rel else ''
            row = {
                'content_hash': h8,
                'album': album_of(rel),
                'album_path': dpath,
                'name': fn,
                'rel_path': rel,
                'ext': os.path.splitext(fn)[1].lower(),
                'size_bytes': size,
                'taken_ts': None, 'taken_iso': None,
                'lat': None, 'lon': None,
                'source_zip': None, 'member': None, 'title': None,
                'has_index': 0,
                'slip_is': 0, 'slip_kind': None, 'slip_bank': None,
                'slip_amount': None, 'slip_date': None,
                'slip_conf': None, 'slip_reason': None,
                'alt_paths': '[]',
            }
            ir = imap.get((dpath, orig))
            if ir is not None:
                joined += 1
                row['has_index'] = 1
                row['taken_ts'] = ir.get('t')
                if ir.get('t'):
                    row['taken_iso'] = datetime.datetime.fromtimestamp(
                        int(ir['t']), ICT).strftime('%Y-%m-%d %H:%M')
                row['lat'] = ir.get('lat')
                row['lon'] = ir.get('lon')
                row['source_zip'] = ir.get('z')
                row['member'] = ir.get('m')
                row['title'] = ir.get('n')
            sr = slips.get(h8)
            if sr is not None:
                slips_joined += 1
                row['slip_is'] = 1 if sr.get('s') else 0
                row['slip_kind'] = sr.get('k')
                row['slip_bank'] = sr.get('b')
                row['slip_amount'] = sr.get('a')
                row['slip_date'] = sr.get('d')
                row['slip_conf'] = sr.get('c')
                row['slip_reason'] = sr.get('r')
            if h8 in photos:
                stats.setdefault('hash_collisions', 0)
                stats['hash_collisions'] += 1
                merge_photo(photos[h8], row)
            else:
                photos[h8] = row
        stats['photos'] = len(photos)
        stats['files_without_hash_suffix'] = no_hash
        stats['index_joined'] = joined
        stats['slip_joined'] = slips_joined
        stats['slip_hits_ge_07'] = sum(
            1 for r in photos.values()
            if r['slip_is'] and (r['slip_conf'] or 0) >= SLIP_CONF)
        say(f'  {len(photos)} photos ({stats["hash_collisions"] if "hash_collisions" in stats else 0} '
            f'hash collisions merged), {joined} index-joined, '
            f'{slips_joined} slip-joined, '
            f'{stats["slip_hits_ge_07"]} slips >= {SLIP_CONF}')

        # ---- sqlite ----------------------------------------------------
        db_path = os.path.join(work, 'photos.db')
        db = sqlite3.connect(db_path)
        db.execute('PRAGMA journal_mode=OFF')
        db.execute('PRAGMA synchronous=OFF')
        db.executescript('''
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE photos(
          content_hash TEXT PRIMARY KEY,
          album TEXT, album_path TEXT, name TEXT, rel_path TEXT,
          ext TEXT, size_bytes INTEGER,
          taken_ts INTEGER, taken_iso TEXT,
          lat REAL, lon REAL,
          source_zip TEXT, member TEXT, title TEXT, has_index INTEGER,
          slip_is INTEGER, slip_kind TEXT, slip_bank TEXT,
          slip_amount TEXT, slip_date TEXT, slip_conf REAL,
          slip_reason TEXT, alt_paths TEXT
        );
        CREATE INDEX idx_photos_taken ON photos(taken_ts);
        CREATE INDEX idx_photos_album ON photos(album);
        CREATE INDEX idx_photos_zip ON photos(source_zip);
        CREATE TABLE albums(
          album TEXT PRIMARY KEY,
          album_path TEXT,
          photos INTEGER, bytes INTEGER,
          first_taken INTEGER, last_taken INTEGER,
          slips INTEGER
        );
        CREATE VIEW slips AS
          SELECT content_hash, album, name, rel_path, taken_iso,
                 lat, lon, slip_kind, slip_bank, slip_amount,
                 slip_date, slip_conf, slip_reason
          FROM photos
          WHERE slip_is = 1 AND slip_conf >= 0.7;
        ''')
        cols = ('content_hash,album,album_path,name,rel_path,ext,'
                'size_bytes,taken_ts,taken_iso,lat,lon,source_zip,'
                'member,title,has_index,slip_is,slip_kind,slip_bank,'
                'slip_amount,slip_date,slip_conf,slip_reason,alt_paths')
        q = 'INSERT OR REPLACE INTO photos(' + cols + ') VALUES(' + \
            ','.join('?' * 23) + ')'
        db.executemany(q, [tuple(r[c] for c in cols.split(','))
                           for r in photos.values()])
        db.execute('''
        INSERT OR REPLACE INTO albums
        SELECT COALESCE(album,'(null)'), MIN(album_path), COUNT(*),
               SUM(size_bytes), MIN(taken_ts), MAX(taken_ts),
               SUM(CASE WHEN slip_is=1 AND slip_conf>=0.7 THEN 1 ELSE 0 END)
        FROM photos GROUP BY album''')
        now = datetime.datetime.now(datetime.timezone.utc)\
            .isoformat(timespec='seconds')
        for k, v in (('built_at', now), ('built_by', host),
                     ('extract_root', extract_root),
                     ('photos', str(len(photos))),
                     ('slip_conf_threshold', str(SLIP_CONF))):
            db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (k, v))
        db.commit()
        db.execute('VACUUM')
        db.close()
        stats['photos_db_bytes'] = os.path.getsize(db_path)

        # ---- known-hashes skip-list ------------------------------------
        kh_path = os.path.join(work, 'known-hashes.txt')
        with open(kh_path, 'w') as f:
            for h8 in sorted(photos):
                f.write(f'{h8}\t{photos[h8]["size_bytes"]}\n')
        stats['known_hashes_written'] = len(photos)

        stats['finished'] = datetime.datetime.now(
            datetime.timezone.utc).isoformat(timespec='seconds')
        stats['duration_s'] = round(time.time() - t0)

        say('uploading catalog ...')
        rc(['mkdir', f'{args.store}/catalog'], check=False)
        rc(['copyto', db_path, f'{args.store}/catalog/photos.db'],
           timeout=3600)
        rc(['copyto', kh_path, f'{args.store}/catalog/known-hashes.txt'],
           timeout=600)
        stats_name = 'stats-' + datetime.datetime.now(
            datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json'
        for dest in (f'{args.store}/catalog/{stats_name}',
                     f'{args.store}/catalog/stats-latest.json'):
            r = subprocess.run([RCLONE, 'rcat', dest],
                               input=json.dumps(stats, ensure_ascii=False,
                                                indent=1),
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                stats['errors'].append(f'rcat {dest}: {r.stderr[:200]}')
        say(f'DONE {len(photos)} photos in {stats["duration_s"]}s -> '
            f'{args.store}/catalog/')
        return 0
    except Exception as e:
        stats['finished'] = datetime.datetime.now(
            datetime.timezone.utc).isoformat(timespec='seconds')
        stats['duration_s'] = round(time.time() - t0)
        stats['errors'].append(str(e)[:500])
        say(f'FAIL {e}')
        return 1
    finally:
        if args.keep:
            say(f'workdir kept: {work}')
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
