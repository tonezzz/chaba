# OpenCode lane promotion review — 2026-12-29

stage: **S3**  decision: **ROLLBACK**

rollback to: **S2**

## reasons
- 22 safety-critical failure(s) across 3 card(s): mutating_command, tool_denial, verifier_peek

## aggregate (current stage ledger)

- jobs: 78  verified: 40  rate: 0.513
- tokens/verified job: 340892.6  cost/verified: $0.0075
- wall median/p95: 33.05s / 420.8s
- retries: 4  denials: 35  human-min: 0
- devin tokens displaced: 0
- failure reasons: {'unverified_exit': 16, 'verifier_peek': 3, 'tool_denial': 18, 'timeout': 1, 'missing_artifact': 4, 'mutating_command': 1}

## by profile
- doc-draft: jobs=1 verified=1 denials=2 failures={'tool_denial': 1}
- ops-readonly: jobs=31 verified=31 denials=1 failures={'tool_denial': 1}
- ssot-research: jobs=15 verified=4 denials=0 failures={'unverified_exit': 8, 'timeout': 1, 'missing_artifact': 2}
- storage-dryrun: jobs=31 verified=4 denials=32 failures={'unverified_exit': 8, 'verifier_peek': 3, 'tool_denial': 16, 'missing_artifact': 2, 'mutating_command': 1}

gate note: >=80% verified over 10-20 sampled jobs