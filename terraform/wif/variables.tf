variable "gcp_project_id" {
  description = "GCP project ID hosting the WIF pool — the lab/reconciliation-engine project (see ADR-005). Set in terraform.tfvars."
}

variable "aws_account_id" {
  description = "AWS account ID federated via WIF (the DENYLIST_ENTRY_27 account). Set in terraform.tfvars."
}
