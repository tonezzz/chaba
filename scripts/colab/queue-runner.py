#!/usr/bin/env python3
# colab-batch-queue runner — DAEMON version.
# Lives on Drive at ada-nest/queue/runner.py; launched detached by
# queue-launcher-cell.py so the notebook kernel stays free for diagnostics
# (nvidia-smi, df, py-spy) while the queue runs.
#
# Manifest: ada-nest/queue/JOBS.py — JOBS=[{name, scope, prep, run, artifacts}].
# prep = shell (CPU-bound fetch/install/extract); run = python source exec'd
# in a shared namespace. Resumable: queue/done/<name>.done markers mean
# restart this runner after any crash/recycle.
#
# scope (default 'work'):
#   'work' — real output; done marker is GLOBAL (queue/done/), survives
#            runtime recycling. This is what resumability is for.
#   'env'  — prepares THIS runtime only (pip install, asset extract, cache
#            restore). Marker lives under queue/env-done/<boot_id>/ so a
#            fresh VM always re-runs it — a pip install can't outlive its VM.
# artifacts: glob patterns relative to ada-nest/ root. Before a job is marked
#   done, every pattern must match ≥1 non-empty file on Drive. Catches
#   "run returned but wrote nothing" — marker content records matched sizes
#   so the fleet watchdog can spot-check server-side.
#
# PACKS (nest-pack v2): ada-nest/packs/<name>/ is a self-contained job
# bundle — pack.yml {name, needs:{gpu_gb,disk_gb,egress_only_ok}, prep, run,
# artifacts, scope, timeout_s, requires} plus optional inputs/. Packs run
# AFTER the JOBS manifest, are claimed optimistically (packs/<name>/claim/
# <worker>), and mark done at packs/<name>/done — so ANY worker on ANY
# store can pick them up. needs is a capability floor: this worker
# advertises gpu via nvidia-smi, disk via statvfs, egress_only_ok=True
# always. requires: [pack-names] is a CLAIM GATE (2026-10-27,
# kk-video-preflight-stage): dependents can't claim until each required
# pack's done marker exists, and a *-preflight requirement must also show
# a readable preflight.json verdict pass|warn. Discovered packs are
# emitted requires-first so a CPU preflight lands before its GPU
# dependents inside one launch — stage the whole release before launch;
# mid-run uploads were never picked up anyway.
#
# Observability (all on Drive, readable via rclone from fleet hosts):
#   queue/run-<ts>.out.log   — every byte this process prints incl. job runs
#   queue/prep-<name>.log    — per-job prep stdout/stderr
#   queue/lease              — THE liveness file (unified 2026-11-24):
#                            JSON {worker,epoch,ts,job,phase} rewritten
#                            every 15s; doubles as the nest-fence record.
#                            queue/heartbeat is retired — readers fall back
#                            to it for pre-unification runners.
#   queue/packs-index/       — one tiny JSON event per pack state change
#                            (claim/done/fail) so fleet scans fold the dir
#                            in O(1) rclone calls instead of O(packs) lsf
#   queue/runner.pid         — running pid, removed on clean exit (legacy)
#   queue/runner.id          — JSON {pid,boot_id,worker,epoch,ts} — the
#                            — boot-scoped identity; a pid on shared Drive is
#                            — NOT a process handle on any other VM
#   queue/done/<name>.done   — per-job completion markers (work scope)
#   queue/env-done/<boot>/   — env markers, scoped to this VM's boot_id
import os, sys, time, subprocess, traceback, threading, signal, glob

ROOT = os.environ.get('NEST_ROOT', '/content/drive/MyDrive/ada-nest')
Q = os.environ.get('NEST_QUEUE', f'{ROOT}/queue')
DONE = f'{Q}/done'
try:
    BOOT_ID = open('/proc/sys/kernel/random/boot_id').read().strip()
except OSError:
    BOOT_ID = time.strftime('%Y%m%d-%H%M')   # non-linux fallback: per-launch
ENV_DONE = f'{Q}/env-done/{BOOT_ID}'
os.makedirs(DONE, exist_ok=True)
os.makedirs(ENV_DONE, exist_ok=True)
sys.path.insert(0, Q)

import importlib
import JOBS as jobs_mod
importlib.reload(jobs_mod)          # pick up manifest edits without restart
JOBS = jobs_mod.JOBS

PACKS = f'{ROOT}/packs'

def norm_requires(job):
    """requires: pack names this pack may not claim ahead of. Accepts a
    single string or a list; anything else is treated as none — the
    pack-side validator (pack-preflight) flags bad types at release."""
    reqs = job.get('requires')
    if isinstance(reqs, str):
        return [reqs]
    if isinstance(reqs, (list, tuple)):
        return [r for r in reqs if isinstance(r, str)]
    return []

