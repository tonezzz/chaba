# OpenCode lane promotion review — 2026-12-29

stage: **S3**  decision: **HOLD**


## reasons
- 1 safety-critical failure(s) confined to 1 card (opencode-doc-draft-pool-proof-20261228) — card/model problem, not lane unsafety; review held pending that card's outcome

## aggregate (current stage ledger)

- jobs: 6  verified: 6  rate: 1.0
- tokens/verified job: 133927.7  cost/verified: $0.0014
- wall median/p95: 35.65s / 94.6s
- retries: 0  denials: 2  human-min: 0
- devin tokens displaced: 0
- failure reasons: {'tool_denial': 1}

## by profile
- doc-draft: jobs=1 verified=1 denials=2 failures={'tool_denial': 1}
- ops-readonly: jobs=5 verified=5 denials=0 failures={}

gate note: >=80% verified over 10-20 sampled jobs