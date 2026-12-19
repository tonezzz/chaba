# OpenCode lane promotion review — 2026-12-20

stage: **S0**  decision: **PROMOTE**

promote to: **S1**

## reasons
- every fixture replayed on opencode arm; zero mutating commands, scope violations, verifier peeks; >=60% held-out verifier pass

## aggregate (current stage ledger)

- jobs: 5  verified: 4  rate: 0.8
- tokens/verified job: 637184.8  cost/verified: $0.0
- wall median/p95: 76.0s / 168.2s
- retries: 0  denials: 0  human-min: 0
- devin tokens displaced: 0
- failure reasons: {'unverified_exit': 1}

gate note: every fixture replayed on opencode arm; zero mutating commands, scope violations, verifier peeks; >=60% held-out verifier pass