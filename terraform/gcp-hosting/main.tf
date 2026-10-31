terraform {
  # S3 remote backend — state stored in shared data lake bucket
  # Consistent with the Phase 4.2 WIF Terraform pattern; state is
  # recoverable if the VM is lost
  #
  # Backend blocks can't reference variables, so bucket/key/region come from
  # a partial config file instead: `terraform init -backend-config=backend.hcl`
  # (backend.hcl is gitignored — copy backend.hcl.example and fill in real
  # values).
  backend "s3" {}

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}

provider "google" {
  project = var.hosting_project_id
  region  = var.region
}

# Cloudflare provider — the token comes from the Terraform variable
# cloudflare_api_token, supplied at apply time (for example TF_VAR_cloudflare_api_token)
# and is retrieved from AWS Secrets Manager in the pre-Terraform setup block below
provider "cloudflare" {
  api_token = var.cloudflare_api_token
}

# ── Cloudflare SSL/TLS mode ────────────────────────────────────────────────────
# GCS custom-domain static website hosting has no native HTTPS support of its
# own for custom (non-Google) domains. "Full" mode resolves this without any
# encryption tradeoff: Cloudflare terminates HTTPS at the edge with its own
# certificate for the client-facing leg, and — because "Full" (unlike "Full
# Strict") validates only that the origin presents *a* valid certificate, not
# that it matches the requested hostname — the Cloudflare→GCS backend hop is
# also encrypted, using GCS's own valid certificate for its multi-tenant
# storage.googleapis.com endpoint. Genuinely end-to-end encrypted, no
# risk-acceptance tradeoff needed. (An earlier draft of this resource used
# "flexible," based on an incorrect assumption that GCS had no certificate to
# negotiate on that hop at all — corrected after live testing showed "full"
# working correctly.)
resource "cloudflare_zone_settings_override" "ssl_mode" {
  zone_id = var.cloudflare_zone_id
  settings {
    ssl = "full"
  }
}

# ── Standard resource labels — applied to every taggable resource below ───────
locals {
  standard_labels = {
    project    = "mcig"
    phase      = "5"
    managed_by = "terraform"
  }
}

# ── GCP Resources ─────────────────────────────────────────────────────────────

# Cloud Storage bucket for static site hosting
# Bucket name must exactly match the domain for GCS website hosting
resource "google_storage_bucket" "site" {
  name                        = var.bucket_name
  location                    = "US"
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true

  # Guardrail: object versioning for recovery from bad deploys or accidental
  # deletes
  #
  # NOTE: public_access_prevention = "enforced" is deliberately NOT set here.
  # This bucket must stay publicly readable (see allUsers binding below) for
  # GCS static website hosting to function at all.
  versioning {
    enabled = true
  }

  website {
    main_page_suffix = "index.html"
    not_found_page   = "404.html"
  }

  labels = local.standard_labels
}

# Make bucket publicly readable — required for static website hosting
resource "google_storage_bucket_iam_member" "public_read" {
  bucket = google_storage_bucket.site.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

# Workload Identity Pool for GitHub Actions
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github-actions-pool"
  display_name              = "GitHub Actions Pool"
  description               = "WIF pool for keyless GitHub Actions deployments"
  project                   = var.hosting_project_id
}

# WIF Provider — maps GitHub OIDC tokens to GCP identities
resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-provider"
  display_name                       = "GitHub OIDC Provider"
  project                            = var.hosting_project_id

  oidc {
    # GitHub's OIDC issuer URL — do not change
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.actor"      = "assertion.actor"
    "attribute.repository" = "assertion.repository"
    # ref included so branch can be asserted below, not just repo
    "attribute.ref"        = "assertion.ref"
  }

  # Token exchange rejected unless it comes from this exact repo AND main
  attribute_condition = "assertion.repository == '${var.github_repo}' && assertion.ref == 'refs/heads/main'"
}

