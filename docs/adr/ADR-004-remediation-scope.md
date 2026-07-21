# ADR-004: Automated Remediation Scope for Orphaned Account Findings

**Date:** 2026
**Status:** Accepted

## Context

The reconciliation engine detects orphaned accounts across four identity
planes. On detection, the engine can take one of three postures:

1. Alert only — publish to SNS and write to S3; no automated action
2. Partial remediation — act on one plane (e.g., suspend in Okta only)
3. Dual-plane remediation — act on all planes where the orphan is active

The choice has direct implications for blast radius (risk of incorrectly
deactivating an account that should be active) and governance completeness
(risk of leaving an orphan partially active).

## Decision

**Dual-plane automated remediation: Entra ID disable + Okta deactivate simultaneously.**

For `ORPHANED_ACCOUNT` findings where the account is disabled in Entra ID
but active in Okta:
- Graph API PATCH: `accountEnabled: false` (already disabled — confirms state)
- Okta API POST: `/api/v1/users/{id}/lifecycle/deactivate` (requires reactivation flow)

For `ABSENT_IN_ENTRA` findings (active in Okta/AWS with no Entra match):
- Okta: deactivate immediately
- AWS IAM: flag for manual review only — IAM user deletion is irreversible
  and may have resource ownership implications not visible to the engine

For GCP orphans (`ORPHANED_IN_GCP`):
- Flag for manual review only — service account deletion affects all
  resources authenticated with that identity
- Finding written to SQLite and S3; SNS alert fired; no automated action

Remediation before/after state captured in `remediation_log` SQLite table.

## Consequences

**Positive:**
- Closes the detection → response loop for the highest-risk finding type
- Dual-plane action prevents the "half-orphan" state (disabled in Entra,
  still active in Okta with a live session token)
- Manual review gates on AWS IAM and GCP prevent irreversible actions

**Negative:**
- Automated deactivation on Okta could disrupt a legitimate user if the
  Entra ID canonical source has incorrect data (mitigated by ADR-001
  requiring high confidence in the Entra provisioning pipeline)
- Dual-plane action in a single run doubles the API call surface — failure
  of one plane's action must not prevent the other from executing
  (implemented with independent try/except blocks per plane)