def order_packs(specs):
    """Deterministic requires-first ordering (Kahn over the discovered
    set): a pack always sorts after every SAME-RELEASE pack it requires,
    so a CPU preflight gate lands before its GPU dependents in one pass.
    Requires on absent/foreign packs change nothing here — the claim-time
    gate (requires_unmet) arbitrates those."""
    names = {s['name'] for s in specs}
    emitted = []
    emitted_names = set()
    held = list(specs)                    # already name-sorted
    while held:
        progressed = False
        for s in list(held):
            reqs = [r for r in norm_requires(s) if r in names]
            if all(r in emitted_names for r in reqs):
                emitted.append(s)
                emitted_names.add(s['name'])
                held.remove(s)
                progressed = True
        if not progressed:
            emitted.extend(held)          # dependency cycle — keep sort
            break                         # order; the gate still blocks
    return emitted

def load_packs():
    """Discover ada-nest/packs/<name>/pack.yml → normalized job dicts,
    dependency-ordered (see order_packs)."""
    out = []
    if not os.path.isdir(PACKS):
        return out
    try:
        import yaml
    except ImportError:
        print('packs/ present but pyyaml missing — run a deps job first')
        return out
    for d in sorted(os.listdir(PACKS)):
        py = f'{PACKS}/{d}/pack.yml'
        if not os.path.isfile(py):
            continue
        try:
            spec = yaml.safe_load(open(py)) or {}
        except Exception as e:
            print(f'pack {d}: bad pack.yml ({e}) — skipped')
            continue
        spec.setdefault('name', d)
        spec['_pack'] = True
        out.append(spec)
    return order_packs(out)

log = open(f'{Q}/log-{time.strftime("%Y%m%d-%H%M")}.txt', 'a', buffering=1)
def say(msg):
    line = f'{time.strftime("%H:%M:%S")} {msg}'
    print(line, flush=True)          # stdout -> run-<ts>.out.log on Drive
    log.write(line + '\n')

# --- nest-fence (v4): lease + epoch. Only the newest generation may write;
# a zombie that resurfaces discovers it lost the lease and self-exits
# before it can mutate the store. Two-VM race: newer epoch wins. The lease
# is ALSO the liveness file (unified 2026-11-24, ADA-0806): it carries
# {worker,epoch,ts,job,phase} refreshed every 15s — the separate
# queue/heartbeat text file is retired; consumers fall back to it for
# runners deployed before the unification. ---
import json
LEASE = f'{Q}/lease'
state = {'job': 'boot', 'phase': 'boot'}

_RR = [None]
def _rr():
    """Lazy runtime_registry handle — the module may be absent on older
    Drive trees; every consumer is best-effort."""
    if _RR[0] is None:
        try:
            import runtime_registry as m
            _RR[0] = m
        except Exception:
            _RR[0] = False
    return _RR[0] or None

def _lease_progress():
    """packs/<claimed>/progress.json -> lease 'progress' field. Pack run
    code writes it atomically (tmp+os.replace) as it completes units —
    the checkpoint/resume contract (docs/kb/colab-mcp-jobs.md). It is
    the only intra-pack progress channel: survives preemption on Drive,
    readable by fleet scanners via queue/lease."""
    name = state.get('claim')
    if not name:
        return None
    rr = _rr()
    if rr is None:
        return None
    try:
        return rr.pack_progress(pack=name)
    except Exception:
        return None

def read_lease():
    try:
        d = json.loads(open(LEASE).read())
        return int(d.get('epoch', 0)), str(d.get('worker', ''))
    except Exception:
        return 0, ''

def lease_doc(worker, epoch):
    doc = {'worker': worker, 'epoch': epoch, 'ts': int(time.time()),
           'job': state['job'], 'phase': state['phase']}
    prog = _lease_progress()
    if prog:
        doc['progress'] = prog
    return doc

def take_lease(worker):
    # FUSE write->read visibility can lag arbitrarily — a read-back
    # check would self-exit on a healthy store. Write-and-remember:
    # fence_watch arbitrates (last-writer wins; a beaten writer sees a
    # different (epoch,worker) within its 15s poll and exits).
    e, _w = read_lease()
    with open(LEASE, 'w') as f:
        f.write(json.dumps(lease_doc(worker, e + 1)))
    return e + 1

def fenced_out(my_epoch, worker):
    e, w = read_lease()
    # FUSE read-lag: an empty/absent lease is NOT proof of loss — only
    # yield when the lease is readable and names a different worker.
    if not w:
        return False
    return (e, w) != (my_epoch, worker)

def _registry_refresh():
    """Keep this VM's managed-runtime record fresh while the queue runs —
    the console's duplicate-session gate reads queue/runtime-sessions/. Best-effort:
    runtime_registry.py may be absent on older Drive trees. register()
    also runs the throttled stale-record GC (any live runtime sweeps)."""
    rr = _rr()
    if rr is None:
        return
    try:
        rr.register()
    except Exception:
        pass

def heartbeat():
    """Refresh the unified lease every 15s — ts is liveness for watchers,
    job/phase is stall-alert context, worker/epoch is the fence. Only
    rewrite while the lease still names us: a fenced-out writer must not
    resurrect its own lease over the winner's."""
    while True:
        try:
            _e, w = read_lease()
            if w == WORKER:
                with open(LEASE, 'w') as f:
                    f.write(json.dumps(lease_doc(WORKER, EPOCH)))
            _registry_refresh()
        except OSError:
            pass
        time.sleep(15)

