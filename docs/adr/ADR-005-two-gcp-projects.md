# ADR-005: Two GCP Projects vs. One for Hosting and Lab Workloads

**Date:** 2026
**Status:** Accepted — unaffected by ADR-006 scope revision

## Context

The GCP expansion adds two distinct workload categories:
1. Production hosting — `ReneeBuilds.com` static site, Cloud CDN, Cloud DNS
2. Lab IAM environment — synthetic service accounts for reconciliation testing

These could be placed in a single GCP project (simpler management) or
separated into two projects (cleaner IAM boundary).

## Decision

**Two GCP projects: `reneebuilds-hosting` and `<original-lab-project-id>`.**

## Consequences

**Positive:**
- Clean IAM boundary: the reconciliation service account's
  `roles/cloudasset.viewer` scope on `<original-lab-project-id>` cannot reach
  production hosting resources in `reneebuilds-hosting`
- Billing separation: production hosting costs tracked independently
  from lab resource usage
- Production infra is isolated from the deliberate drift simulation —
  the orphan-svc@ service account created in the lab project cannot
  affect the hosting project
- Mirrors enterprise practice: production and non-production workloads
  in separate GCP projects under a resource hierarchy

**Negative:**
- Two projects to manage instead of one — slightly more console navigation
- WIF configuration must be scoped per-project
- Cost: both projects use free-tier resources; no material cost difference


## Revision Note (2026-07-29)
`<original-lab-project-id>` deleted and replaced with `<gcp-project-id>` prior to Phase 4 build.
All Phase 4+ references to the lab project use the new project ID. Original
project ID is redacted throughout this record; not functionally relevant
going forward. Hosting project (`reneebuilds-hosting`) unaffected.