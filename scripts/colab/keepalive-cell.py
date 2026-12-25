# ada-nest JOB CONSOLE — CELL 3: bounded keep-alive (warm window).
# Canonical source: scripts/colab/keepalive-cell.py (chaba repo);
# deployed copy lives at ada-nest/queue/keepalive-cell.py.
#
# colab-t4-connect runs this cell once after a successful queue start.
# Colab idle-disconnects a runtime with no executing cell — the detached
# runner does not count, which is why every post-drain window used to pay
# a ~7min reprovision + T4 capacity dice on the next demand tick.
#
# This cell is the batch lane's answer to the serve notebook's keep-alive:
# it keeps ONE cell executing so the runtime reads as active. It is
# BOUNDED on purpose — CCU burns while connected (ssot.colab-quota.yml),
# so it exits instead of holding the GPU forever:
#
#   phase A  while queue/lease is fresh (<90s) a runner owns the VM —
#            just wait (GPU work keeps the runtime busy anyway)
#   phase B  lease went stale = queue drained -> stay warm
#            COLAB_KEEPALIVE_MIN minutes (default 25, ~0.5 CCU on T4)
#            for near-term demand, then exit and let the runtime idle out
#   exit     also exits early if the queue NEVER ran and no pack demand
#            is pending — an empty-queue connect costs nothing
#
# A new runner starting mid-window rewrites lease -> phase A resumes, so
# back-to-back packs ride one warm runtime. Set COLAB_KEEPALIVE_MIN=0
# (env on the notebook kernel won't reach here — edit the constant) to
# disable; or just don't run this cell.
import os, time, json

ROOT = os.environ.get('NEST_ROOT', '/content/drive/MyDrive/ada-nest')
Q = os.environ.get('NEST_QUEUE', f'{ROOT}/queue')
PACKS = f'{ROOT}/packs'
DEMAND = f'{Q}/demand'
LEASE = f'{Q}/lease'

KEEPALIVE_MIN = 25          # post-drain warm window (CCU-bounded)
TOTAL_MAX_S = 6 * 3600      # safety cap — never hold a cell forever
POLL_S = 30
LEASE_FRESH_S = 90


def lease_age():
    try:
        d = json.load(open(LEASE))
        return time.time() - float(d.get('ts') or 0)
    except Exception:
        return 1e9           # unreadable/absent lease = no runner


def pending_work():
    """Over-approximate demand: any demand marker, or any pack dir with
    inputs/ and no done/ marker. requires:/needs: gating is the runner's
    job — a false positive here only means a slightly longer warm window,
    bounded by KEEPALIVE_MIN anyway."""
    try:
        for f in os.listdir(DEMAND):
            if f.endswith('.json'):
                return True
    except OSError:
        pass
    try:
        for name in os.listdir(PACKS):
            d = os.path.join(PACKS, name)
            if not os.path.isdir(d) or name.startswith('.'):
                continue
            if os.path.exists(os.path.join(d, 'done')):
                continue
            inputs = os.path.join(d, 'inputs')
            if os.path.isdir(inputs) and os.listdir(inputs):
                return True
    except OSError:
        pass
    return False


saw_runner = False
warm_until = None
deadline = time.time() + TOTAL_MAX_S
# If the queue-start never produced a runner, don't let a stale demand
# marker pin the cell for the full 6h cap — give the watcher ~10min.
NORAISER_MAX_S = 600
print(f'keep-alive: bounded warm window (post-drain {KEEPALIVE_MIN}min, '
      f'cap {TOTAL_MAX_S//3600}h) — CCU cost ~'
      f'{KEEPALIVE_MIN/60*1.19:.2f} on T4')

start = time.time()
while time.time() < deadline:
    if lease_age() < LEASE_FRESH_S:
        if not saw_runner:
            print(time.strftime('%H:%M:%S'), 'runner lease fresh — phase A')
        saw_runner = True
        warm_until = None
    else:
        if saw_runner and warm_until is None:
            warm_until = time.time() + KEEPALIVE_MIN * 60
            print(time.strftime('%H:%M:%S'),
                  f'queue drained — warm window {KEEPALIVE_MIN}min open')
        if warm_until is not None and time.time() >= warm_until:
            print(time.strftime('%H:%M:%S'),
                  'warm window over — exiting, runtime may idle out')
            break
        if not saw_runner and not pending_work():
            print(time.strftime('%H:%M:%S'),
                  'no runner and no pending work — exiting')
            break
        if not saw_runner and time.time() - start > NORAISER_MAX_S:
            print(time.strftime('%H:%M:%S'),
                  'no runner after 10min — exiting (queue-start likely failed)')
            break
    time.sleep(POLL_S)
else:
    print('keep-alive hit TOTAL_MAX_S safety cap — exiting')
print('keep-alive done')
