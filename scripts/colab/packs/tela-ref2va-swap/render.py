#!/usr/bin/env python3
"""tela-ref2va-swap run phase — one Ref2VA character-swap clip on Colab L4.

Spike for card spike-tela-minimax-h3-ref2va-fl2va-video-54003c (field
report lesson-f6c75140cab7): sfumato-ai/tela + MiniMax-H3 INT4 on an
L4 runtime. Prep installs the binary and stages ~30GB of weights
(Drive cache colab-cache/tela-h3-int4 first, HF fallback); this script
only renders and reports.

Writes $PACK_DIR/out/{swap.mp4,render-report.json,render-report.md}.
"""
import json
import os
import subprocess
import sys
import threading
import time

PACK_DIR = os.environ.get('PACK_DIR', '.')
OUT = os.path.join(PACK_DIR, 'out')
INP = os.path.join(PACK_DIR, 'inputs')
os.makedirs(OUT, exist_ok=True)

TELA = os.path.expanduser('~/.local/bin/tela')
MODELS = os.path.expanduser('~/.tela/models')
CKPT = 'minimax-h3-ref2va-int4.safetensors'

CMD = [
    TELA, 'render',
    '--models', MODELS,
    '--checkpoint', CKPT,
    '--quant', 'dit=w4a8',
    '--quant', 'vae-video-dec=int8',
    '--quant', 'text=w4a8',
    '--lora', 'none',
    '--sampler', 'euler',
    '--cfg', '1.0',
    '--steps', '20',
    '--shift', '6/3',
    '--spark', 'on',
    '--ref', f'{INP}/character.jpg:0.92mp',
    '--ref', f'{INP}/environment.jpg:0.92mp',
    '--ref', f'{INP}/motion.mp4',
    '--size', '1280x704',
    '--frames', '73',
    '--audio', 'generate',
    '--seed', '1489',
    '--prompt', f'@{INP}/swap_prompt.txt',
    '-o', f'{OUT}/swap.mp4',
]

_vram_peak = [0.0]
_stop = threading.Event()


def _vram_watcher():
    while not _stop.is_set():
        try:
            out = subprocess.run(
                ['nvidia-smi', '--query-gpu=memory.used',
                 '--format=csv,noheader,nounits'],
                capture_output=True, text=True, timeout=10).stdout.strip()
            for tok in out.split():
                _vram_peak[0] = max(_vram_peak[0], float(tok))
        except Exception:
            pass
        _stop.wait(5)


def main():
    if not os.path.exists(TELA):
        print('FAIL: tela binary missing — prep did not run', flush=True)
        sys.exit(1)
    gpu = subprocess.run(
        ['nvidia-smi', '--query-gpu=name,memory.total',
         '--format=csv,noheader'], capture_output=True, text=True).stdout.strip()
    print(f'gpu: {gpu}', flush=True)
    print('cmd: ' + ' '.join(CMD), flush=True)

    wt = threading.Thread(target=_vram_watcher, daemon=True)
    wt.start()
    t0 = time.time()
    log_path = f'{OUT}/tela-render.log'
    with open(log_path, 'w') as lf:
        proc = subprocess.run(CMD, stdout=lf, stderr=subprocess.STDOUT,
                              timeout=3300)
    dt = time.time() - t0
    _stop.set()
    tail = ''
    try:
        tail = open(log_path, errors='replace').read()[-4000:]
    except OSError:
        pass
    print(tail, flush=True)

    mp4 = f'{OUT}/swap.mp4'
    ok = proc.returncode == 0 and os.path.isfile(mp4) \
        and os.path.getsize(mp4) > 100_000
    report = {
        'pack': 'tela-ref2va-swap',
        'gpu': gpu,
        'rc': proc.returncode,
        'wall_s': round(dt, 1),
        'vram_mib_peak': _vram_peak[0],
        'output_bytes': os.path.getsize(mp4) if os.path.isfile(mp4) else 0,
        'ok': ok,
        'cmd': ' '.join(CMD),
        'log_tail': tail,
    }
    with open(f'{OUT}/render-report.json', 'w') as f:
        json.dump(report, f, indent=1)
    with open(f'{OUT}/render-report.md', 'w') as f:
        f.write('# tela-ref2va-swap render report\n\n'
                f'- gpu: {gpu}\n- rc: {proc.returncode}\n'
                f'- wall: {dt:.0f}s\n- vram peak: {_vram_peak[0]:.0f} MiB\n'
                f'- output: swap.mp4 ({report["output_bytes"]} bytes)\n\n'
                '```\n' + tail + '\n```\n')
    print(f'render {"OK" if ok else "FAIL"} in {dt:.0f}s '
          f'(vram peak {_vram_peak[0]:.0f} MiB)', flush=True)
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
