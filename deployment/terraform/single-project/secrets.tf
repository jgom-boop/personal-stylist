# Secret Manager container and least-privilege IAM bindings.
# Populate secret versions outside Terraform (e.g., via gcloud secrets versions add).

resource "google_secret_manager_secret" "stylist_config" {
  project   = var.project_id
  secret_id = "${var.project_name}-config"

  replication {
    auto {}
  }

  depends_on = [google_project_service.services]
}

resource "google_secret_manager_secret_iam_member" "app_sa_accessor" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.stylist_config.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.app_sa.email}"
}

resource "google_secret_manager_secret_iam_member" "vertex_sa_accessor" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.stylist_config.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_project_service_identity.vertex_sa.member
}
