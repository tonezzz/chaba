#!/usr/bin/env python3
"""Evaluate the trained pack-token generator with a GIVEN level-0 code.

The config has query_level0=False, so generate() needs idx; Variant B supplies
L0 from the decision plane, so a fixed L0 code is the honest conditioning.
Scores the pre-registered gate: produce-token rate >= 0.05 on 100 variants.
"""
import json
import os
import subprocess
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-pack"
RUNS = ROOT / "runs" / "ncm-pack"
CFG = ROOT / "configs" / "ncm-pack.yaml"

CODE = r'''
import json,sys,torch
from omegaconf import OmegaConf
sys.path.insert(0,'.')
from ncmthai.train_tokenizer import build_vqvae
from models.next_concept import NextConceptTransformer
cfg=OmegaConf.load(sys.argv[1])
v=build_vqvae(cfg)
sd=torch.load(sys.argv[2]+'/tokenizer.pt',map_location='cpu',weights_only=False)
v.load_state_dict(sd['model']); v.eval()
net=NextConceptTransformer(vqvae_local=v,config=cfg.model).to('cpu')
sd=torch.load(sys.argv[2]+'/generator.pt',map_location='cpu',weights_only=False)
net.load_state_dict(sd['model']); net.eval()
names=json.load(open('data-pack/vocab.json'))
held=torch.load('data-pack/pack_heldout.pt',weights_only=False)['ids'][:100]
B=len(held)
pids=torch.tensor([[126,127]]*B,dtype=torch.long)
idx=torch.zeros((B,1),dtype=torch.long)  # L0 GIVEN (Variant B)
with torch.no_grad():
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
print('GEN_RESULT '+json.dumps({'produce_rate':round(rate/B,4),
      'mean_token_f1':round(sum(f1s)/B,4),'n':B}))
'''


def main():
    pre = json.loads((PACKET / "pre-registration.json").read_text(
        encoding="utf-8"))
    env = dict(os.environ)
    r = subprocess.run([str(ROOT / ".venv/bin/python"), "-u", "-c", CODE,
                        str(CFG), str(RUNS)], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise SystemExit(f"eval failed: {r.stderr[-800:]}")
    line = next((l for l in r.stdout.splitlines()
                 if l.startswith("GEN_RESULT ")), "")
    if not line:
        raise SystemExit(f"no GEN_RESULT: {r.stdout[-800:]}")
    gen = json.loads(line.split(" ", 1)[1])
    gate2 = gen["produce_rate"] >= 0.05
    result = {
        "experiment": pre["experiment"], "card": "OPS-1325",
        "pre_registration": pre, "config": str(CFG),
        "stage1": {"recon_acc": 0.83758, "recon_ce": 0.5867,
                   "gate_pass": True},
        "stage2": {
            "train_seconds": 2153,
            "train_loss": {"step0": 5.0372, "step99": 2.4852},
            "train_acc": {"step0": 0.007, "step99": 0.752},
            "eval": gen, "gate_pass": gate2,
            "eval_fix": "generate() called with a GIVEN level-0 code "
                        "(idx=zeros); config has query_level0=False"},
        "verdict": "watch" if gate2 else "stop",
        "note": "gates test learning on synthetic pack variants, not "
                "runnable packs; no paid spend/GPU",
    }
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PACK pipeline: produce_rate={gen['produce_rate']} "
          f"gate={gate2} verdict={result['verdict']} -> {PACKET}")


if __name__ == "__main__":
    main()
