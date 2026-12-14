#!/usr/bin/env python3
"""takeout-extract — process one Google Takeout Photos zip for the
takeout-nest pack fleet. Two modes:

  --mode index : download zip, parse every photo sidecar
                 (*.supplemental-metadata.json + album metadata.json)
                 -> upload index shard rows-<zip>.jsonl
  --mode media : merge the store's index/ shards into a global
                 member->taken map, download zip again, extract media
                 with taken >= cutoff into extracted/photos/<album-path>/

Both modes finish with manifest/<zip>-<mode>.json (cleanup ledger)
and exit nonzero on failure -> pack 'failed' marker.

Takeout splits sidecars and media across zips, so media mode must run
after ALL index packs are done (enforced by the barrier pack's
`requires`).

--skip-known (media mode): Google Takeout exports are FULL snapshots —
every re-export re-contains every photo. This flag loads the dedup
skip-list (catalog/known-hashes.txt on the store, built by
tools/catalog-build.py from the extracted tree) and skips media whose
content hash is already extracted. Skipped files still count in the
manifest stats (media_skipped_known) so coverage stays auditable.

Canonical home: repo tools/extract.py — the pack fleet fetches the
copy at gdrive:takeout-nest/tools/extract.py (keep them in sync).

Usage: extract.py --zip NAME --mode index|media
       [--src gdrive:Takeout] [--store gdrive:takeout-nest]
       [--cutoff 2025-01-01] [--index-dir DIR]
       [--skip-known] [--known-hashes PATH]
"""
import argparse, datetime, hashlib, json, os, shutil, subprocess
import sys, tempfile, time, zipfile

ICT = datetime.timezone(datetime.timedelta(hours=7))
SIDECAR_SUFFIX = '.supplemental-metadata.json'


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


def rcat(path, text):
    r = subprocess.run([RCLONE, 'rcat', path], input=text,
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f'rcat {path}: {r.stderr.strip()[:300]}')


def ts_of(j, *keys):
    for key in keys:
        ts = (j.get(key) or {}).get('timestamp') if isinstance(j.get(key), dict) else None
        if ts:
            try:
                return int(ts)
            except (TypeError, ValueError):
                pass
    return None


def sidecar_media(name):
    """Member path of the media a sidecar describes, or None."""
    low = name.lower()
    if low.endswith(SIDECAR_SUFFIX):
        return name[:-len(SIDECAR_SUFFIX)]
    if low.endswith('.json') and not low.endswith('metadata.json'):
        return name[:-5]
    return None


def is_album_meta(name):
    low = name.lower()
    return low.endswith('metadata.json') and not low.endswith(SIDECAR_SUFFIX)


def media_relpath(name):
    """Path under 'Google Photos/' for output layout, sanitized."""
    p = name
    for pre in ('Takeout/', 'Google Photos/', 'Google Photos'):
        if p.startswith(pre):
            p = p[len(pre):]
            break
    parts = [s for s in p.split('/')[:-1] if s not in ('', '.', '..')]
    return '/'.join(parts)


def load_index_map(index_dir):
    """Merge all rows-*.jsonl shards -> {media member path: taken ts}."""
    taken = {}
    rows = 0
    for fn in sorted(os.listdir(index_dir)):
        if not fn.endswith('.jsonl'):
            continue
        with open(os.path.join(index_dir, fn)) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rows += 1
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get('k') == 'photo' and r.get('t') and r.get('m'):
                    taken[r['m']] = int(r['t'])
    return taken, rows


