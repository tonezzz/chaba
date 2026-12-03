---
title: "SSOT Closed-Loop Control Pane Architecture"
version: "1.0"
status: "implemented"
---

# SSOT Closed-Loop Control Pane

This document describes the architecture and operational flow of our Ansible-powered closed-loop control pane, bridging the gap between Single Source of Truth (SSOT) intent, real-world discovery, drift detection, remediation, and auto-tuning.

## 1. Architectural Overview

```
  [ 1. SSOT Intent ] ---> (Ansible Expected Config / YAML)
         ^                                    |
         | (Phase 4: SSOT Adjustment / PR)    v
         |                          [ 2. Real System Probe ]
         |                            (HTTP / Port / Service checks)
         |                                    |
         |                                    v
  [ 4. Auto-Tune ] <--- (Phase 3: Diff & Drift Detection) <-------+
```

Our control pane executes across four distinct phases orchestrated by a single master playbook (`ansible/playbooks/control-pane-eval.yml`):

- **Phase 1: SSOT Validation (`validate-ssot.yml`)**
  Loads and validates infrastructure definitions from `docs/ssot/infrastructure/services.ssot.yml`, enforcing schema compliance and structural integrity.

- **Phase 2: Real-World Probing (`probe-real-state.yml`)**
  Inspects the live environment by executing system facts gathering and querying live service health endpoints (e.g., HTTP 200 checks).

- **Phase 3: Drift Detection & Dry-Run (`dry-run-convergence.yml`)**
  Compares SSOT intent against real-world probe results, computes the diff, and reports discrepancies. In CI check mode, unexpected drift fails the build.

- **Phase 4: Convergence & Auto-Tuning (`apply-and-verify.yml`)**
  Invokes remediation (e.g., systemd service state reconciliation) or proposes automatic adjustments back into SSOT definitions.

---

## 2. Directory Layout

```text
infra/
├── .github/
│   └── workflows/
│       └── ssot-control-pane.yml        # CI/CD automated pipeline
├── docs/
│   └── ssot/
│       ├── infrastructure/
│       │   └── services.ssot.yml        # SSOT intent declarations
│       └── control-pane.md              # This documentation
└── ansible/
    ├── playbooks/
    │   └── control-pane-eval.yml        # Master control pane orchestrator
    └── tasks/
        ├── validate-ssot.yml            # Phase 1
        ├── probe-real-state.yml         # Phase 2
        ├── dry-run-convergence.yml      # Phase 3
        └── apply-and-verify.yml         # Phase 4
```

---

## 3. Operational Usage

### Manual Dry-Run / CI Evaluation
To run a read-only evaluation and check for drift across your services:
```bash
cd infra
ansible-playbook ansible/playbooks/control-pane-eval.yml --check --diff
```

### Manual Full Convergence
To force real remediation of drifted services and verify recovery:
```bash
cd infra
ansible-playbook ansible/playbooks/control-pane-eval.yml --diff
```
