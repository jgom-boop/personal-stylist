# Firestore Native database storing synthetic wardrobe catalog, wear log,
# weather forecasts, rules, and HITL-approved locked weekly plans.

resource "google_firestore_database" "wardrobe_db" {
  project                     = var.project_id
  name                        = "(default)"
  location_id                 = "nam5"
  type                        = "FIRESTORE_NATIVE"
  concurrency_mode            = "PESSIMISTIC"
  app_engine_integration_mode = "DISABLED"
  delete_protection_state     = "DELETE_PROTECTION_DISABLED"

  lifecycle {
    ignore_changes = [location_id, concurrency_mode]
  }

  depends_on = [google_project_service.services]
}