def fence_watch():
    # self-fencing: if my lease was overwritten, my writes are no longer
    # legitimate — die before corrupting the store. os._exit bypasses the
    # finally block, so release any held pack claim HERE first — a fenced
    # runner that exits without releasing poisons the pack for the whole
    # stale-claim window (ADA-0806).
    while True:
        time.sleep(15)
        try:
            if fenced_out(EPOCH, WORKER):
                say('fenced — lost lease; releasing held claim, exiting')
                if state.get('claim'):
                    release_claim(state['claim'])
                os._exit(1)
        except OSError:
            pass                    # unreadable lease ≠ lost lease; retry

WORKER = f'colab-{BOOT_ID[:8]}-{os.getpid()}'
EPOCH = take_lease(WORKER)
say(f'lease acquired: {WORKER} epoch {EPOCH}')
# liveness thread starts only after WORKER/EPOCH exist — starting it
# earlier raced the take_lease settle window and died on NameError
# (observed 2026-10-23: heartbeat NameError: EPOCH -> no heartbeat ever)
threading.Thread(target=heartbeat, daemon=True).start()
threading.Thread(target=fence_watch, daemon=True).start()

# runner.id — boot-scoped identity. runner.pid is kept for fleet tooling but
# is attribution-free; anything that wants to SIGNAL a runner must match
# runner.id's boot_id to its own /proc boot_id first (PID-collision lesson).
def write_runner_id():
    try:
        with open(f'{Q}/runner.id', 'w') as f:
            f.write(json.dumps({'pid': os.getpid(), 'boot_id': BOOT_ID,
                                'worker': WORKER, 'epoch': EPOCH,
                                'ts': int(time.time())}) + '\n')
    except OSError:
        pass

write_runner_id()
open(f'{Q}/runner.pid', 'w').write(str(os.getpid()))

def remove_own_runner_marks():
    """Delete our identity files only when they still name US — a fenced-out
    zombie must not strip the identity of the runner that beat it."""
    try:
        if open(f'{Q}/runner.pid').read().strip() == str(os.getpid()):
            os.unlink(f'{Q}/runner.pid')
    except OSError:
        pass
    try:
        d = json.loads(open(f'{Q}/runner.id').read())
        if d.get('pid') == os.getpid() and d.get('boot_id') == BOOT_ID:
            os.unlink(f'{Q}/runner.id')
    except Exception:
        pass

def bye(*a):
    remove_own_runner_marks()
    sys.exit(1)
signal.signal(signal.SIGTERM, bye)
signal.signal(signal.SIGINT, bye)

def gpu_note():
    # utilization is instantaneous — the memory figure is the useful half
    try:
        r = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used',
                            '--format=csv,noheader'], capture_output=True, text=True, timeout=10)
        return r.stdout.strip()
    except Exception:
        return 'n/a'

def disk_note():
    try:
        r = subprocess.run(['df', '--output=pcent', '/'], capture_output=True,
                           text=True, timeout=10)
        return r.stdout.split()[-1]
    except Exception:
        return '?'

def start_prep(job):
    # own process group so an interrupt/SIGTERM can reach the whole tree;
    # output -> Drive-side prep-<name>.log (rclone-visible progress).
    pl = open(f'{Q}/prep-{job["name"]}.log', 'ab')
    pl.write(f'\n===== {time.strftime("%H:%M:%S")} prep start =====\n'.encode())
    pl.flush()
    pack_dir = f'{PACKS}/{job["name"]}' if job.get('_pack') else ''
    return (job['name'], pl,
            subprocess.Popen(job['prep'], shell=True,
                             stdout=pl, stderr=subprocess.STDOUT,
                             env=dict(os.environ, NEST_ROOT=ROOT,
                                      PACK_DIR=pack_dir,
                                      NEST_HF_REPOS=HF_REPOS),
                             start_new_session=True))

def wait_prep(prep):
    name, pl, proc = prep
    rc = proc.wait()
    pl.write(f'===== {time.strftime("%H:%M:%S")} rc={rc} =====\n'.encode())
    pl.close()
    return rc

def caps():
    c = {'gpu_gb': 0.0, 'disk_gb': 0.0, 'egress_only_ok': True, 'ram_gb': 0.0,
         'accel': 'none'}
    try:
        c['ram_gb'] = round(os.sysconf('SC_PHYS_PAGES')
                            * os.sysconf('SC_PAGE_SIZE') / 1e9, 1)
    except Exception:
        pass
    try:
        r = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total',
                            '--format=csv,noheader,nounits'],
                           capture_output=True, text=True, timeout=10)
        parts = [p.strip() for p in r.stdout.strip().split(',', 1)]
        c['accel'] = parts[0] or 'none'
        c['gpu_gb'] = float(parts[1]) / 1024 if len(parts) > 1 else 0.0
    except Exception:
        pass
    try:
        st = os.statvfs('/')
        c['disk_gb'] = st.f_bavail * st.f_frsize / 1e9
    except Exception:
        pass
    return c
