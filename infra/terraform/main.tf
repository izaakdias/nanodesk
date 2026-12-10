# Cloud Run deployment skeleton (roadmap week 5). Not applied yet.
terraform {
  required_providers {
    google = { source = "hashicorp/google", version = "~> 6.0" }
  }
}

variable "project_id" { type = string }
variable "region" {
  type    = string
  default = "southamerica-east1"
}
variable "image" { type = string }

provider "google" {
  project = var.project_id
  region  = var.region
}

resource "google_service_account" "api" {
  account_id   = "nanodesk-api"
  display_name = "nanodesk API (least privilege)"
}

resource "google_secret_manager_secret" "telegram_token" {
  secret_id = "nanodesk-telegram-bot-token"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "api_reads_token" {
  secret_id = google_secret_manager_secret.telegram_token.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"
}

resource "google_cloud_run_v2_service" "api" {
  name     = "nanodesk-api"
  location = var.region

  template {
    service_account = google_service_account.api.email
    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
    containers {
      image = var.image
      env {
        name = "NANODESK_TELEGRAM_BOT_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.telegram_token.secret_id
            version = "latest"
          }
        }
      }
    }
  }
}

output "url" { value = google_cloud_run_v2_service.api.uri }
