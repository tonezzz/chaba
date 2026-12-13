#!/usr/bin/env python3
"""NEW pre-registered diagnostic: realistic level-0 conditioning.

The failed pack-token Stage 2 used idx=zeros for L0. This re-evaluates the
SAME trained generator with L0 codes produced by the trained tokenizer from
held-out pack variants. No retraining; new gate declared before the run.
"""
import json
import os
import subprocess
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-l0diag"
PACKET.mkdir(parents=True, exist_ok=True)
PRE = {"experiment": "ncm-code-blocks-pack-l0-conditioning-diagnostic",
       "card": "OPS-1325", "status": "declared before evaluation",
       "change": "idx = tokenizer-derived L0 codes (not zeros)",
       "gate": {"produce_rate_min": 0.05, "n": 100},
       "note": "new diagnostic, not a retune of the failed Stage 2 gate",
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")

CODE = r'''
import json,torch,sys
from omegaconf import OmegaConf
sys.path.insert(0,'.')
from ncmthai.train_tokenizer import build_vqvae
from models.next_concept import NextConceptTransformer
cfg=OmegaConf.load('configs/ncm-pack.yaml')
v=build_vqvae(cfg)
sd=torch.load('runs/ncm-pack/tokenizer.pt',map_location='cpu',weights_only=False)
v.load_state_dict(sd['model']); v.eval()
net=NextConceptTransformer(vqvae_local=v,config=cfg.model).to('cpu')
sd=torch.load('runs/ncm-pack/generator.pt',map_location='cpu',weights_only=False)
net.load_state_dict(sd['model']); net.eval()
names=json.load(open('data-pack/vocab.json'))
held=torch.load('data-pack/pack_heldout.pt',weights_only=False)['ids'][:100]
B=len(held)
with torch.no_grad():
    idx=v.encode(held)[:,:1]           # REALISTIC L0 from tokenizer
    pids=torch.tensor([[126,127]]*B,dtype=torch.long)
    codes=net.generate(idx,pids,temperature=0.0,top_k=0,top_p=1.0)
    _,zl=v.vq.idx_to_zhats(codes,return_zlevels=True)
    ids=v.decoder(zl[-1]).argmax(-1).tolist()
rate=0; f1s=[]
for gold,gen in zip(held.tolist(),ids):
    gs={names[i] for i in gold if i<len(names)}
    ps={names[i] for i in gen if i<len(names)}
    rate+=int(any(t.startswith('produce:') for t in ps))
    tp=len(gs&ps)
    f1s.append(2*tp/(len(gs)+len(ps)) if gs or ps else 1.0)
print('DIAG_RESULT '+json.dumps({'produce_rate':round(rate/B,4),
      'mean_token_f1':round(sum(f1s)/B,4),'n':B,
      'l0_unique':len(set(idx[:,0].tolist()))}))
'''

r = subprocess.run([str(ROOT / ".venv/bin/python"), "-u", "-c", CODE],
                   cwd=ROOT, capture_output=True, text=True, timeout=3600)
if r.returncode:
    raise SystemExit(f"diagnostic failed: {r.stderr[-800:]}")
line = next((l for l in r.stdout.splitlines() if l.startswith("DIAG_RESULT ")), "")
if not line:
    raise SystemExit(f"no DIAG_RESULT: {r.stdout[-800:]}")
m = json.loads(line.split(" ", 1)[1])
passed = m["produce_rate"] >= PRE["gate"]["produce_rate_min"]
(PACKET / "results.json").write_text(json.dumps({
    "experiment": PRE["experiment"], "card": "OPS-1325",
    "pre_registration": PRE, "result": m,
    "gate_pass": passed, "verdict": "watch" if passed else "stop",
    "note": "diagnostic only; no retraining, no spend"},
    indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"L0 diag: produce_rate={m['produce_rate']} "
      f"l0_unique={m['l0_unique']} gate={passed} -> {PACKET}")