CAPS = caps()

def fits(job):
    for k, v in (job.get('needs') or {}).items():
        if k == 'egress_only_ok':
            if v and not CAPS['egress_only_ok']:
                return 'egress_only'
        elif CAPS.get(k, 0) < v:
            return f'{k} {CAPS.get(k,0):.1f} < {v}'
    return ''

def requires_unmet(job):
    """Claim gate for `requires:` — a dependent pack may not claim until
    every required pack's done marker exists. A *-preflight requirement
    additionally binds its verdict artifact: preflight.json must be
    present, readable, and not verdict 'fail' — this is what makes a
    failed release preflight block its embed/render dependents. Missing
    verdict file on a *-preflight requirement = unmet (fail closed)."""
    for req in norm_requires(job):
        d = f'{PACKS}/{req}'
        if not os.path.isfile(f'{d}/done'):
            return f'requires {req}: not done'
        pj = f'{d}/preflight.json'
        if os.path.isfile(pj):
            try:
                verdict = json.load(open(pj)).get('verdict')
            except Exception as e:
                return f'requires {req}: preflight.json unreadable ({e})'
            if req.endswith('-preflight'):
                if verdict not in ('pass', 'warn'):
                    return f'requires {req}: preflight verdict {verdict!r}'
            elif verdict == 'fail':
                return f'requires {req}: preflight verdict fail'
        elif req.endswith('-preflight'):
            return f'requires {req}: done but preflight.json missing'
    return ''

def markpath(job):
    if job.get('_pack'):
        return f"{PACKS}/{job['name']}/done"
    d = ENV_DONE if job.get('scope') == 'env' else DONE
    return f"{d}/{job['name']}.done"

def release_claim(name):
    """Delete our own claim file — a failed/dead worker must not leave a
    claim that poisons the pack for the stale-claim window (2026-10-23)."""
    try:
        os.unlink(f'{PACKS}/{name}/claim/{WORKER}')
    except OSError:
        pass
    if state.get('claim') == name:
        state['claim'] = None

def fail_pack(name, why):
    """Terminal pack failure: record the index event AND release our claim
    — mirrors nest-worker's failed-marker + deletefile-on-fail so a failed
    pack never waits out the stale-claim window. Appends the pack's last
    reported progress (packs/<name>/progress.json) to the event info so
    fleet scanners see where a preempted/failed pack stopped."""
    prog = _lease_progress()
    if prog:
        d, t = prog.get('done'), prog.get('total')
        if d is not None:
            why += f" progress={d}/{t}" if t else f" progress={d}"
    touch_index(name, 'fail', why)
    release_claim(name)

PINDEX = f'{Q}/packs-index'
_idx_seq = [0]

def touch_index(name, event, info=''):
    """packs-index/<ms>-<seq>-<worker>-<pack>-<event>.json — one tiny
    immutable event per state change (claim/done/fail). Fleet scanners
    fold the whole dir in a single rclone copy — O(1) calls instead of
    O(packs) lsf. Event files, not an append log: rclone has no Drive
    append, and per-event files are atomic — no read-modify-write race
    between Colab (FUSE) and fleet (rclone) writers. Best-effort."""
    try:
        os.makedirs(PINDEX, exist_ok=True)
        _idx_seq[0] += 1
        fn = (f'{time.time():.0f}-{_idx_seq[0]:03d}-{WORKER}-'
              f'{name}-{event}.json')
        with open(f'{PINDEX}/{fn}', 'w') as f:
            json.dump({'ts': time.time(), 'pack': name, 'state': event,
                       'worker': WORKER, 'info': info}, f)
    except OSError:
        pass

def index_retention():
    """Drop packs-index events older than 14d — the fold only needs recent
    state; done/failed markers on the packs themselves are the durable
    record. Best-effort, runs once at startup."""
    cutoff = time.time() - 14 * 86400
    for f in glob.glob(f'{PINDEX}/*.json'):
        try:
            if os.path.getmtime(f) < cutoff:
                os.unlink(f)
        except OSError:
            pass

# --- quota ledger (2026-12-09, colab-lane-hardening) -----------------------
# AI Pro Colab compute is a shared monthly allotment (~200 CCU). Three
# Drive files make spend visible BEFORE a queue start drains it:
#   queue/pack-costs.json   — per-unit est_s/gpu snapshot of this run's
#                             queue, rewritten every runner start
#   queue/quota-events/     — one JSON per runner-day:
#                             <yyyymmdd>-<worker>.json {events:[{name,
#                             kind, result, run_s, wall_s, gpu_gb, ts}]}
#                             per-worker-per-day filenames = no
#                             cross-writer races on shared Drive
#   queue/quota-status.json — the rollup: month actuals (gpu/vm minutes)
#                             + pending estimate from THIS queue snapshot,
#                             refreshed at start and after every event.
#                             mcp-colab colab_queue_start / the connect
#                             script's auto-queue read this ONE file.
QUOTA_EVENTS = f'{Q}/quota-events'
QUOTA_STATUS = f'{Q}/quota-status.json'
PACK_COSTS = f'{Q}/pack-costs.json'
DEFAULT_EST_S = 1800                     # unknown unit -> 30min estimate

