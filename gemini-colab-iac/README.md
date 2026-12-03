# Gemini / Colab IaC Starters

Starter infrastructure-as-code for **GCP GPU VM provisioning** and **Gemini/Vertex AI environment setup**. Two approaches are provided:

| Path | Tool | Best for |
|------|------|----------|
| `ansible/` | Ansible + `google.cloud` collection | Host configuration, package install, repeatable VM setup, idempotent ops |
| `terraform/` | Terraform + `google` provider | Declarative GCP infrastructure, state management, Vertex AI resources |

## When to use which

- **Terraform first** for GCP resources: projects/APIs, service accounts, networks, VM instances, Vertex AI endpoints, GCS buckets. It tracks state and handles create/update/destroy cleanly.
- **Ansible second** for what runs *on* the VM: NVIDIA drivers, Python/venv, pip packages, gcloud/ADC config, systemd services, notebook runtime.
- **Both together** is common: Terraform provisions infra, outputs IPs/SA details; Ansible consumes them for host configuration.

## Prerequisites

- GCP project with billing enabled
- `gcloud` CLI authenticated (`gcloud auth application-default login` for local dev)
- A service account key or ADC with permissions: Compute Admin, Service Account User, Vertex AI User, Storage Admin (narrow in production)
- Ansible >= 2.15 / Terraform >= 1.5

## Quick start

### Ansible

```bash
cd ansible
python3 -m pip install ansible
ansible-galaxy collection install -r collections/requirements.yml

cp group_vars/all.yml.example group_vars/all.yml
# Edit group_vars/all.yml: project, zone, service_account_file, ssh keys

# Dry run
ansible-playbook playbooks/provision-gpu-vm.yml --check

# Provision
ansible-playbook playbooks/provision-gpu-vm.yml

# After VM is up, add it to inventory and configure
ansible-playbook playbooks/setup-gemini-env.yml -i inventory/gcp.yml
```

### Terraform

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars

terraform init
terraform plan
terraform apply
```

## Notes

- **Colab** has no stable official infrastructure API; Ansible/Terraform manage the *surrounding* GCP infra, not Colab notebooks directly. For notebook automation, consider `papermill`, Vertex AI Workbench, or Colab Enterprise.
- **Gemini fine-tuning** is a Vertex AI API workflow. Terraform manages the supporting infra (APIs, IAM, GCS bucket, endpoints); the tuning job itself is usually submitted via Python SDK/`gcloud`/pipeline.
- GPU quotas must be requested in the GCP project/region before provisioning GPU instances.
- These are starters - review IAM, firewall, disk encryption, and cost controls before production use.
