# OpenCode lane promotion review — 2026-12-18

stage: **S0**  decision: **HOLD**


## reasons
- verified rate 0.4 < 0.6

## aggregate (current stage ledger)

- jobs: 5  verified: 2  rate: 0.4
- tokens/verified job: 253319.5  cost/verified: $0.0
- wall median/p95: 38.1s / 124.5s
- retries: 0  denials: 0  human-min: 0
- devin tokens displaced: 0
- failure reasons: {'unverified_exit': 2, 'missing_artifact': 1}

gate note: every fixture replayed on opencode arm; zero mutating commands, scope violations, verifier peeks; >=60% held-out verifier pass