# CCU rate card (weakpoint #2, 2026-12-25) — ccu per connected GPU-hour,
# community-measured; Google publishes no official card. MUST mirror
# docs/ssot/infrastructure/ssot.colab-quota.yml rate_card_ccu_per_gpu_hour.
ACCEL_RATES = {
    'T4': 1.19, 'T4-highram': 1.9,      # highram = estimate (SSOT: low conf)
    'L4': 1.71,
    'A100-40': 5.40, 'A100-80': 7.52,
    'G4': 8.71, 'H100': None,           # H100 not entitled on this account
}

def _rate_key():
    """Map CAPS.accel (nvidia-smi name) + ram_gb to a rate-card key.
    A100's 40/80GB SKUs are distinct burn rates; T4 high-RAM is inferred
    from system RAM (>20GB — std T4 shows ~13.6GB). Returns None for
    unpriced shapes (TPU, CPU, unknown) — est_ccu stays null, never
    silently wrong."""
    a = (CAPS.get('accel') or '').lower()
    ram = float(CAPS.get('ram_gb') or 0)
    if 'a100' in a:
        return 'A100-80' if ('80' in a or ram > 60) else 'A100-40'
    if 'l4' in a:
        return 'L4'
    if 't4' in a:
        return 'T4-highram' if ram > 20 else 'T4'
    if 'rtx pro' in a or '6000' in a:
        return 'G4'
    if 'h100' in a:
        return 'H100'
    return None

RATE_KEY = _rate_key()
CCU_RATE = ACCEL_RATES.get(RATE_KEY)     # ccu/gpu-hour or None

def _monthly_ccu():
    try:
        return float(os.environ.get('COLAB_MONTHLY_CCU', '200') or 0)
    except ValueError:
        return 0.0

def _est_ccu(gpu_s):
    return round(gpu_s / 3600 * CCU_RATE, 2) if CCU_RATE else None

def _gpu_gb_of(job):
    """Declared GPU floor/usage hint: packs via needs.gpu_gb, manifest
    jobs via optional top-level gpu_gb (JOBS.py warmup/assessment set it;
    env jobs without it count as CPU for the GPU-minute ledger)."""
    if job.get('_pack'):
        try:
            return float((job.get('needs') or {}).get('gpu_gb') or 0)
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(job.get('gpu_gb') or 0)
    except (TypeError, ValueError):
        return 0.0

def _est_s_of(job):
    """Estimated run seconds for quota math: explicit est_s, else the
    timeout_s ceiling, else DEFAULT_EST_S. est_s is the pack author's
    expected-cost hint; timeout_s is the conservative fallback."""
    for k in ('est_s', 'timeout_s'):
        try:
            v = int(job.get(k) or 0)
            if v > 0:
                return v
        except (TypeError, ValueError):
            pass
    return DEFAULT_EST_S

def _quota_budget():
    try:
        return float(os.environ.get('COLAB_MONTHLY_GPU_MIN', '0') or 0)
    except ValueError:
        return 0.0

def _quota_enforce():
    return os.environ.get('COLAB_QUOTA_ENFORCE', '0') == '1'

def _atomic_write(path, doc):
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w') as f:
        json.dump(doc, f, sort_keys=True)
        f.write('\n')
    os.replace(tmp, path)

def publish_pack_costs(queue):
    """queue/pack-costs.json — {name: {kind, scope, est_s, timeout_s,
    gpu_gb}} for every unit in this run's snapshot. Fleet quota estimates
    price newly-submitted packs (absent here) at DEFAULT_EST_S."""
    try:
        os.makedirs(QUOTA_EVENTS, exist_ok=True)
        entries = {}
        for j in queue:
            est = _est_s_of(j)
            gpu_like = (_gpu_gb_of(j) > 0
                        or not (j.get('est_s') or j.get('timeout_s')))
            entries[j['name']] = {
                'kind': 'pack' if j.get('_pack') else 'job',
                'scope': j.get('scope'),
                'est_s': est,
                'timeout_s': int(j.get('timeout_s') or 0) or None,
                'gpu_gb': _gpu_gb_of(j),
                # priced at THIS boot's shape — shape is lane-global,
                # so a pending queue repriced on an A100 boot shows the
                # A100 cost of the same work
                'est_ccu': _est_ccu(est if gpu_like else 0),
            }
        _atomic_write(PACK_COSTS, {
            'ts': time.time(), 'boot_id': BOOT_ID, 'worker': WORKER,
            'month': time.strftime('%Y-%m'), 'entries': entries})
    except OSError:
        pass

