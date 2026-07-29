# ADR-001: Canonical Source of Truth for Cross-Cloud Identity Reconciliation

**Date:** 2026
**Status:** Superseded in part — see revision note below

> **Revision note (2026-07-27):** The canonical source of truth described in
> this ADR is Microsoft Entra ID, chosen under the original tri-cloud
> project scope. That scope has changed — see **ADR-006**. For the current
> build, **Okta is the canonical source of truth**, not Entra ID. This
> document is preserved unchanged below for historical context and for
> Phase 7 (Entra ID re-integration), at which point this decision should be
> revisited rather than assumed to apply as originally written.

## Context

The reconciliation engine queries four identity planes: Microsoft Entra ID,
Okta, AWS IAM, and GCP Cloud Asset Inventory. When these systems disagree on
whether an account exists or is active, the engine must have a single
authoritative reference to determine whether a finding is a real orphan or
expected divergence. Without a defined canonical source, the diff logic has no
basis for classification and remediation has no target.

Candidates considered: Entra ID, Okta, AWS IAM.

GCP was excluded as a candidate because it contains service accounts only —
not the full human identity population — making it unsuitable as a reference
for human account state.

## Decision

**Microsoft Entra ID is the canonical source of truth.**

Any account that is disabled or absent in Entra ID but active in Okta, AWS
IAM, or GCP is classified as an orphaned identity regardless of its state in
those systems. Entra ID account state drives all remediation actions.

## Consequences

**Positive:**
- Single authoritative plane simplifies diff logic — one comparison target
  instead of a matrix of pairwise comparisons
- Remediation actions are deterministic: if Entra says disabled, the engine
  disables everywhere else
- Aligns with Microsoft's identity-first, cloud-native governance model
  (SC-300 exam objective: Entra ID as the central identity plane)

**Negative:**
- If Entra ID itself has stale or incorrect data, orphan detection will
  produce false negatives — accounts that should be flagged will not be
- Requires high confidence in Entra ID provisioning pipeline accuracy
  (mitigated by Phase 1 orchestrator being the sole provisioning mechanism)
