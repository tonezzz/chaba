output "service_account_email" {
  description = "Service account email for Gemini/Vertex workloads"
  value       = google_service_account.gemini_ml.email
}

output "bucket_name" {
  description = "GCS bucket for datasets/artifacts"
  value       = google_storage_bucket.gemini_data.name
}

output "bucket_url" {
  description = "GCS bucket URL"
  value       = google_storage_bucket.gemini_data.url
}

output "gpu_vm_name" {
  description = "GPU VM name (if created)"
  value       = var.create_gpu_vm ? google_compute_instance.gemini_gpu[0].name : null
}

output "gpu_vm_external_ip" {
  description = "GPU VM external IP (if created)"
  value = var.create_gpu_vm ? try(
    google_compute_instance.gemini_gpu[0].network_interface[0].access_config[0].nat_ip,
    null
  ) : null
}

output "gpu_vm_self_link" {
  description = "GPU VM self link (if created)"
  value       = var.create_gpu_vm ? google_compute_instance.gemini_gpu[0].self_link : null
}