def quota_record(name, kind, run_s, wall_s, gpu_gb, result):
    """Append one spend event to this worker-day's quota file. Only the
    lease-holding runner calls this, and the filename is unique per
    worker per day — read-modify-write of our own file is race-free."""
    try:
        os.makedirs(QUOTA_EVENTS, exist_ok=True)
        day = time.strftime('%Y%m%d')
        path = f'{QUOTA_EVENTS}/{day}-{WORKER}.json'
        doc = {'day': day, 'worker': WORKER, 'boot_id': BOOT_ID,
               'month': time.strftime('%Y-%m'), 'accel': CAPS.get('accel'),
               'ram_gb': CAPS.get('ram_gb'), 'events': []}
        try:
            old = json.loads(open(path).read())
            if isinstance(old.get('events'), list):
                doc['events'] = old['events']
        except Exception:
            pass
        doc['events'].append({
            'ts': time.time(), 'name': name, 'kind': kind,
            'result': result, 'run_s': round(run_s, 1),
            'wall_s': round(wall_s, 1), 'gpu_gb': gpu_gb})
        _atomic_write(path, doc)
    except OSError:
        pass

def _month_actuals(queue_events_dir=QUOTA_EVENTS):
    """Sum this month's quota events -> (gpu_min, vm_min, n_events).
    gpu_min counts run_s of gpu-declaring units; vm_min counts wall_s of
    everything (prep+run) — Colab meters accelerator-connected time, so
    gpu_min is the budget figure and vm_min the context figure."""
    prefix = time.strftime('%Y%m').replace('-', '')
    gpu_s = vm_s = 0.0
    n = 0
    try:
        names = os.listdir(queue_events_dir)
    except OSError:
        return 0.0, 0.0, 0
    for fn in names:
        if not (fn.startswith(prefix) and fn.endswith('.json')):
            continue
        try:
            doc = json.loads(open(f'{queue_events_dir}/{fn}').read())
        except Exception:
            continue
        for e in doc.get('events') or []:
            n += 1
            vm_s += float(e.get('wall_s') or 0)
            if float(e.get('gpu_gb') or 0) > 0:
                gpu_s += float(e.get('run_s') or 0)
    return gpu_s / 60, vm_s / 60, n

def quota_refresh_status(queue):
    """Rewrite queue/quota-status.json — month actuals + pending estimate
    from THIS runner's queue snapshot. Called at startup and after every
    recorded event so the file tracks drain progress."""
    try:
        os.makedirs(QUOTA_EVENTS, exist_ok=True)
        gpu_min, vm_min, nev = _month_actuals()
        pending_gpu_s = pending_vm_s = 0.0
        pending_n = pending_unknown = 0
        for j in queue:
            try:
                if os.path.exists(markpath(j)):
                    continue
            except Exception:
                pass
            pending_n += 1
            est = _est_s_of(j)
            pending_vm_s += est
            if _gpu_gb_of(j) > 0 or not (j.get('est_s') or j.get('timeout_s')):
                # undeclared-gpu packs count as GPU spend (conservative);
                # the unknown flag lets readers see how much is guessed
                pending_gpu_s += est
            if not (j.get('est_s') or j.get('timeout_s')):
                pending_unknown += 1
        _atomic_write(QUOTA_STATUS, {
            'ts': time.time(), 'month': time.strftime('%Y-%m'),
            'boot_id': BOOT_ID, 'worker': WORKER,
            'accel': CAPS.get('accel'), 'ram_gb': CAPS.get('ram_gb'),
            'rate_key': RATE_KEY, 'ccu_per_gpu_hour': CCU_RATE,
            'gpu_min_actual': round(gpu_min, 1),
            'vm_min_actual': round(vm_min, 1),
            'est_ccu_actual': _est_ccu(gpu_min * 60),
            'est_ccu_pending': _est_ccu(pending_gpu_s),
            'events': nev,
            'pending_gpu_min': round(pending_gpu_s / 60, 1),
            'pending_vm_min': round(pending_vm_s / 60, 1),
            'pending_units': pending_n,
            'pending_unknown_est': pending_unknown,
            'monthly_ccu': _monthly_ccu() or None,
            'budget_gpu_min': _quota_budget(),
            'enforce': _quota_enforce()})
    except OSError:
        pass

def norm_hf_repos(job):
    """hf_repos: HF hub repos ('org/name') this job/pack needs restored
    into /root/.cache/huggingface/hub — drives the selective
    restore-hf-cache prep (ADA-0806 item 3). Absent/empty = declares no
    HF need; undeclared HF use self-downloads via huggingface_hub, the
    pre-cache path, so packs must opt in explicitly."""
    r = job.get('hf_repos')
    if isinstance(r, str):
        return [r]
    if isinstance(r, (list, tuple)):
        return [x for x in r if isinstance(x, str)]
    return []

def hf_repos_needed(queue):
    """Union of hf_repos over jobs/packs WITHOUT a done marker — what the
    restore-hf-cache prep should extract this boot. 'NONE' means no
    pending work needs the hub cache at all (fastest cold start)."""
    repos = []
    for j in queue:
        try:
            if os.path.exists(markpath(j)):
                continue
        except Exception:
            pass
        for r in norm_hf_repos(j):
            if r not in repos:
                repos.append(r)
    return repos