def load_known_hashes(spec, store, work):
    """Load the dedup skip-list -> (hash8 set, {hash8: {sizes}}|None).

    spec: local path, or an rclone path ('remote:dir/file') fetched into
    the workdir first. File format: one entry per line — either a bare
    8-hex content hash, or 'hash8<TAB>size_bytes' (both accepted, mixed
    ok). A hash with size entries only skips files of a listed size;
    a bare hash skips any size. Returns (set(), None) when unavailable —
    callers treat that as 'dedup off', never fatal."""
    hashes, sizes = set(), {}
    path = spec or f'{store}/catalog/known-hashes.txt'
    src = path
    if ':' in path and not os.path.exists(path):
        dst = os.path.join(work, 'known-hashes.txt')
        try:
            rc(['copyto', path, dst], timeout=600)
            path = dst
        except Exception as e:
            say(f'known-hashes fetch {src}: {str(e)[:200]} — dedup off')
            return hashes, None
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                parts = line.split('\t')
                h8 = parts[0].strip().lower()
                if len(h8) != 8:
                    continue
                hashes.add(h8)
                if len(parts) > 1:
                    try:
                        sizes.setdefault(h8, set()).add(
                            int(parts[1].strip()))
                    except ValueError:
                        pass
    except OSError as e:
        say(f'known-hashes {src}: {str(e)[:200]} — dedup off')
        return set(), None
    return hashes, (sizes or None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--zip', required=True)
    ap.add_argument('--mode', required=True, choices=['index', 'media'])
    ap.add_argument('--src', default='gdrive:Takeout')
    ap.add_argument('--store', default='gdrive:takeout-nest')
    ap.add_argument('--cutoff', default='2025-01-01')
    ap.add_argument('--index-dir', default='')
    ap.add_argument('--skip-known', action='store_true',
                    help='media mode: skip media whose content hash is '
                         'already in the catalog skip-list (Takeout '
                         're-exports are full snapshots)')
    ap.add_argument('--known-hashes', default='',
                    help='skip-list path — local file or rclone path '
                         '(default <store>/catalog/known-hashes.txt)')
    ap.add_argument('--workdir', default='',
                    help='scratch root — packs pass $PACK_DIR/scratch so '
                         'the ~2GB zip lands on real disk, not tmpfs')
    args = ap.parse_args()

    cutoff = int(datetime.datetime.fromisoformat(args.cutoff)
                 .replace(tzinfo=datetime.timezone.utc).timestamp())
    host = os.uname().nodename
    t0 = time.time()
    if args.workdir:
        os.makedirs(args.workdir, exist_ok=True)
        work = tempfile.mkdtemp(prefix='x-', dir=args.workdir)
    else:
        # Default scratch off tmpfs — a Takeout zip is ~2GB and /tmp is a
        # small tmpfs on some hosts (OPS-2344). ~/var/tmp is disk-backed.
        default_work = os.path.expanduser('~/var/tmp')
        os.makedirs(default_work, exist_ok=True)
        work = tempfile.mkdtemp(prefix='takeout-x-', dir=default_work)
    zin = os.path.join(work, 'in.zip')
    out = os.path.join(work, 'out')
    os.makedirs(os.path.join(out, 'photos'), exist_ok=True)

    stats = {'zip': args.zip, 'mode': args.mode, 'worker': host,
             'started': datetime.datetime.now(datetime.timezone.utc)
             .isoformat(timespec='seconds'),
             'entries_total': 0, 'index_rows': 0,
             'media_matched': 0, 'media_extracted': 0,
             'media_skipped_known': 0, 'skipped_known_members': [],
             'media_undated': 0, 'media_pre_cutoff': 0,
             'bytes_extracted': 0, 'errors': []}

    known_hashes, known_sizes = set(), None
    if args.skip_known:
        if args.mode != 'media':
            say('--skip-known ignored in index mode')
        else:
            known_hashes, known_sizes = load_known_hashes(
                args.known_hashes, args.store, work)
            stats['known_hashes_loaded'] = len(known_hashes)
            stats['known_sizes_loaded'] = len(known_sizes or ())
            say(f'{args.zip}: known-hash skip-list '
                f'{len(known_hashes)} entries'
                + ('' if known_hashes else ' — dedup OFF'))

    try:
        if args.mode == 'media':
            taken, irows = load_index_map(args.index_dir)
            stats['index_shards_rows'] = irows
            stats['index_map_entries'] = len(taken)
            say(f'{args.zip}: index map {len(taken)} entries '
                f'from {irows} rows')

        say(f'{args.zip}: downloading from {args.src}')
        rc(['copyto', f'{args.src}/{args.zip}', zin], timeout=7200)

        zf = zipfile.ZipFile(zin)
        infos = [i for i in zf.infolist() if not i.is_dir()]
        stats['entries_total'] = len(infos)

        if args.mode == 'index':
            ipath = os.path.join(work, f'rows-{args.zip}.jsonl')
            with open(ipath, 'w') as idx:
                for info in infos:
                    name = info.filename
                    low = name.lower()
                    if not low.endswith('.json'):
                        continue
                    media = sidecar_media(name)
                    try:
                        j = json.loads(
                            zf.read(info).decode('utf-8', 'replace'))
                    except Exception as e:
                        stats['errors'].append(
                            f'json parse {name}: {str(e)[:120]}')
                        continue
                    if media is not None:
                        ts = ts_of(j, 'photoTakenTime', 'creationTime')
                        geo = j.get('geoData') or {}
                        row = {'z': args.zip, 'k': 'photo', 'm': media,
                               'n': j.get('title') or
                               os.path.basename(media),
                               't': ts,
                               'lat': geo.get('latitude'),
                               'lon': geo.get('longitude')}
                    elif is_album_meta(name):
                        ts = ts_of(j, 'date')
                        row = {'z': args.zip, 'k': 'album',
                               'm': media_relpath(name),
                               'n': j.get('title') or '',
                               't': ts}
                    else:
                        row = {'z': args.zip, 'k': 'other',
                               'm': name, 'n': j.get('title') or '',
                               't': ts_of(j, 'date', 'creationTime')}
                    idx.write(json.dumps(row, ensure_ascii=False) + '\n')
                    stats['index_rows'] += 1
            say(f'{args.zip}: index {stats["index_rows"]} rows')
            rc(['copyto', ipath,
                f'{args.store}/index/rows-{args.zip}.jsonl'], timeout=600)
        else:
            for info in infos:
                name = info.filename
                low = name.lower()
                if low.endswith('.json') or os.path.basename(name).startswith('.'):
                    continue
                ts = taken.get(name)
                if ts is None:
                    stats['media_undated'] += 1
                    continue
                stats['media_matched'] += 1
                if ts < cutoff:
                    stats['media_pre_cutoff'] += 1
                    continue
                dt = datetime.datetime.fromtimestamp(ts, ICT)
                rel = media_relpath(name)
                ddir = os.path.join(out, 'photos', rel) if rel else \
                    os.path.join(out, 'photos')
                os.makedirs(ddir, exist_ok=True)
                base = os.path.basename(name)
                ext = os.path.splitext(base)[1]
                stem = os.path.splitext(base)[0]
                tmpf = os.path.join(ddir, f'{stem}.part')
                h = hashlib.sha1()
                with zf.open(info) as src, open(tmpf, 'wb') as dst:
                    while True:
                        chunk = src.read(1 << 20)
                        if not chunk:
                            break
                        h.update(chunk)
                        dst.write(chunk)
                h8 = h.hexdigest()[:8]
                fsize = os.path.getsize(tmpf)
                if (known_hashes and h8 in known_hashes
                        and (known_sizes is None
                             or h8 not in known_sizes
                             or fsize in known_sizes[h8])):
                    stats['media_skipped_known'] += 1
                    if len(stats['skipped_known_members']) < 200:
                        stats['skipped_known_members'].append(name)
                    os.remove(tmpf)
                    continue
                final = os.path.join(ddir, f'{stem}-{h8}{ext}')
                os.replace(tmpf, final)
                stats['media_extracted'] += 1
                stats['bytes_extracted'] += fsize
            zf.close()
            say(f'{args.zip}: extracted {stats["media_extracted"]} media '
                f'({stats["bytes_extracted"]/1e9:.2f} GB), '
                f'{stats["media_skipped_known"]} known-skipped, '
                f'{stats["media_pre_cutoff"]} pre-cutoff, '
                f'{stats["media_undated"]} undated')
            if stats['media_extracted']:
                rc(['copy', os.path.join(out, 'photos'),
                    f'{args.store}/extracted/photos',
                    '--transfers', '16', '--checkers', '16',
                    '--stats-one-line', '--stats', '60s'], timeout=21600)

        stats['finished'] = datetime.datetime.now(
            datetime.timezone.utc).isoformat(timespec='seconds')
        stats['duration_s'] = round(time.time() - t0)
        rcat(f'{args.store}/manifest/{args.zip}-{args.mode}.json',
             json.dumps(stats, ensure_ascii=False, indent=1))
        say(f'{args.zip}: DONE {args.mode} {stats["duration_s"]}s')
        return 0
    except Exception as e:
        stats['finished'] = datetime.datetime.now(
            datetime.timezone.utc).isoformat(timespec='seconds')
        stats['duration_s'] = round(time.time() - t0)
        stats['errors'].append(str(e)[:500])
        try:
            rcat(f'{args.store}/manifest/{args.zip}-{args.mode}.json',
                 json.dumps(stats, ensure_ascii=False, indent=1))
        except Exception:
            pass
        say(f'{args.zip}: FAIL {args.mode} {e}')
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
