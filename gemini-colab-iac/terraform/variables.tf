variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region for regional resources"
  type        = string
  default     = "us-central1"
}

variable "zone" {
  description = "GCP zone for zonal resources (GPU VM)"
  type        = string
  default     = "us-central1-a"
}

variable "name_prefix" {
  description = "Prefix for resource names"
  type        = string
  default     = "gemini-ml"
}

variable "service_account_id" {
  description = "Service account account_id"
  type        = string
  default     = "gemini-ml-sa"
}

variable "bucket_name" {
  description = "GCS bucket for datasets/artifacts (must be globally unique)"
  type        = string
}

variable "bucket_force_destroy" {
  description = "Allow Terraform to delete bucket with objects (use false in production)"
  type        = bool
  default     = false
}

variable "network" {
  description = "VPC network name or self_link"
  type        = string
  default     = "default"
}

variable "ssh_source_ranges" {
  description = "CIDRs allowed to SSH; narrow to your IP in production"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "ssh_tag" {
  description = "Network tag for SSH firewall targeting"
  type        = string
  default     = "ssh"
}

variable "ssh_user" {
  description = "Linux username for SSH metadata key"
  type        = string
  default     = ""
}

variable "ssh_public_key" {
  description = "SSH public key content (e.g. ssh-ed25519 AAAA...)"
  type        = string
  default     = ""
}

variable "create_gpu_vm" {
  description = "Whether to create the GPU VM"
  type        = bool
  default     = true
}

variable "machine_type" {
  description = "GCE machine type"
  type        = string
  default     = "n1-standard-8"
}

variable "vm_image_project" {
  description = "Image project for boot disk"
  type        = string
  default     = "deeplearning-platform-release"
}

variable "vm_image_family" {
  description = "Image family for boot disk"
  type        = string
  default     = "pytorch-latest-gpu"
}

variable "boot_disk_size_gb" {
  description = "Boot disk size in GB"
  type        = number
  default     = 200
}

variable "boot_disk_type" {
  description = "Boot disk type"
  type        = string
  default     = "pd-balanced"
}

variable "gpu_type" {
  description = "GPU accelerator type; request quota first"
  type        = string
  default     = "nvidia-tesla-t4"
}

variable "gpu_count" {
  description = "Number of GPUs"
  type        = number
  default     = 1
}