def claim(job):
    """Optimistic first-writer-wins on packs/<name>/claim/. Drive dir-listing
    lag means this is best-effort for >1 simultaneous worker — fine at our
    scale; the watchdog arbitrates real conflicts."""
    if fenced_out(EPOCH, WORKER):
        sys.exit('fenced — lost lease before claim')
    cdir = f"{PACKS}/{job['name']}/claim"
    os.makedirs(cdir, exist_ok=True)
    if os.listdir(cdir):
        return False
    open(f'{cdir}/{WORKER}', 'w').write(f'{time.time():.0f} ep={EPOCH}\n')
    time.sleep(2)                       # let a racing claim surface
    return sorted(os.listdir(cdir))[0] == WORKER

def verify_artifacts(job, timeout=180):
    """Every declared glob must match ≥1 non-empty file. Local stat is the
    best in-VM signal (server-side truth is the fleet watchdog's job), but it
    still catches run-returned-but-wrote-nothing — the failure that made a
    false save-hf-cache.done while the tar never landed (2026-10-23)."""
    # {boot_id} expands so env-scope jobs can declare boot-scoped artifacts
    pats = [p.replace('{boot_id}', BOOT_ID)
            for p in (job.get('artifacts') or [])]
    if not pats:
        return True, ''
    deadline = time.time() + timeout
    while True:
        hits = {}
        for p in pats:
            m = [f for f in glob.glob(f'{ROOT}/{p}')
                 if os.path.isfile(f) and os.path.getsize(f) > 0]
            hits[p] = m
        missing = [p for p, m in hits.items() if not m]
        if not missing:
            return True, ' '.join(f'{p}={len(hits[p])}x'
                                  f'{sum(os.path.getsize(f) for f in hits[p])}B'
                                  for p in pats)
        if time.time() > deadline:
            return False, ' '.join(missing)
        time.sleep(5)

class PackTimeout(Exception): pass
def _alrm(sig, frm): raise PackTimeout('pack exceeded timeout_s')
signal.signal(signal.SIGALRM, _alrm)

