#!/usr/bin/env python3
"""slip-classify — classify extracted Takeout photos for bank/payment
slips via the LiteLLM Gemini proxy.

Per album dir under gdrive:takeout-nest/extracted/photos/:
  1. rclone-copy the album to scratch
  2. each image -> chat.completions (base64) -> strict JSON verdict
  3. upload classified/index/<album>.jsonl + hits copies to
     classified/hits/<album>/ + manifest ledger

Usage: classify.py --dir "Google Photos/_Tony transfers"
       [--store gdrive:takeout-nest] [--limit N] [--hit-conf 0.7]
Exit 0 on success; nonzero -> pack 'failed'.

Canonical home: repo tools/classify.py — the pack fleet fetches the
copy at gdrive:takeout-nest/tools/classify.py (keep them in sync).
"""
import argparse, base64, ctypes, json, os, re, shutil, signal, subprocess
import sys, tempfile, time, urllib.request, urllib.error


def _sigterm(signum, frame):
    # Convert SIGTERM/SIGINT into SystemExit so the try/finally around
    # the album workdir still runs shutil.rmtree — without this, pack
    # timeouts (SIGTERM) leak the full ~13G extraction per album
    # (OPS-1905 / nest-classify-scratch-leak, 2026-12-06).
    raise SystemExit(128 + signum)


signal.signal(signal.SIGTERM, _sigterm)
signal.signal(signal.SIGINT, _sigterm)

# Orphan watchdog (OPS-2077 / nest-worker-pack-timeout-leaks-classify):
# a pack timeout used to kill only the `sh -c` wrapper — this process was
# reparented to systemd --user and kept spending vision-API calls against
# a deleted workdir for up to 27h. Two nets: PR_SET_PDEATHSIG (kernel
# SIGTERM the instant the parent dies — covers the blocking rclone /
# urlopen phases where no Python check runs) and a ppid check in the work
# loop (covers everything else, incl. non-Linux where prctl is absent).
# _sigterm above turns the TERM into SystemExit so the finally still
# rmtrees the per-run scratch.
_ORIG_PPID = os.getppid()
try:
    ctypes.CDLL('libc.so.6', use_errno=True).prctl(
        1, signal.SIGTERM, 0, 0, 0)          # PR_SET_PDEATHSIG
except Exception:
    pass                                   # ppid check still applies

IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.gif', '.bmp'}
MIME = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
        '.webp': 'image/webp', '.heic': 'image/heic', '.heif': 'image/heif',
        '.gif': 'image/gif', '.bmp': 'image/bmp'}

PROMPT = """Look at this photo. Is it a photo of a FINANCIAL SLIP or RECEIPT
— e.g. a bank transfer slip (สลิปโอนเงิน), payment receipt, gold-shop
receipt, invoice, or transaction record?

Answer with ONLY a JSON object, no markdown:
{"is_slip": true|false, "kind": "bank_transfer|payment_receipt|gold_shop|invoice|other", "bank_or_shop": "name or null", "amount": "amount text or null", "slip_date": "date text or null", "confidence": 0.0-1.0, "reason": "one short phrase"}

If it is not a financial document, is_slip=false and kind="other"."""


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


def rc_stream(args, timeout=7200):
    """rclone with inherited stdout/stderr — --stats lines reach the
    journal instead of being captured and dropped. Used for the big
    album copy so a multi-hour download shows progress (OPS-2077: 3.5h
    of silence made stall-vs-slow undiagnosable). Any exception (incl.
    the orphan SystemExit) kills the rclone child — no grandchild leak."""
    p = subprocess.Popen([RCLONE] + args)
    try:
        rc = p.wait(timeout=timeout)
    except BaseException:
        p.kill()
        p.wait()
        raise
    if rc != 0:
        raise RuntimeError(f'rclone {args[0]} rc={rc}')
    return rc


def rcat(path, text):
    r = subprocess.run([RCLONE, 'rcat', path], input=text,
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f'rcat {path}: {r.stderr.strip()[:300]}')


