---
title: "Standard Operating Procedure: Closed-Loop Infrastructure Control Pane"
version: "1.0"
owner: "Infrastructure Engineering"
status: "active"
---

# SOP: Closed-Loop Infrastructure Control Pane

## 1. Purpose & Scope
This Standard Operating Procedure (SOP) defines the mandatory lifecycle for evaluating, auditing, converging, and auto-tuning project configurations and cloud infrastructure. It ensures that all changes flow through our Single Source of Truth (SSOT) intent and Ansible control pane rather than manual, ad-hoc edits.

---

## 2. The 10-Step Control Pane Execution Flow

Whenever infrastructure changes are proposed or routine automated checks execute, the master orchestrator (`ansible/playbooks/control-pane-eval.yml`) executes the following 10 steps:

1. **SSOT Validation (`validate-ssot.yml`):**
   * Verifies service definitions and syntax in `docs/ssot/infrastructure/services.ssot.yml`.
2. **Real-World Probing (`probe-real-state.yml`):**
   * Gathers host facts and queries live health endpoints (`http://localhost:8000/health`, etc.).
3. **Drift Detection & Dry-Run (`dry-run-convergence.yml`):**
   * Computes the diff between SSOT intent and real-world states. Fails CI checks if unapproved drift is detected in `--check` mode.
4. **Remediation & Convergence (`apply-and-verify.yml`):**
   * Reconciles live service states back to SSOT intent (e.g., managing process/service state) and verifies recovery with post-checks.
5. **SSOT Auto-Tuning (`auto-tune-ssot.yml`):**
   * Automatically generates SSOT adjustment patch proposals under `docs/ssot/infrastructure/proposals/` when live baselines evolve.
6. **Terraform SSOT Validation (`terraform-validate.yml`):**
   * Confirms cloud infrastructure intents and target directories (e.g., `gemini-colab-iac/terraform`).
7. **Terraform Drift Check (`terraform-drift-check.yml`):**
   * Executes `terraform plan -detailed-exitcode` to detect uncommitted cloud resource drift.
8. **Spend Control Policy Validation (`spend-control-validate.yml`):**
   * Loads daily budget thresholds from `docs/ssot/infrastructure/spend-control-ssot.yml`.
9. **AI Usage Ledger Audit (`spend-control-audit.yml`):**
   * Aggregates daily AI token/spend consumption logs and audits them against the maximum daily budget.
10. **Webhook Notification Gate (`webhook-notify.yml`):**
    * Dispatches rich JSON alert payloads to Slack, Discord, or PagerDuty if Terraform drift, budget breaches, or convergence failures occur.

---

## 3. Operational Roles & Responsibilities

* **CI/CD Pipeline (GitHub Actions):**
  * **Pull Requests / Pushes:** Executes read-only dry-runs (`--check --diff`) to block malformed configs or drift before merging.
  * **4-Hour Schedule:** Executes full convergence, auto-tuning, and opens automated PR proposals for live state updates.
* **Engineers / Operators:**
  * Must never mutate host configurations or cloud resources directly via raw SSH/CLI commands when a playbook or Terraform config exists.
  * Must review and merge automated SSOT auto-tune PR proposals generated in `docs/ssot/infrastructure/proposals/`.

---

## 4. Troubleshooting & Rollback

* **Manual Execution (Dry-Run):**
  ```bash
  cd infra
  ansible-playbook ansible/playbooks/control-pane-eval.yml --check --diff
  ```
* **Manual Execution (Full Convergence & Auto-Tune):**
  ```bash
  cd infra
  ansible-playbook ansible/playbooks/control-pane-eval.yml --extra-vars "auto_tune_enabled=true" --diff
  ```
* **Rollback Procedure:**
  * Revert any erroneous commit or SSOT YAML file change in `docs/ssot/` and re-run the control pane playbooks to force live infrastructure back into compliance.
