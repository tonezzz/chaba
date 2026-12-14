#!/usr/bin/env python3
"""Apply the trained NCM pipeline to PACK TOKENS (two stages).

Data: 5400 augmented variants of 71 real pack.yml files (vocab 81 tokens),
440 held-out variants from excluded packs. All gates declared BEFORE training.

Stage 1 gate: VQ-VAE reconstruction token accuracy >= 0.50 on held-out.
Stage 2 gate: generated skeletons contain a produce token in >= 5% of cases.

CPU only, no paid spend, no GPU. Synthetic augmentation is disclosed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import torch
from omegaconf import OmegaConf

import run_trained_ncm as base

ROOT = base.ROOT
PY = base.PY
DATA = ROOT / "data-pack"
RUNS = ROOT / "runs" / "ncm-pack"
PACKET = ROOT / "packet-pack"
sys.path.insert(0, str(ROOT.parent))
import bestofk as b  # noqa: E402

GATES = {"stage1_recon_min": 0.50, "stage2_produce_rate_min": 0.05}
BUDGET = {"tok_updates": 250, "tok_batch": 64,
          "gen_updates": 100, "gen_batch": 64}
PRE_REG = {"experiment": "ncm-code-blocks-pipeline-on-pack-tokens",
           "card": "OPS-1325",
           "status": "declared before training",
           "data": "5400 augmented variants of 71 real packs; 440 heldout; "
                   "synthetic, not additional real packs",
           "gates": GATES, "budget": BUDGET,
           "paid_spend_usd": 0.0}


def make_config():
    cfg = OmegaConf.load(ROOT / "configs" / "sudoku-micro.yaml")
    cfg.tokenizer.pre_tokenizer = OmegaConf.create({
        "name": "pack", "vocab": str(DATA / "vocab.json")})
    v = cfg.tokenizer.vqvae
    v.context_length = 64
    v.in_vocab_size = 128
    v.vqvae_vocab_size = [128] * 12
    v.vector_quantizer_config.levels.manual_levels = [
        1, 2, 4, 6, 9, 13, 18, 24, 31, 38, 47, 64]
    m = cfg.model
    m.vocab_size = [128] * 11  # 12 levels minus level-0 when query_level0=False
    m.context_length = 96
    m.prefix_len = 2
    m.query_level0 = False
    m.predict_level0 = False
    m.prefix_pad_token_id = 127
    cfg.data.train = str(DATA / "pack_train.pt")
    cfg.data.eos_id = 126
    t = cfg.training.tokenizer
    t.updates, t.batch_size = BUDGET["tok_updates"], BUDGET["tok_batch"]
    t.log_every, t.save_every = 50, 50
    g = cfg.training.generator
    g.updates, g.batch_size = BUDGET["gen_updates"], BUDGET["gen_batch"]
    g.log_every, g.save_every = 25, 50
    cfg.out.dir = str(RUNS)
    path = ROOT / "configs" / "ncm-pack.yaml"
    OmegaConf.save(cfg, path)
    return path


def recon_eval(cfg_path):
    cmd = [str(PY), "eval_recon.py", "--config", str(cfg_path),
           "--ckpt", str(RUNS), "--data", str(DATA / "pack_heldout.pt")]
    r = __import__("subprocess").run(cmd, cwd=ROOT, capture_output=True,
                                     text=True, timeout=1800)
    if r.returncode:
        raise SystemExit(f"recon eval failed: {r.stderr[-500:]}")
    line = next((l for l in r.stdout.splitlines()
                 if l.startswith("RECON_RESULT ")), "")
    if not line:
        raise SystemExit(f"no RECON_RESULT: {r.stdout[-500:]}")
    return json.loads(line.split(" ", 1)[1])


def gen_eval(cfg_path):
    code = r'''
import json,sys,torch
from omegaconf import OmegaConf
sys.path.insert(0,'.')
from ncmthai.train_tokenizer import build_vqvae
from models.next_concept import NextConceptTransformer
cfg=OmegaConf.load(sys.argv[1]); dev='cpu'
v=build_vqvae(cfg)
sd=torch.load(sys.argv[2]+'/tokenizer.pt',map_location='cpu',weights_only=False)
v.load_state_dict(sd['model']); v.eval()
net=NextConceptTransformer(vqvae_local=v,config=cfg.model).to(dev)
sd=torch.load(sys.argv[2]+'/generator.pt',map_location='cpu',weights_only=False)
net.load_state_dict(sd['model']); net.eval()
names=json.load(open('data-pack/vocab.json'))
held=torch.load('data-pack/pack_heldout.pt',weights_only=False)['ids'][:100]
pids=torch.tensor([[126,127]]*len(held),dtype=torch.long)
with torch.no_grad():
    codes=net.generate(None,pids,temperature=0.0,top_k=0,top_p=1.0)
    _,zl=v.vq.idx_to_zhats(codes,return_zlevels=True)
    ids=v.decoder(zl[-1]).argmax(-1).tolist()
rate=0; f1s=[]
for gold,gen in zip(held.tolist(),ids):
    gs={names[i] for i in gold if i<len(names)}
    ps={names[i] for i in gen if i<len(names)}
    rate+=int(any(t.startswith('produce:') for t in ps))
    tp=len(gs&ps)
    f1s.append(2*tp/(len(gs)+len(ps)) if gs or ps else 1.0)
print('GEN_RESULT '+json.dumps({'produce_rate':round(rate/len(held),4),
      'mean_f1':round(sum(f1s)/len(f1s),4),'n':len(held)}))
'''
    r = __import__("subprocess").run(
        [str(PY), "-c", code, str(cfg_path), str(RUNS)], cwd=ROOT,
        capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise SystemExit(f"gen eval failed: {r.stderr[-700:]}")
    line = next((l for l in r.stdout.splitlines()
                 if l.startswith("GEN_RESULT ")), "")
    if not line:
        raise SystemExit(f"no GEN_RESULT: {r.stdout[-700:]}")
    return json.loads(line.split(" ", 1)[1])


def main():
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "pre-registration.json").write_text(
        json.dumps(PRE_REG, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("pre-registration written ->", PACKET, flush=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    cfg_path = make_config()

    sec1, tail1 = base.sh(["ncmthai.train_tokenizer", "--config",
                           str(cfg_path), "--device", "cpu"], timeout=10800)
    rec = recon_eval(cfg_path)
    s1_ok = rec["recon_acc"] >= GATES["stage1_recon_min"]
    result = {"experiment": PRE_REG["experiment"], "card": "OPS-1325",
              "pre_registration": PRE_REG, "config": str(cfg_path),
              "stage1": {"recon": rec, "gate_pass": s1_ok,
                         "seconds": sec1, "tail": tail1}}
    if not s1_ok:
        result.update(verdict="stop", note="Stage 1 gate failed; Stage 2 skipped")
    else:
        sec2, tail2 = base.sh(["ncmthai.train_generator", "--config",
                               str(cfg_path), "--device", "cpu"],
                              timeout=14400)
        gen = gen_eval(cfg_path)
        s2_ok = gen["produce_rate"] >= GATES["stage2_produce_rate_min"]
        result["stage2"] = {"seconds": sec2, "tail": tail2, "eval": gen,
                            "gate_pass": s2_ok}
        result.update(verdict="watch" if s2_ok else "stop",
                      note="pack-token pipeline; gates test learning, not "
                           "runnable packs")
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PACK NCM: stage1={rec['recon_acc']} pass={s1_ok} "
          f"verdict={result['verdict']} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
