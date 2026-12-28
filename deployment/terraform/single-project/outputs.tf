# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

output "app_sa_email" {
  description = "Application service account email (alias for deploy commands)"
  value       = google_service_account.app_sa.email
}

output "app_service_account_email" {
  description = "Application service account email"
  value       = google_service_account.app_sa.email
}

output "firestore_database_name" {
  description = "Provisioned Firestore database resource name"
  value       = google_firestore_database.wardrobe_db.name
}

output "secret_manager_secret_id" {
  description = "Secret Manager secret ID for Personal Stylist config"
  value       = google_secret_manager_secret.stylist_config.secret_id
}

output "logs_bucket_name" {
  description = "Logs storage bucket name"
  value       = google_storage_bucket.logs_data_bucket.name
}