# Service account that GitHub Actions impersonates via WIF
resource "google_service_account" "github_deploy" {
  account_id   = "github-deploy"
  display_name = "GitHub Actions Deploy SA"
  description  = "Impersonated by GitHub Actions via WIF — scoped to hosting bucket only"
  project      = var.hosting_project_id
  # NOTE: if this provider version rejects `labels` on google_service_account,
  # drop this block — bucket-level labeling above already covers cost
  # allocation for this resource group.
  # labels     = local.standard_labels
}

# Allow the WIF provider to impersonate the deploy SA
resource "google_service_account_iam_binding" "wif_binding" {
  service_account_id = google_service_account.github_deploy.name
  role               = "roles/iam.workloadIdentityUser"

  members = [
    "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repo}"
  ]
}

# Allow the WIF principal to generate short-lived access tokens for the
# deploy SA — separate from workloadIdentityUser above; required by the
# upload-cloud-storage action's token-generation flow, not just STS exchange
resource "google_service_account_iam_binding" "wif_token_creator" {
  service_account_id = google_service_account.github_deploy.name
  role                = "roles/iam.serviceAccountTokenCreator"

  members = [
    "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repo}"
  ]
}

# Grant deploy SA write access to the hosting bucket only — least privilege
resource "google_storage_bucket_iam_member" "deploy_write" {
  bucket = google_storage_bucket.site.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.github_deploy.email}"
}

# ── Cloudflare DNS ─────────────────────────────────────────────────────────────
# proxied = true (orange cloud) on both records below — required for the
# ssl_mode "full" setting above to take effect and for the security-headers
# ruleset to be reachable. See ssl_mode's comment for why this is safe:
# the Cloudflare→GCS hop stays encrypted via GCS's own certificate.

resource "cloudflare_record" "site_cname" {
  zone_id = var.cloudflare_zone_id
  name    = var.domain_name
  content = "c.storage.googleapis.com"
  type    = "CNAME"
  ttl     = 1
  # proxied = true: required both for HTTPS on this custom domain (GCS has
  # none natively) and to make the security-headers ruleset reachable.
  # See ssl_mode resource above for the full rationale/tradeoff.
  proxied = true
}

# www subdomain CNAME
resource "cloudflare_record" "www_cname" {
  zone_id = var.cloudflare_zone_id
  name    = "www"
  content = "c.storage.googleapis.com"
  type    = "CNAME"
  ttl     = 1
  proxied = true
}

# ── Cloudflare security headers ────────────────────────────────────────────────
# Page Rules cannot inject response headers directly and are being phased out
# in favor of Transform Rules / Response Header Modification. Verify current
# syntax against Cloudflare's docs before applying.
resource "cloudflare_ruleset" "security_headers" {
  zone_id = var.cloudflare_zone_id
  name    = "mcig-security-headers"
  kind    = "zone"
  phase   = "http_response_headers_transform"

  rules {
    action = "rewrite"
    action_parameters {
      headers {
        name      = "Content-Security-Policy"
        operation = "set"
        value     = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; script-src 'self' https://static.cloudflareinsights.com"
      }
      headers {
        name      = "Strict-Transport-Security"
        operation = "set"
        value     = "max-age=31536000; includeSubDomains; preload"
      }
      headers {
        name      = "X-Content-Type-Options"
        operation = "set"
        value     = "nosniff"
      }
    }
    expression  = "true"
    description = "Baseline security headers for reneebuilds.com"
  }
}

# ── Outputs ───────────────────────────────────────────────────────────────────

output "wif_provider_name" {
  value       = google_iam_workload_identity_pool_provider.github.name
  description = "WIF provider resource name — used in GitHub Actions workflow"
}

output "deploy_sa_email" {
  value       = google_service_account.github_deploy.email
  description = "Deploy service account email — used in GitHub Actions workflow"
}

output "bucket_name" {
  value       = google_storage_bucket.site.name
  description = "Cloud Storage bucket name for site assets"
}

output "site_cname_value" {
  value       = cloudflare_record.site_cname.content
  description = "CNAME value pointing reneebuilds.com to GCP Cloud Storage"
}
