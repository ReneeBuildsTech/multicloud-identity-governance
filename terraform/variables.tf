variable "shared_siem_bucket_name" {
  description = "Name of the shared S3 bucket owned by project-3-okta-siem-stage2's terraform state (ADR-008) — this project only reads it via a data source. Set in terraform.tfvars."
}
