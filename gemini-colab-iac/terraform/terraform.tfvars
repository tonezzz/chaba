# Populated for gen-lang-client-0694401188 (us-central1/us-central1-a).
# terraform.tfvars is gitignored in most projects - keep secrets out of VCS.

project_id  = "gen-lang-client-0694401188"
region      = "us-central1"
zone        = "us-central1-a"
name_prefix = "gemini-ml"

# Must be globally unique.
bucket_name          = "gen-lang-client-0694401188-gemini-finetune"
bucket_force_destroy = false

# Narrow to your public IP/CIDR, e.g. ["203.0.113.10/32"]
ssh_source_ranges = ["0.0.0.0/0"]
ssh_user          = "ansible"
ssh_public_key    = "" # Set your SSH public key, e.g. "ssh-ed25519 AAAA... you@host"

# GPU VM - request quota before apply.
create_gpu_vm     = true
machine_type      = "g2-standard-8"
gpu_type          = "nvidia-l4"
gpu_count         = 1
boot_disk_size_gb = 200

# Deep Learning VM image (has CUDA/Python basics)
vm_image_project = "deeplearning-platform-release"
vm_image_family  = "pytorch-2-9-cu129-ubuntu-2204-nvidia-580"
