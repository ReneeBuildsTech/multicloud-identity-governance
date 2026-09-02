# ADR-004: Automated Remediation Scope for Orphaned Account Findings

**Date:** 2026
**Status:** Revised for current build — see note below

> **Revision note (2026-07-28):** The original decision below assumed
> Microsoft Entra ID as canonical source with dual-plane Entra+Okta
> remediation. Per ADR-006, Entra ID is deferred to Phase 7 and Okta is now
> canonical (ADR-001, as revised). **For the current build: automated
> remediation is Okta deactivation only.** AWS IAM and GCP findings remain
> manual-review-only, as originally decided — that part is unchanged. See
> also **ADR-007** for the remediation circuit breaker added on top of this
> scope during the Phase 6.5 hardening pass.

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

**Original decision (Entra + Okta dual-plane, Phase 7 reference only):**

For `ORPHANED_ACCOUNT` findings where the account is disabled in Entra ID
but active in Okta:
- Graph API PATCH: `accountEnabled: false` (already disabled — confirms state)
- Okta API POST: `/api/v1/users/{id}/lifecycle/deactivate` (requires reactivation flow)

**Current build decision (Okta canonical, per ADR-001/006):**

For `ORPHANED_ACCOUNT` findings where the account is active in AWS or GCP
but absent/disabled in Okta:
- Okta API POST: `/api/v1/users/{id}/lifecycle/deactivate`
- This is the sole automated remediation action in the current build

For AWS and GCP findings (unchanged from original decision):
- AWS IAM: flag for manual review only — IAM user deletion is irreversible
  and may have resource ownership implications not visible to the engine
- GCP (`ORPHANED_IN_GCP`, `GCP_SA_KEY_SPRAWL`): flag for manual review only —
  service account deletion affects all resources authenticated with that
  identity

Remediation before/after state captured in `remediation_log` SQLite table,
subject to the circuit breaker threshold defined in ADR-007.

## Consequences

**Positive:**
- Closes the detection → response loop for the Okta plane, the current
  build's canonical source
- Manual review gates on AWS IAM and GCP prevent irreversible actions
- Simpler single-plane remediation logic than the original dual-plane design
  — fewer independent API calls per finding, smaller failure surface

**Negative:**
- Without Entra ID in the loop, there's no second plane to cross-check
  Okta's deactivation against in the current build — Okta's own data
  quality is now the sole determinant of remediation correctness (mitigated
  by ADR-001's requirement for high confidence in the canonical source)
- Automated deactivation on Okta could disrupt a legitimate user if Okta
  itself has incorrect data
- Reintroducing Entra ID in Phase 7 will require deciding whether to restore
  dual-plane remediation or keep Okta-only with Entra ID as a
  manual-review-only plane like AWS/GCP currently are — not decided yet,
  revisit at that time

## Revision Note (2026-08-25)

**This ADR's "Okta deactivation is the sole automated remediation action"
statement (above) is now stale against the real code, and was found stale
during the ITDR Wave closing documentation pass, not corrected at the
time it drifted.** `scripts/remediate.py`'s actual `AUTO_REMEDIATE_TYPES`
contains only `{"INACTIVE_CREDENTIAL"}` (AWS access-key deletion);
`ORPHANED_ACCOUNT` is in `ALERT_ONLY_TYPES` alongside `MISSING_MFA`,
`GCP_SA_KEY_SPRAWL`, and `IDENTITY_MAP_DRIFT` — no Okta deactivation call
exists anywhere in the current codebase. When or why this diverged from
the decision above was not investigated as part of this pass; flagging
the drift itself, not its cause. `README.md`'s Component Breakdown
reflects the real code's remediation posture, not this ADR's original
text — a future reader who opens this ADR directly rather than the
README should not assume the Okta-deactivation behavior described above
is still accurate.
