terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.30"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

# Enable APIs needed for Vertex AI / Gemini workflows.
resource "google_project_service" "apis" {
  for_each = toset([
    "compute.googleapis.com",
    "aiplatform.googleapis.com",
    "storage.googleapis.com",
    "iam.googleapis.com",
    "serviceusage.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Service account for VM / training jobs.
resource "google_service_account" "gemini_ml" {
  account_id   = var.service_account_id
  display_name = "Gemini ML workload service account"
  project      = var.project_id

  depends_on = [google_project_service.apis]
}

resource "google_project_iam_member" "gemini_ml_roles" {
  for_each = toset([
    "roles/aiplatform.user",
    "roles/storage.objectAdmin",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
  ])

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.gemini_ml.email}"
}

# GCS bucket for fine-tuning datasets, artifacts, and outputs.
resource "google_storage_bucket" "gemini_data" {
  name                        = var.bucket_name
  location                    = var.region
  project                     = var.project_id
  uniform_bucket_level_access = true
  force_destroy               = var.bucket_force_destroy

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      age = 90
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.apis]
}

# Firewall: SSH to tagged GPU VMs. Narrow source_ranges in production.
resource "google_compute_firewall" "ssh_gemini_gpu" {
  name    = "${var.name_prefix}-allow-ssh"
  network = var.network
  project = var.project_id

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = var.ssh_source_ranges
  target_tags   = [var.ssh_tag]

  depends_on = [google_project_service.apis]
}

# GPU VM for fine-tuning / experimentation. For managed tuning, prefer
# Vertex AI jobs/endpoints; this VM is useful for custom training or notebooks.
resource "google_compute_instance" "gemini_gpu" {
  count        = var.create_gpu_vm ? 1 : 0
  name         = "${var.name_prefix}-gpu-01"
  machine_type = var.machine_type
  zone         = var.zone
  project      = var.project_id
  tags         = [var.ssh_tag, "gemini-gpu"]

  boot_disk {
    initialize_params {
      image = "${var.vm_image_project}/${var.vm_image_family}"
      size  = var.boot_disk_size_gb
      type  = var.boot_disk_type
    }
  }

  network_interface {
    network = var.network
    access_config {} # ephemeral external IP; remove for private-only
  }

  guest_accelerator {
    type  = var.gpu_type
    count = var.gpu_count
  }

  scheduling {
    on_host_maintenance = "TERMINATE"
    automatic_restart   = true
  }

  metadata = {
    install-nvidia-driver = "True"
    ssh-keys              = var.ssh_user != "" && var.ssh_public_key != "" ? "${var.ssh_user}:${var.ssh_public_key}" : null
  }

  service_account {
    email  = google_service_account.gemini_ml.email
    scopes = ["cloud-platform"]
  }

  labels = {
    managed_by = "terraform"
    purpose    = "gemini-finetune"
  }

  depends_on = [
    google_project_service.apis,
    google_project_iam_member.gemini_ml_roles,
  ]
}

# Optional: Vertex AI dataset resource placeholder pattern. Gemini tuning jobs
# are typically submitted via SDK/gcloud; keep infra declarative here and drive
# the tuning job from a pipeline or script.
#
# resource "google_vertex_ai_dataset" "gemini_tuning" {
#   display_name          = "${var.name_prefix}-tuning-dataset"
#   metadata_schema_uri   = "gs://google-cloud-aiplatform/schema/dataset/metadata/text_1.0.0.yaml"
#   region                = var.region
#   project               = var.project_id
#   labels = { managed_by = "terraform" }
#   depends_on = [google_project_service.apis]
# }
