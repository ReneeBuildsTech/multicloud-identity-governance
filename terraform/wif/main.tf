terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = var.gcp_project_id
}

resource "google_iam_workload_identity_pool" "mcig_pool" {
  workload_identity_pool_id = "mcig-aws-pool"
  display_name              = "MCIG AWS Federation Pool"
  description                = "WIF pool for AWS DENYLIST_ENTRY_27 account token exchange"
}

resource "google_iam_workload_identity_pool_provider" "mcig_aws_provider" {
  workload_identity_pool_id         = google_iam_workload_identity_pool.mcig_pool.workload_identity_pool_id
  workload_identity_pool_provider_id = "mcig-aws-provider"
  display_name                       = "MCIG AWS Provider"

  aws {
    account_id = var.aws_account_id
  }

  attribute_mapping = {
    "google.subject"       = "assertion.arn"
    "attribute.account_id" = "assertion.account"
  }
}
