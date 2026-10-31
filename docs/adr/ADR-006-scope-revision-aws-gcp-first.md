# ADR-006: Scope Revision — AWS + GCP First, Entra ID Deferred to Future Phase

**Date:** 2026-07-27
**Status:** Accepted

## Context

The original project design targeted three identity/cloud planes simultaneously:
Microsoft Entra ID, AWS, and GCP, provisioned in parallel from Phase 0 onward.
Six days were spent attempting Azure tenant creation, blocked by an
undocumented, since-confirmed Microsoft policy requiring a paid (non-trial)
Entra ID P1/P2 license to create an additional tenant on an existing account —
compounded by free-trial fraud-detection eligibility checks blocking clean
account recreation, and a "consumer account without business presence" gate
blocking direct license purchase as a workaround.

All non-Azure-dependent Phase 0 work (project scaffold, AWS pre-flight, GCP
pre-flight, GCP project creation, Cloudflare tunnel prep, git init, ADRs,
evidence logging, session tooling) was completed successfully and remains
fully valid regardless of Azure's status.

The reconciliation engine's core architecture (ADR-001 through ADR-005) does
not hardcode a three-plane assumption. ADR-001 specifically frames the
canonical source of truth as a designated reference plane, not something
tied to a specific identity provider by necessity.

## Decision

**Build and ship the reconciliation engine against AWS + GCP first.**
Microsoft Entra ID integration is deferred to a documented future phase
(Phase 7), not abandoned. The project is reframed from "tri-cloud" to
"multi-cloud" to avoid overclaiming scope in its current state, and to avoid
requiring a rewrite when/if Entra ID is added later.

Concretely, for the initial build:
- **Canonical source of truth** (per ADR-001) becomes **Okta**, not Entra ID —
  Okta remains the human-identity system of record; AWS IAM and GCP service
  accounts are reconciled against it
- **Phase 1** (B2B guest governance, Access Reviews) and **Phase 2** (PIM,
  just-in-time elevation) are deferred along with Entra ID, since both are
  Entra-native governance features with no direct AWS/GCP equivalent worth
  substituting
- **Phase 3** (Conditional Access, Identity Protection, risky sign-in
  simulation) is deferred for the same reason
- **Phase 4** (drift detection, remediation, SIEM integration) proceeds
  against Okta + AWS IAM + GCP — this was always designed as a 4-plane
  reconciliation and functions correctly as a 3-plane one
- **Phase 5** (GCP hosting, Cloudflare, Terraform, WIF-based GitHub Actions
  deploy) proceeds unchanged — zero Entra dependency
- **Phase 6** (cross-cloud data lake, Athena federated queries) proceeds
  unchanged

## Consequences

**Positive:**
- Eliminates dependency on an unresponsive third-party support process and an
  undocumented platform policy outside the project's control
- All Phase 0 work already completed (10 of 17 original steps) remains fully
  reusable — zero wasted effort
- Ships a complete, demonstrable multi-cloud identity governance project on a
  realistic timeline
- The eventual Entra ID addition becomes a stronger portfolio narrative than
  a clean initial build: it demonstrates the ability to extend a working
  system's identity-plane abstraction without a rewrite, rather than only
  the ability to build from a blank slate
- Does not require SC-300 certification alignment to have portfolio value —
  the reconciliation engine, ADR discipline, and evidence-driven build
  process are the load-bearing skills being demonstrated, not Microsoft
  product familiarity specifically

**Negative:**
- Loses direct SC-300 exam-objective alignment (PIM, Conditional Access,
  Access Reviews, B2B guest lifecycle) for this build. If SC-300
  certification remains a goal independent of this project, that path is
  unaffected by this decision — it would need to be pursued separately
- Downstream repos (`okta-siem-stage2`, `iam-auditor-ai`) that already
  cross-reference this project's "tri-cloud scope" need their README
  references updated to avoid overstating current scope
- `THREAT_MODEL.md`'s Azure-specific threat vectors need to be moved to a
  clearly marked future-phase section rather than removed, to preserve the
  existing analysis for when Phase 7 begins

  > **Correction (2026-10-31):** `THREAT_MODEL.md` is not in this repository.

## Naming

The project is renamed from `entra-multicloud-governance` to
`multicloud-identity-governance` (repo slug), displayed in documentation and
portfolio headers as **"Multicloud Identity Governance & Entitlement
Engine"**. This removes any implied Microsoft-specific dependency from the
name itself, independent of whether Phase 7 (Entra ID) is ever built. The
local working directory is renamed from `~/sc300-multicloud` to
`~/multicloud-identity-governance` to match, with no code changes required —
`record_demo.sh` and `session_start.sh` resolve their own path via
`BASH_SOURCE` rather than a hardcoded directory name.

## Future Phase 7 (not yet scheduled)

When Entra ID access is viable (new clean account, or Microsoft resolves the
license-purchase gate on the existing one):
- Add Entra ID as a fourth identity plane to the existing reconciliation
  engine's diff logic — extension, not rewrite
- Restore original Phase 0–3 steps (tenant, App Registration, PIM,
  Conditional Access, B2B guests) as documented in
  `SC300_Multicloud_Walkthrough_v3.md`, which remains valid reference
  material for this future work

  > **Correction (2026-10-31):** `SC300_Multicloud_Walkthrough_v3.md` is not part of this repository.
- Re-promote canonical source of truth from Okta back to Entra ID per the
  original ADR-001 rationale, or explicitly decide to keep Okta as canonical
  and treat Entra ID as a reconciled plane like AWS/GCP — this decision
  should be revisited at that time, not assumed
