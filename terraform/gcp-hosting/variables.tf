variable "hosting_project_id" {
  description = "GCP project ID for hosting — a separate project from the lab/reconciliation-engine project (see ADR-005). Set in terraform.tfvars."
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
