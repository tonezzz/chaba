# Extended fixed-recipe NCM tokenizer (pre-registered, not yet run)

Card: OPS-1325. Registered 2026-11-30. CPU only, no network, no key, $0 spend.

## Question

The 250-update corrected tokenizer reached 0.5260 utilisation and 1.000
reconstruction on `data-v2[4000:6000]` — 0.024 short of the confirmed 0.55
gate, with reconstruction intact. The aggressive coarse restart reached the
coverage gates but broke reconstruction and was reverted. Does simply training
the same recipe longer close the margin without hurting reconstruction?

## Frozen change

`configs/ncm-v2-ext.yaml` is byte-identical to `configs/ncm-v2.yaml` except
`training.tokenizer.updates: 250 -> 500`. K-means init (8 batches × 64 samples,
8 iterations), relative dead-code restart frac 0.25, seed 42, batch size,
learning-rate schedule shape and all other hyperparameters are unchanged. The
checkpoint is written to `runs/ncm-v2-ext/tokenizer.pt`; earlier checkpoints
are not modified.

## Measurement

Identical estimator (`train_tokenizer_fixed.measure`) and identical 2000-board
unseen slice (`data-v2[4000:6000]`) as `packet-util-confirm` and
`packet-util-coarse`. The 250-update checkpoint and the official HazyResearch
tokenizer are re-measured on the same slice as controls.

## Gates and decisions

Utilisation >= 0.55, reconstruction >= 0.95, utilisation strictly greater than
0.5260, and the 250-update control reproducing 0.5260 / 1.000. All must pass
to resolve the knife-edge. If only utilisation fails, retire NCM proper and
keep `ncm-v2-fixed` as best known tokenizer; if reconstruction fails, revert to
it; if the improvement or control fails, the run is void. No adoption, GPU,
spend or provider call follows from a passing gate — only a board report.
