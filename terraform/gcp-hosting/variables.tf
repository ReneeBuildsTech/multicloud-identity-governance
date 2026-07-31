variable "hosting_project_id" {
  description = "GCP project ID for hosting — this is reneebuilds-hosting-000000, NOT DENYLIST_ENTRY_28"
  default     = "reneebuilds-hosting-000000"
}

variable "region" {
  description = "GCP region"
  default     = "us-central1"
}

variable "bucket_name" {
  description = "Cloud Storage bucket name — must exactly match domain name for GCS hosting"
  default     = "reneebuilds.com"
}

variable "domain_name" {
  description = "Root domain name (without www)"
  default     = "reneebuilds.com"
}

variable "github_repo" {
  description = "GitHub repo in owner/name format — used in WIF attribute condition"
  default     = "ReneeBuildsTech/ReneeBuildsTech.github.io"
}

variable "cloudflare_zone_id" {
  description = "Cloudflare Zone ID for reneebuilds.com — retrieved from Secrets Manager"
  sensitive   = true
}

variable "cloudflare_api_token" {
  description = "Cloudflare API token with DNS edit + zone-level ruleset permissions — retrieved from Secrets Manager"
  sensitive   = true
}
