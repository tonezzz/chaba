#!/usr/bin/env python3
"""immich-slip-watch — pick up new bank/gold slips from Immich and file them.

Polls Immich POST /api/search/metadata for assets created since the last
run, downloads candidates, classifies each with the LiteLLM Gemini proxy
(same prompt family as takeout-nest tools/classify.py), and on a slip
verdict files the image into gdrive:Gold Trading Slips/{Buy,Sell} Slips/
with the date_side_status_weight_price convention, dropping a per-asset
JSON row under gdrive:takeout-nest/classified/iphone-slips/.

Each filed slip is also added to an Immich album chosen by slip kind —
"Gold Buy Slips"/"Gold Sell Slips"/"Gold Slips", "Bank Slips",
"Payment Receipts", or "Other Docs" (created on first use; ids cached
in state). Album-add failures queue in state
(album_pending) and retry next run — the Drive filing is never blocked
by album trouble.

Cost guard: only assets whose photo date is within RECENT_DAYS are
classified — during the initial whole-library sync thousands of old
photos arrive at once and must not trigger VLM calls. MAX_PER_RUN caps
each pass; unprocessed candidates are re-picked next run via last_poll.

Card: iphone-slip-ingest-immich (OPS-1786). Runs on con01 via
immich-slip-watch.timer (ssot.jobs.yml).

Env (from ~/.config/secrets/):
  immich.env          IMMICH_BASE_URL, IMMICH_API_KEY
  gemini-api-key.env  GEMINI_BASE_URL, GEMINI_API_KEY, GEMINI_MODEL?,
                      GEMINI_MODEL_FALLBACK?
"""
import base64, hashlib, json, os, re, subprocess, sys, tempfile, time
import urllib.request, urllib.error
from datetime import datetime

HOME = os.path.expanduser('~')
STATE_DIR = os.path.join(HOME, '.local/state/immich-slip-watch')
STATE_FILE = os.path.join(STATE_DIR, 'state.json')
REGISTER_DIR = 'gdrive:takeout-nest/classified/iphone-slips'
KNOWN_HASHES = 'gdrive:takeout-nest/catalog/known-hashes.txt'
GDRIVE_ROOT = 'gdrive:Gold Trading Slips'
RCLONE = os.path.join(HOME, '.local/bin/rclone')
if not os.path.exists(RCLONE):
    RCLONE = 'rclone'

RECENT_DAYS = 14          # only classify assets taken recently
MAX_PER_RUN = 100         # VLM-call cap per pass
ALBUMS = {'gold_buy': 'Gold Buy Slips', 'gold_sell': 'Gold Sell Slips',
         'gold': 'Gold Slips', 'bank': 'Bank Slips',
         'receipts': 'Payment Receipts', 'docs': 'Other Docs'}
RETRY_MAX = 50            # transient-error attempts before permanent skip
                          # (high on purpose: a 429/quota outage must not
                          # drop a slip forever)
SLIP_CONF = 0.7
IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.gif', '.bmp'}
MIME = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
        '.webp': 'image/webp', '.heic': 'image/heic', '.heif': 'image/heic',
        '.gif': 'image/gif', '.bmp': 'image/bmp'}

SLIP_PROMPT = """Look at this photo. Is it a photo of a FINANCIAL SLIP or RECEIPT
— e.g. a bank transfer slip (สลิปโอนเงิน), payment receipt, gold-shop
receipt, invoice, or transaction record?

Answer with ONLY a JSON object, no markdown:
{"is_slip": true|false, "kind": "bank_transfer|payment_receipt|gold_shop|invoice|other", "bank_or_shop": "name or null", "amount": "amount text or null", "slip_date": "date text or null", "confidence": 0.0-1.0, "reason": "one short phrase"}

If it is not a financial document, is_slip=false and kind="other"."""

EXTRACT_PROMPT = """This image is a financial slip/receipt. Extract fields and answer
with ONLY a JSON object, no markdown:
{"side": "buy|sell|other|null", "shop_or_bank": "name or null",
 "weight_bg": "gold weight in บาททอง (BG) as number or null",
 "price_usd_per_bg": "USD price per บาททอง as number or null",
 "status": "executed|pending|failed|cancelled|unknown",
 "slip_date": "YYYY-MM-DD or null", "amount": "transaction amount text or null",
 "order_id": "order/reference id or null"}
Use null for anything not visible. side=buy for สลิปซื้อทอง / buy orders,
sell for สลิปขายทอง / sell orders, else other."""


