#!/usr/bin/env python3
"""bundle-build — pack an extracted album dir into ~1.5GB streamable
zip shards on the store.

Layout written:
  <store>/bundles/photos/<album>/<album>-001.zip ...
    each zip's first entry is _index.jsonl ({p,b} per member)
  <store>/manifest/<slug>-bundle.json   (shard ledger + totals)

Store-method zips (media doesn't compress) -> fast, sequential-read
friendly, still random-accessible via central directory + range reqs.

Usage: bundle-build.py --dir "Google Photos/<Album>"
       [--store gdrive:takeout-nest] [--shard-mb 1536] [--workdir DIR]

Canonical home: repo tools/bundle-build.py — the pack fleet fetches the
copy at gdrive:takeout-nest/tools/bundle-build.py (keep them in sync).
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
import time, zipfile, hashlib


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


def album_slug(d):
    import re
    return re.sub(r'[^A-Za-z0-9._-]+', '_', d).strip('_') or 'root'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--slug', default='',
                    help='override manifest slug (default: '
                         'album_slug(--dir)); stage-packs uses this to '
                         'disambiguate slug collisions')
    ap.add_argument('--store', default='gdrive:takeout-nest')
    ap.add_argument('--shard-mb', type=int, default=1536)
    ap.add_argument('--workdir', default='')
    args = ap.parse_args()

    slug = args.slug or album_slug(args.dir)
    album = args.dir.rstrip('/').split('/')[-1]
    t0 = time.time()
    if args.workdir:
        os.makedirs(args.workdir, exist_ok=True)
        work = tempfile.mkdtemp(prefix='bnd-', dir=args.workdir)
    else:
        work = tempfile.mkdtemp(prefix='bundle-')
    local = os.path.join(work, 'album')

    stats = {'dir': args.dir, 'worker': os.uname().nodename,
             'started': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
             'files': 0, 'bytes': 0, 'shards': [], 'errors': []}

    try:
        say(f'{args.dir}: downloading album')
        rc(['copy', f'{args.store}/extracted/photos/{args.dir}', local,
            '--stats-one-line', '--stats', '60s'], timeout=14400)
        files = []
        for root, _d, fns in os.walk(local):
            for fn in sorted(fns):
                fp = os.path.join(root, fn)
                files.append((os.path.relpath(fp, local)
                              .replace(os.sep, '/'), fp,
                              os.path.getsize(fp)))
        stats['files'] = len(files)
        stats['bytes'] = sum(s for _, _, s in files)
        say(f'{args.dir}: {len(files)} files, '
            f'{stats["bytes"]/1e9:.2f} GB')

        cap = args.shard_mb * 1024 * 1024
        shard_files, shard_bytes, shard_idx = [], 0, []
        shard_no = 0

        def flush():
            nonlocal shard_files, shard_bytes, shard_idx, shard_no
            if not shard_files:
                return
            shard_no += 1
            name = f'{album}-{shard_no:03d}.zip'
            zpath = os.path.join(work, name)
            with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_STORED,
                                 allowZip64=True) as z:
                z.writestr('_index.jsonl',
                           ''.join(json.dumps(r, ensure_ascii=False) + '\n'
                                   for r in shard_idx))
                for rel, fp, sz in shard_files:
                    z.write(fp, rel)
            dest = (f'{args.store}/bundles/photos/'
                    f'{args.dir.rstrip("/").split("/")[-1]}/{name}')
            rc(['copyto', zpath, dest], timeout=14400)
            h = hashlib.sha256()
            with open(zpath, 'rb') as f:
                for chunk in iter(lambda: f.read(1 << 22), b''):
                    h.update(chunk)
            stats['shards'].append(
                {'name': name, 'files': len(shard_files),
                 'bytes': os.path.getsize(zpath), 'sha256': h.hexdigest()})
            say(f'{args.dir}: shard {name} '
                f'({len(shard_files)} files, '
                f'{os.path.getsize(zpath)/1e9:.2f} GB)')
            shard_files, shard_bytes, shard_idx = [], 0, []
            os.remove(zpath)

        for rel, fp, sz in files:
            if shard_bytes + sz > cap and shard_files:
                flush()
            shard_files.append((rel, fp, sz))
            shard_idx.append({'p': rel, 'b': sz})
            shard_bytes += sz
        flush()

        stats['shard_count'] = len(stats['shards'])
        stats['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        stats['duration_s'] = round(time.time() - t0)
        rcat(f'{args.store}/manifest/{slug}-bundle.json',
             json.dumps(stats, ensure_ascii=False, indent=1))
        say(f'{args.dir}: DONE {stats["shard_count"]} shards, '
            f'{stats["duration_s"]}s')
        return 0
    except Exception as e:
        stats['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        stats['duration_s'] = round(time.time() - t0)
        stats['errors'].append(str(e)[:500])
        try:
            rcat(f'{args.store}/manifest/{slug}-bundle.json',
                 json.dumps(stats, ensure_ascii=False, indent=1))
        except Exception:
            pass
        say(f'{args.dir}: FAIL {e}')
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