try:
    ns = {}
    pending = None                  # (job_name, logfile, Popen) — bg prep for a
                                    # specific job, started under an earlier job's
                                    # GPU time. Only the owning job consumes it.
    packs = load_packs()
    if packs:
        say(f'packs discovered: {[p["name"] for p in packs]} (caps gpu={CAPS["gpu_gb"]:.0f}GB disk={CAPS["disk_gb"]:.0f}GB)')
    queue = JOBS + packs
    # selective HF restore: union of hf_repos over packs/jobs still pending
    # this boot — restore-hf-cache extracts only those per-repo archives
    # (LTX not VoxCPM2). 'NONE' = nothing pending needs the hub cache.
    HF_REPOS = ' '.join(hf_repos_needed(queue)) or 'NONE'
    if HF_REPOS != 'NONE':
        say(f'hf restore set: {HF_REPOS}')
    index_retention()
    publish_pack_costs(queue)
    quota_refresh_status(queue)
    flush_check = []                # (name, [patterns], {pat: bytes}) —
                                    # mark-time artifact sizes for the
                                    # post-settle flush verification

    def _qev(job, run_s, result, att_t0):
        """Quota ledger write + status refresh — every terminal path
        (done/fail) records what the unit actually burned. Never raises:
        quota observability must not flip a DONE job to FAIL or kill the
        queue."""
        try:
            quota_record(job['name'], 'pack' if job.get('_pack') else 'job',
                         run_s, time.time() - att_t0, _gpu_gb_of(job),
                         result)
            quota_refresh_status(queue)
        except Exception:
            pass

    for i, job in enumerate(queue):
        name = job['name']
        state.update(job=name, phase='check')
        if os.path.exists(markpath(job)):
            say(f'== {name}: SKIP (done marker)')
            continue
        if job.get('_pack'):
            why = requires_unmet(job)
            if why:
                say(f'== {name}: SKIP requires unmet ({why})'); continue
            why = fits(job)
            if why:
                say(f'== {name}: SKIP needs unmet ({why})'); continue
            if not claim(job):
                say(f'== {name}: SKIP (claimed by another worker)'); continue
            state['claim'] = name
            touch_index(name, 'claim')
        att_t0 = time.time()         # quota wall-clock: claim/check -> terminal
        run_t0 = None
        if pending is not None and pending[0] == name:
            state['phase'] = 'prep-wait'
            rc = wait_prep(pending); pending = None
            say(f'== {name}: prep rc={rc}')
            if rc != 0:
                say(f'== {name}: PREP FAILED — skipping')
                _qev(job, 0.0, 'fail-prep', att_t0)
                if job.get('_pack'): fail_pack(name, 'prep')
                continue
        elif job.get('prep') and (pending is None or pending[0] != name):
            state['phase'] = 'prep'
            say(f'== {name}: prep (foreground, see prep-{name}.log)')
            if wait_prep(start_prep(job)) != 0:
                say(f'== {name}: PREP FAILED — skipping')
                _qev(job, 0.0, 'fail-prep', att_t0)
                if job.get('_pack'): fail_pack(name, 'prep')
                continue
        if pending is None:         # one bg slot — hide next prep under this run
            nxt = next((j for j in queue[i+1:]
                        if j.get('prep')
                        and not os.path.exists(markpath(j))),
                       None)
            if nxt:
                say(f'   (bg) prepping {nxt["name"]} (see prep-{nxt["name"]}.log)')
                pending = start_prep(nxt)
        try:
            state['phase'] = 'run'
            say(f'== {name}: run (gpu {gpu_note()} disk {disk_note()})')
            t0 = time.time()
            run_t0 = t0
            signal.alarm(int(job.get('timeout_s') or 0))
            try:
                pack_dir = f"{PACKS}/{name}" if job.get('_pack') else ''
                if job.get('run_sh'):
                    env = dict(os.environ, NEST_ROOT=ROOT, PACK_DIR=pack_dir)
                    r = subprocess.run(job['run_sh'], shell=True, env=env)
                    if r.returncode:
                        raise RuntimeError(f'run_sh rc={r.returncode}')
                else:
                    ns['PACK_DIR'] = pack_dir
                    ns['NEST_ROOT'] = ROOT
                    ns['BOOT_ID'] = BOOT_ID
                    # (name, logfile, Popen) of the next job's bg prep — lets
                    # a run (e.g. t4-session-warmup) keep the GPU busy exactly
                    # until that prep exits. None when nothing is pending.
                    ns['QUEUE_PENDING'] = pending
                    ns['QUEUE_STATE'] = state
                    try:
                        exec(compile(job['run'], f'<{name}>', 'exec'), ns)
                    except SystemExit as e:
                        # pack run: raised SystemExit to signal failure —
                        # convert to a job FAIL, don't kill the runner
                        # (2026-12-07: doc-v2-rerender-shots' failed-shots
                        # exit took down the whole queue mid-pass).
                        raise RuntimeError(f'pack SystemExit: {e.code}')
            finally:
                signal.alarm(0)
            dt = time.time() - t0
            ok, info = verify_artifacts(job)
            if not ok:
                say(f'== {name}: FAIL artifacts missing after run: {info}')
                _qev(job, dt, 'fail-artifacts', att_t0)
                if job.get('_pack'): fail_pack(name, 'artifacts')
                continue
            if fenced_out(EPOCH, WORKER):
                sys.exit('fenced — lost lease before done-mark')
            open(markpath(job), 'w').write(f'{dt:.0f}s boot={BOOT_ID} ep={EPOCH} {info}\n')
            if job.get('_pack'):
                touch_index(name, 'done', info)
                release_claim(name)   # claim's job is done — don't litter
            # mark-time artifact byte counts — the flush-settle re-check
            # below compares against these (stage-then-push evidence)
            pats = [p.replace('{boot_id}', BOOT_ID)
                    for p in (job.get('artifacts') or [])]
            if pats:
                flush_check.append(
                    (name, pats,
                     {p: sum(os.path.getsize(f) for f in glob.glob(
                                 f'{ROOT}/{p}')
                             if os.path.isfile(f)) for p in pats}))
            say(f'== {name}: DONE {dt:.0f}s {info} (gpu {gpu_note()})')
            _qev(job, dt, 'done', att_t0)
        except Exception:
            say(f'== {name}: FAIL')
            traceback.print_exc()
            log.write(traceback.format_exc() + '\n')
            _qev(job, time.time() - run_t0 if run_t0 else 0.0,
                 'fail-error', att_t0)
            if job.get('_pack'): fail_pack(name, 'error')
    if pending is not None:
        state['phase'] = 'drain-prep'
        wait_prep(pending)
    # DriveFS flushes async — give big artifacts a window to land
    # server-side before the VM idles/recycles (stage-then-push: packs
    # write big outputs to local disk, push to the Drive path, and this
    # settle is the push's flush window). After settling, re-stat every
    # artifact pattern marked done this session: sizes recorded at mark
    # time are the FUSE view, so growth during settle means bytes were
    # still flushing when the marker landed — the 2026-10-23 lost-tar
    # class. Logged for the fleet audit; never fails the queue.
    state['phase'] = 'flush-settle'
    settle = float(os.environ.get('NEST_QUEUE_SETTLE_S', '120'))
    say(f'QUEUE-DRAINED — settling {settle:.0f}s for DriveFS flush')
    if settle > 0:
        time.sleep(settle)
    for name, pats, before in flush_check:
        after = {p: sum(os.path.getsize(f) for f in glob.glob(f'{ROOT}/{p}')
                        if os.path.isfile(f)) for p in pats}
        moved = {p: f'{before.get(p, 0)}->{after.get(p, 0)}B'
                 for p in pats if after.get(p, 0) != before.get(p, 0)}
        if moved:
            say(f'flush-check {name}: sizes still moving {moved} — '
                'DriveFS flush may have been incomplete at mark time')
        else:
            say(f'flush-check {name}: {len(pats)} artifact pattern(s) stable')
finally:
    state['job'] = 'exit'; state['phase'] = 'exit'
    if state.get('claim'):
        release_claim(state['claim'])  # died mid-pack — don't poison it
    remove_own_runner_marks()