def say(msg):
    print(f'{time.strftime("%H:%M:%S")} {msg}', flush=True)


def _ts(s):
    try:
        return datetime.fromisoformat(
            str(s).replace('Z', '+00:00')).timestamp()
    except Exception:
        return 0


def load_env():
    env = dict(os.environ)
    for name in ('immich.env', 'gemini-api-key.env'):
        p = os.path.join(HOME, '.config/secrets', name)
        if os.path.exists(p):
            for ln in open(p):
                ln = ln.strip()
                if ln and not ln.startswith('#') and '=' in ln:
                    k, v = ln.split('=', 1)
                    env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def api(path, env, data=None, timeout=120, raw=False, method=None):
    url = env['IMMICH_BASE_URL'].rstrip('/') + path
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers={
        'x-api-key': env['IMMICH_API_KEY'],
        'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        payload = r.read()
    return payload if raw else json.loads(payload)


def rclone(args, timeout=600, inp=None):
    r = subprocess.run([RCLONE] + args, input=inp, capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f'rclone {args[0]}: {r.stderr.strip()[:300]}')
    return r


def vlm(image_path, prompt, env, model, timeout=120):
    ext = os.path.splitext(image_path)[1].lower()
    mime = MIME.get(ext)
    if not mime:
        return None, 'unsupported'
    with open(image_path, 'rb') as f:
        b64 = base64.b64encode(f.read()).decode()
    if len(b64) > 18_000_000:
        return None, 'too_large'
    url = env['GEMINI_BASE_URL'].rstrip('/') + '/v1/chat/completions'
    body = json.dumps({
        'model': model,
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': prompt},
            {'type': 'image_url',
             'image_url': {'url': f'data:{mime};base64,{b64}'}}]}],
        'temperature': 0.1, 'max_tokens': 500,
    }).encode()
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, headers={
            'Content-Type': 'application/json',
            'Authorization': f"Bearer {env['GEMINI_API_KEY']}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
            txt = data['choices'][0]['message']['content']
            m = re.search(r'\{.*\}', txt, re.S)
            return json.loads(m.group(0)), None
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(15 * (attempt + 1))
                continue
            return None, f'http {e.code}'
        except Exception as e:
            if attempt < 2:
                time.sleep(5)
                continue
            return None, str(e)[:200]
    return None, 'retries exhausted'


def vlm_fb(image_path, prompt, env, model, fallback, timeout=120):
    """vlm with a fallback lane: on a rate-limit/timeout error retry the
    same prompt on the fallback model before giving up this run."""
    out, err = vlm(image_path, prompt, env, model, timeout)
    if err and err not in ('unsupported', 'too_large') \
            and fallback and fallback != model:
        say(f'  {os.path.basename(image_path)}: {err} on {model} '
            f'-> fallback {fallback}')
        out, err = vlm(image_path, prompt, env, fallback, timeout)
    return out, err


def load_state():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        return {'seen': {}, 'last_poll': None}


def save_state(st):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE_FILE + '.tmp'
    json.dump(st, open(tmp, 'w'))
    os.replace(tmp, STATE_FILE)


def known_hashes():
    """sha1 hex set already archived via Takeout (content-hash dedup)."""
    try:
        out = rclone(['cat', KNOWN_HASHES], timeout=300).stdout
        return {ln.split()[0] for ln in out.splitlines() if ln.strip()}
    except Exception as e:
        say(f'WARN known-hashes load failed: {e}')
        return set()


def asset_photo_ts(a):
    """Best-effort 'when was this photo taken' as epoch seconds."""
    exif = a.get('exifInfo') or {}
    for v in (exif.get('dateTimeOriginal'), a.get('localDateTime'),
              a.get('fileCreatedAt')):
        ts = _ts(v)
        if ts:
            return ts
    return 0


def _num(v):
    try:
        return f'{float(v):g}'
    except (TypeError, ValueError):
        return None


def album_key(verdict, fields):
    """Album bucket per slip kind: gold trades split by side, bank
    transfers and payment receipts get their own albums, everything else
    lands in Other Docs."""
    kind = ((verdict or {}).get('kind') or '').lower()
    side = ((fields or {}).get('side') or '').lower()
    if kind == 'gold_shop' or side in ('buy', 'sell'):
        if side == 'buy':
            return 'gold_buy'
        if side == 'sell':
            return 'gold_sell'
        return 'gold'
    if kind == 'bank_transfer':
        return 'bank'
    if kind == 'payment_receipt':
        return 'receipts'
    return 'docs'


def ensure_albums(env, st):
    """Resolve album name -> id, creating missing albums. Cached in state."""
    ids = st.setdefault('albums', {})
    have = {a.get('albumName'): a.get('id')
            for a in api('/api/albums', env)}
    for key, name in ALBUMS.items():
        if key in ids and ids[key] in have.values():
            continue
        aid = have.get(name)
        if not aid:
            aid = api('/api/albums', env,
                      {'albumName': name}).get('id')
            say(f'created album {name!r} -> {aid}')
        ids[key] = aid
    return ids


def album_add(env, st, aid, key):
    ids = ensure_albums(env, st)
    album_id = ids.get(key)
    if not album_id:
        return False
    try:
        api(f'/api/albums/{album_id}/assets', env,
            {'ids': [aid]}, method='PUT')
        return True
    except Exception as e:
        say(f'  album add failed for {aid}: {str(e)[:120]}')
        pend = st.setdefault('album_pending', {})
        pend[aid] = {'key': key, 'n': pend.get(aid, {}).get('n', 0) + 1}
        return False


def flush_album_pending(env, st):
    pend = st.get('album_pending') or {}
    if not pend:
        return
    for aid in list(pend):
        ent = pend[aid]
        if ent.get('n', 0) > 10:
            say(f'  album pending {aid}: giving up after {ent["n"]} tries')
            del pend[aid]
            continue
        if album_add(env, st, aid, ent['key']):
            del pend[aid]
    if not pend:
        st.pop('album_pending', None)


def file_slip(img_path, orig_name, fields):
    side = (fields or {}).get('side') or 'other'
    folder = {'buy': 'Buy Slips', 'sell': 'Sell Slips'}.get(side, 'Other Slips')
    date = re.sub(r'[^0-9-]', '', str(
        (fields or {}).get('slip_date') or time.strftime('%Y-%m-%d')))[:10]
    if len(date) != 10:
        date = time.strftime('%Y-%m-%d')
    weight = _num((fields or {}).get('weight_bg')) or 'na'
    price = _num((fields or {}).get('price_usd_per_bg')) or 'na'
    status = re.sub(r'[^A-Za-z0-9_-]+', '_',
                    str((fields or {}).get('status') or 'unknown'))
    base = re.sub(r'[^A-Za-z0-9._-]+', '_', orig_name or 'slip')
    name = f'{date}_{side}_{status}_{weight}BG_{price}USD_{base}'
    dest = f'{GDRIVE_ROOT}/{folder}/{name}'
    rclone(['copyto', img_path, dest], timeout=600)
    return dest, folder


def main():
    env = load_env()
    for k in ('IMMICH_BASE_URL', 'IMMICH_API_KEY',
              'GEMINI_BASE_URL', 'GEMINI_API_KEY'):
        if not env.get(k):
            say(f'FATAL: {k} not set')
            return 1
    model = env.get('GEMINI_MODEL') or 'gemini-3.5-flash-lite'
    # Fallback lane is opt-in: every Gemini alias on the gateway shares the
    # same quota/spend cap, so a same-gateway default adds nothing. Set
    # GEMINI_MODEL_FALLBACK when a genuinely separate vision lane exists.
    model_fb = env.get('GEMINI_MODEL_FALLBACK') or ''

    st = load_state()
    seen = st.setdefault('seen', {})
    try:
        flush_album_pending(env, st)
    except Exception as e:
        say(f'WARN album pending flush failed: {e}')
    now = time.time()
    if st.get('baseline_ts') is None:
        # First run: do not classify the historical backlog — only
        # assets uploaded from now on. EXIF-recency filter still applies.
        st['baseline_ts'] = now
        say(f'baseline set: {time.strftime("%F %T", time.localtime(now))}')
    baseline = st['baseline_ts']

    created_after = st.get('last_poll') or \
        time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now - 86400))

    cutoff = now - RECENT_DAYS * 86400
    page, candidates = 1, []
    oldest_unprocessed = None
    while True:
        res = api('/api/search/metadata', env, {
            'createdAfter': created_after,
            'type': 'IMAGE', 'withExif': True,
            'page': page, 'size': 500}, timeout=120)
        assets = res.get('assets') or {}
        items = assets.get('items') or []
        for a in items:
            aid = a.get('id')
            if not aid or aid in seen:
                continue
            if _ts(a.get('createdAt')) and _ts(a.get('createdAt')) < baseline:
                seen[aid] = {'skip': 'pre_baseline'}
                continue
            taken = asset_photo_ts(a)
            if taken and taken < cutoff:
                seen[aid] = {'skip': 'old_photo'}
                continue
            candidates.append(a)
        if len(items) < 500 or page > 20 or len(candidates) > MAX_PER_RUN * 3:
            break
        page += 1

    say(f'poll createdAfter={created_after} candidates={len(candidates)}')

    hashes = known_hashes() if candidates else set()
    run_hashes = set()  # same-run sha1 dedupe — `hashes` is a snapshot
    filed = st.setdefault('filed_hashes', {})  # sha1 -> asset_id, persisted
    processed = 0
    for a in candidates:
        if processed >= MAX_PER_RUN:
            # leave last_poll at this asset's createdAt so next run resumes here
            ts = _ts(a.get('createdAt'))
            if ts and (oldest_unprocessed is None or ts < oldest_unprocessed):
                oldest_unprocessed = ts
            continue
        aid = a['id']
        processed += 1
        orig = a.get('originalFileName') or f'{aid}.jpg'
        ext = os.path.splitext(orig)[1].lower()
        if ext not in IMG_EXT:
            seen[aid] = {'skip': 'ext'}
            continue

        def _retry_or_skip(err):
            """Transient errors must not permanently skip a slip: leave the
            asset out of `seen` (so it is re-picked) and rewind last_poll to
            its createdAt. Give up after RETRY_MAX attempts."""
            rc = st.setdefault('retry', {}).get(aid, 0) + 1
            st['retry'][aid] = rc
            if rc >= RETRY_MAX:
                seen[aid] = {'skip': f'{err} x{rc}'}
                say(f'  {orig}: {err} — giving up after {rc} tries')
                return
            ts = _ts(a.get('createdAt'))
            nonlocal oldest_unprocessed
            if ts and (oldest_unprocessed is None or ts < oldest_unprocessed):
                oldest_unprocessed = ts
            say(f'  {orig}: {err} — retry next run ({rc}/{RETRY_MAX})')

        try:
            blob = api(f'/api/assets/{aid}/original', env, timeout=300,
                       raw=True)
        except Exception as e:
            say(f'  {aid}: download failed {str(e)[:120]}')
            _retry_or_skip('download_err')
            continue
        sha1 = hashlib.sha1(blob).hexdigest()
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(blob)
            tmp = tf.name
        try:
            verdict, err = vlm_fb(tmp, SLIP_PROMPT, env, model, model_fb)
            if err:
                _retry_or_skip(f'classify_err:{err}')
                continue
            if not verdict.get('is_slip') or \
                    float(verdict.get('confidence') or 0) < SLIP_CONF:
                seen[aid] = {'skip': 'not_slip',
                             'kind': verdict.get('kind')}
                continue
            fields, ferr = vlm_fb(tmp, EXTRACT_PROMPT, env, model, model_fb)
            if ferr:
                fields = {}
            if sha1 in hashes or sha1 in run_hashes or sha1 in filed:
                dest, folder = '(already in takeout-nest)', 'dup'
            else:
                dest, folder = file_slip(tmp, orig, fields)
                run_hashes.add(sha1)
                filed[sha1] = aid
            row = {
                'at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                'asset_id': aid, 'file': orig, 'sha1': sha1,
                'gdrive_path': dest, 'folder': folder,
                'verdict': verdict, 'fields': fields,
                'taken': (a.get('exifInfo') or {}).get('dateTimeOriginal'),
            }
            if folder != 'dup':
                rclone(['rcat', f'{REGISTER_DIR}/{aid}.json'],
                       inp=json.dumps(row, ensure_ascii=False) + '\n',
                       timeout=120)
                album_add(env, st, aid, album_key(verdict, fields))
            say(f'  SLIP {orig} -> {dest}')
            seen[aid] = {'slip': True, 'dest': dest}
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    if oldest_unprocessed:
        st['last_poll'] = time.strftime(
            '%Y-%m-%dT%H:%M:%SZ', time.gmtime(oldest_unprocessed - 1))
    else:
        st['last_poll'] = time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                        time.gmtime(now))
    save_state(st)
    say(f'done: processed={processed} candidates={len(candidates)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