def load_env():
    env = dict(os.environ)
    for p in (os.path.expanduser('~/.config/secrets/gemini-api-key.env'),):
        if os.path.exists(p):
            for ln in open(p):
                ln = ln.strip()
                if ln and not ln.startswith('#') and '=' in ln:
                    k, v = ln.split('=', 1)
                    env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def classify_image(path, env, model, timeout=120):
    ext = os.path.splitext(path)[1].lower()
    mime = MIME.get(ext)
    if not mime:
        return None, 'unsupported'
    with open(path, 'rb') as f:
        b64 = base64.b64encode(f.read()).decode()
    if len(b64) > 18_000_000:           # ~13.5MB raw — keep request sane
        return None, 'too_large'
    url = env['GEMINI_BASE_URL'].rstrip('/') + '/v1/chat/completions'
    body = json.dumps({
        'model': model,
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': PROMPT},
            {'type': 'image_url',
             'image_url': {'url': f'data:{mime};base64,{b64}'}}]}],
        'temperature': 0.1,
        'max_tokens': 400,
    }).encode()
    for attempt in range(3):
        req = urllib.request.Request(
            url, data=body,
            headers={'Content-Type': 'application/json',
                     'Authorization': f"Bearer {env['GEMINI_API_KEY']}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
            txt = data['choices'][0]['message']['content']
            m = re.search(r'\{.*\}', txt, re.S)
            return json.loads(m.group(0)), None
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                say(f'  {os.path.basename(path)}: HTTP 429 — '
                    f'retry {attempt + 2}/3 in {15 * (attempt + 1)}s')
                time.sleep(15 * (attempt + 1))
                continue
            return None, f'http {e.code}: {e.read()[:200]!r}'
        except Exception as e:
            if attempt < 2:
                say(f'  {os.path.basename(path)}: {str(e)[:120]} — '
                    f'retry {attempt + 2}/3 in 5s')
                time.sleep(5)
                continue
            return None, str(e)[:200]
    return None, 'retries exhausted'


def album_slug(d):
    s = re.sub(r'[^A-Za-z0-9._-]+', '_', d).strip('_')
    return s or 'root'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True,
                    help='album dir relative to extracted/photos/')
    ap.add_argument('--slug', default='',
                    help='override manifest/index slug (default: '
                         'album_slug(--dir)); stage-packs uses this to '
                         'disambiguate slug collisions')
    ap.add_argument('--store', default='gdrive:takeout-nest')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--hit-conf', type=float, default=0.7)
    ap.add_argument('--workdir', default='')
    args = ap.parse_args()

    env = load_env()
    for k in ('GEMINI_API_KEY', 'GEMINI_BASE_URL'):
        if not env.get(k):
            say(f'FATAL: {k} not set')
            return 1
    model = env.get('GEMINI_MODEL') or 'gemini-3.5-flash-lite'

    slug = args.slug or album_slug(args.dir)
    t0 = time.time()
    if args.workdir:
        os.makedirs(args.workdir, exist_ok=True)
        work = tempfile.mkdtemp(prefix='cls-', dir=args.workdir)
    else:
        work = tempfile.mkdtemp(prefix='slip-cls-')
    local = os.path.join(work, 'album')

    stats = {'dir': args.dir, 'worker': os.uname().nodename,
             'model': model,
             'started': datetime_now(),
             'files': 0, 'images': 0, 'classified': 0, 'hits': 0,
             'skipped_ext': 0, 'skipped_large': 0, 'errors': 0,
             'error_samples': []}

    try:
        say(f'{args.dir}: downloading album')
        rc_stream(['copy', f'{args.store}/extracted/photos/{args.dir}',
                   local, '--stats-one-line', '--stats', '30s'],
                  timeout=7200)
        allfiles = []
        for root, _dirs, files in os.walk(local):
            for fn in files:
                allfiles.append(os.path.join(root, fn))
        allfiles.sort()
        if args.limit:
            allfiles = allfiles[:args.limit]
        stats['files'] = len(allfiles)
        say(f'{args.dir}: {len(allfiles)} files')

        # incremental: carry over verdicts for files already classified
        # in a previous run (same album dir, same rel paths)
        prior = {}
        pr = rc(['cat', f'{args.store}/classified/index/{slug}.jsonl'],
                check=False, timeout=120)
        if pr.returncode == 0 and pr.stdout.strip():
            for ln in pr.stdout.splitlines():
                try:
                    r = json.loads(ln)
                    if r.get('p'):
                        prior[r['p']] = r
                except Exception:
                    pass
        stats['prior_classified'] = len(prior)
        if prior:
            say(f'{args.dir}: {len(prior)} already classified — incremental')

        rows = list(prior.values())
        todo = [fp for fp in allfiles
                if os.path.relpath(fp, local).replace(os.sep, '/')
                not in prior]
        stats['todo'] = len(todo)
        last_hb = time.time()
        for i, fp in enumerate(todo):
            if os.getppid() != _ORIG_PPID:
                say(f'{args.dir}: ORPHANED (ppid {_ORIG_PPID} -> '
                    f'{os.getppid()}) — exiting')
                return 3
            rel = os.path.relpath(fp, local)
            ext = os.path.splitext(fp)[1].lower()
            if ext not in IMG_EXT:
                stats['skipped_ext'] += 1
            else:
                stats['images'] += 1
                verdict, err = classify_image(fp, env, model)
                if verdict is None:
                    stats['errors'] += 1
                    if len(stats['error_samples']) < 10:
                        stats['error_samples'].append(f'{rel}: {err}')
                else:
                    stats['classified'] += 1
                    conf = float(verdict.get('confidence') or 0)
                    is_hit = (bool(verdict.get('is_slip'))
                              and conf >= args.hit_conf)
                    if is_hit:
                        stats['hits'] += 1
                        # copy hit into staging hits tree
                        hdir = os.path.join(work, 'hits',
                                            os.path.dirname(rel))
                        os.makedirs(hdir, exist_ok=True)
                        shutil.copy2(fp, os.path.join(
                            hdir, os.path.basename(rel)))
                    rows.append({'p': rel.replace(os.sep, '/'),
                                 's': bool(verdict.get('is_slip')),
                                 'k': verdict.get('kind'),
                                 'b': verdict.get('bank_or_shop'),
                                 'a': verdict.get('amount'),
                                 'd': verdict.get('slip_date'),
                                 'c': conf,
                                 'r': (verdict.get('reason') or '')[:120]})
            now = time.time()
            # heartbeat every 50 files OR every 2min — whichever first —
            # so a multi-hour album never goes silent (OPS-2077)
            if (i + 1) % 50 == 0 or now - last_hb >= 120:
                last_hb = now
                el = int(now - t0)
                rate = stats['images'] / el if el else 0.0
                say(f'{args.dir}: {i + 1}/{len(todo)} files '
                    f'({stats["images"]} img {stats["classified"]} ok '
                    f'{stats["hits"]} hits {stats["errors"]} err '
                    f'{rate:.2f} img/s {el}s elapsed)')

        # upload index shard
        ipath = os.path.join(work, f'{slug}.jsonl')
        with open(ipath, 'w') as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        rc(['copyto', ipath,
            f'{args.store}/classified/index/{slug}.jsonl'], timeout=600)
        if stats['hits']:
            rc_stream(['copy', os.path.join(work, 'hits'),
                       f'{args.store}/classified/hits/{slug}'],
                      timeout=3600)

        stats['finished'] = datetime_now()
        stats['duration_s'] = round(time.time() - t0)
        rcat(f'{args.store}/manifest/{slug}-classify.json',
             json.dumps(stats, ensure_ascii=False, indent=1))
        say(f'{args.dir}: DONE {stats["classified"]} classified, '
            f'{stats["hits"]} hits, {stats["duration_s"]}s')
        return 0
    except Exception as e:
        stats['finished'] = datetime_now()
        stats['duration_s'] = round(time.time() - t0)
        stats['errors'] += 1
        stats['error_samples'].append(str(e)[:300])
        try:
            rcat(f'{args.store}/manifest/{slug}-classify.json',
                 json.dumps(stats, ensure_ascii=False, indent=1))
        except Exception:
            pass
        say(f'{args.dir}: FAIL {e}')
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


def datetime_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc)\
        .isoformat(timespec='seconds')


if __name__ == '__main__':
    sys.exit(main())
