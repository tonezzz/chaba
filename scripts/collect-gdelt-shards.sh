#!/usr/bin/env bash
# Collect GDELT fetch results from all shard hosts into the worktree.
# Pulls raw/*.json caches + cand.jsonl, merges normalized candidates
# into data/news_candidates.jsonl (idempotent — URL/cid/title dedupe).
set -u
cd "$(dirname "$0")/.."
EXP=experiments/fdi-sector-impact
RAW=$EXP/data/gdelt_raw
mkdir -p "$RAW"
for h in idc03 mn01 con01 idc02 tony-omen; do
  scp -o BatchMode=yes -o ConnectTimeout=8 -q \
      "$h:/tmp/gdelt_run/cand.jsonl" "$EXP/data/gdelt_cand_$h.jsonl" \
      2>/dev/null || true
  # raw cache keys are content hashes — disjoint shards can't collide,
  # so flattening into one dir is safe
  scp -o BatchMode=yes -o ConnectTimeout=8 -q \
      "$h:/tmp/gdelt_run/raw/*.json" "$RAW/" \
      2>/dev/null || true
done
# local shard writes straight into the worktree already
python3 "$EXP/research/gdelt_harvest_raw.py" \
    --rawdir "$RAW" --plan "$EXP/data/gdelt_plan.jsonl" \
    --out "$EXP/data/gdelt_harvested.jsonl"
python3 "$EXP/research/gdelt_event_backfill.py" --merge \
    --src "$EXP/data/gdelt_harvested.jsonl" \
          "$EXP/data/gdelt_candidates.jsonl" \
          "$EXP"/data/gdelt_cand_*.jsonl
