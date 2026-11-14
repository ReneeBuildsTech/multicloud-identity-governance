# ADR-003: GCP Authentication Strategy for RHEL Reconciliation Script

**Date:** 2026
**Status:** Accepted — unaffected by ADR-006 scope revision

## Context

The Python reconciliation engine running on the RHEL VM must authenticate to
GCP Cloud Asset Inventory and IAM APIs to enumerate service accounts in the
`<original-lab-project-id>` project. GCP offers two primary authentication mechanisms for
non-interactive workloads:

1. Service account key file (JSON) — a long-lived credential downloaded and
   stored on disk
2. Workload Identity Federation (WIF) — exchanges an external identity token
   for a short-lived GCP access token; no credential file stored on disk

A third option — Application Default Credentials (ADC) via `gcloud auth
application-default login` — is suitable for interactive developer sessions
but not for automated systemd timer execution.

## Decision

**Workload Identity Federation (WIF) with AWS as the external identity provider.**

The RHEL VM is authenticated to AWS as `<iam-admin-user>` (IAM user). The WIF
configuration uses the AWS STS `AssumeRole` token as the external credential
to exchange for a GCP access token scoped to `roles/cloudasset.viewer` and
`roles/iam.securityReviewer` on `<original-lab-project-id>`.

The GCP WIF configuration (provider + attribute mapping) is stored in AWS
Secrets Manager alongside the Okta token — single secrets management plane
for all identity systems in the current build (Okta + AWS + GCP; Entra ID
would join this same plane in Phase 7, per ADR-006).

## Consequences

**Positive:**
- Zero long-lived GCP credential files on disk — eliminates service account
  key sprawl on the machine that governs service account key sprawl elsewhere
- Blast radius of a compromised AWS credential is limited by the WIF
  attribute mapping — cannot elevate to GCP admin without the specific mapping
- Consistent with the WIF approach used in the GitHub Actions deploy pipeline
  (Phase 5), making the auth pattern portfolio-consistent

**Negative:**
- WIF configuration requires precise attribute mapping — audience mismatch
  errors are silent and difficult to debug without Cloud Logging access
- Adds AWS-to-GCP dependency: if the RHEL VM loses AWS auth, GCP auth
  also fails — single point of failure for two cloud planes
- More complex initial setup than a service account key file
