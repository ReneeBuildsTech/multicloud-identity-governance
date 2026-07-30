# Build Log — Multicloud Identity Governance & Entitlement Engine

Chronological record of the build process. Complements the ADRs (which
capture *decisions*, not sequence) and the Handoff Summary (which captures
*current state*, not history). This document is raw source material for
the eventual blog post series, particularly the "derailment" post.

---

## Day 1–2 — Azure Tenant Creation Attempt

- Began Phase 0 under original tri-cloud scope (Okta + AWS + Entra ID + GCP)
- Azure Free Trial signed up; subscription showed Active/Owner but Cost
  Management displayed "You don't have permission to view credits"
- Entra tenant creation Subscription picker would not populate; "update
  subscription filter" dialog looped without resolving
- Filed Microsoft support ticket — no response received for the full
  duration of the issue (6+ days)

## Day 2–3 — Diagnostic Elimination

- Full sign-out, cache clear, re-authentication in clean sessions — no change
- Tested across 3 separate browsers (Chrome, Edge, a second Chromium
  browser) — ruled out client-side/session cause entirely
- Cost Management "Not available" issue resolved on its own after ~2 days,
  unrelated to the tenant creation blocker (mentioned here because it's a
  good demonstration that not every symptom shares a root cause)
- PIM / role-activation theory investigated and ruled out — tenant is Entra
  Free tier, where PIM's eligible/active role model doesn't apply;
  "My roles" table was correctly blank

## Day 3–4 — Root Cause Identified

- Microsoft Copilot support chat confirmed the subscription
  (`DENYLIST_ENTRY_25`) was `Enabled` on the backend —
  ruled out a stale/broken subscription
- An in-portal notice surfaced: *"Customers must own a paid license to
  create Microsoft Entra Workforce tenant"* — this was the actual root
  cause. Confirmed via research: Microsoft requires a paid (non-trial)
  Entra ID P1/P2 license to create an additional tenant on an existing
  account, an anti-abuse policy change, not a bug

## Day 4–5 — Workaround Attempts

- Fresh-account signup attempted (`azure.microsoft.com/free`, new email
  alias) to sidestep the "additional tenant" restriction — failed, Microsoft's
  signup validation now rejects `+alias` email formats
- Second fresh-account attempt with a genuinely different email, same
  phone/card as the original account — failed with "not eligible for a free
  account." Confirmed: free trial eligibility checks card and phone number,
  not just email
- Considered Microsoft 365 Business Standard trial — ruled out, doesn't
  include Entra ID P1 (only Business Premium does, and even that would
  likely fail the same trial-license gate)
- Attempted Pay-As-You-Go upgrade + direct Entra ID P1 purchase — hit
  "Login is not supported for consumer users without business presence"
  across multiple purchase paths (`admin.cloud.microsoft`, Org Settings,
  Azure Portal Entra ID Licenses) — a second, separate gate: the account is
  flagged consumer/personal with no "business presence," blocking access to
  license-purchase UI entirely

## Day 5–6 — Decision Point

- Original Microsoft account abandoned — nothing else was tied to it,
  created solely for this project
- Plan made to close the account entirely (`account.microsoft.com` → Close
  account) and attempt a genuinely clean signup with new email, phone,
  card, and device — full identity-signal separation
- Considered dropping Azure/SC-300 entirely in favor of an AWS+GCP-only
  project scope

## Day 6 — Scope Decision

- **Decision: build AWS + GCP first. Defer Microsoft Entra ID to a
  documented future Phase 7.** Full reasoning captured in ADR-006.
- Reasoning: the project's core engineering contribution (reconciliation
  logic, ADR discipline, cross-cloud auth strategy) doesn't require Entra
  ID specifically to demonstrate; SC-300 alignment was a bonus framing, not
  the load-bearing value; six days spent fighting a platform's onboarding
  flow is not a good trade for a portfolio piece meant to demonstrate
  engineering judgment
- All 10 non-Azure-dependent Phase 0 steps (already completed under the
  original scope) confirmed to require zero rework under the new scope
- Project renamed: `entra-multicloud-governance` (planned, never actually
  created on GitHub) → `multicloud-identity-governance`, display title
  "Multicloud Identity Governance & Entitlement Engine"
- Local working directory renamed `sc300-multicloud` →
  `multicloud-identity-governance`
- Canonical source of truth revised: Entra ID → Okta (ADR-001 superseded
  in part by ADR-006)
- Downstream repo cross-references (`okta-siem-stage2`) updated to remove
  Entra ID PIM-specific claims, replaced with generic reconciliation
  findings language pointing to ADR-006

## Day 6 (continued) — Project Strengthening Pass

Six improvements identified and scoped into the active walkthrough
(Phase 4 and new Phase 6.5) rather than treated as a separate future
backlog:

1. **Remediation circuit breaker** (ADR-007) — halts automated remediation
   and alerts distinctly if a single run would remediate more than a
   configured threshold of accounts
2. **Test suite** — unit tests for diff/classification logic, an idempotency
   test (double-run, assert no duplicates), a failure-injection test
   (simulate one API down mid-run), and a circuit breaker test
3. **CI workflow** — `pytest` + `gitleaks` running on every PR
4. **Meta-monitoring heartbeat** — separate alert if no successful
   reconciliation run completes within 12 hours, catching silent pipeline
   failures the main engine can't detect about itself
5. **Public status page** — lightweight, read-only, no-auth findings/
   remediation summary, solving the "recruiter can't easily view
   QuickSight" access problem
6. **Scaling considerations doc** (`SCALING.md`) and **AI security tie-in**
   (Bedrock-generated risk narratives, consistent with the existing
   `iam-auditor-ai` platform trajectory) — both scoped as Phase 6.5
   additions, kept optional/non-blocking for the core engine

## Documentation Consolidated (Day 6, end of session)

- New active walkthrough (`Walkthrough_v1.md`) written, superseding the
  original for Phases 0 and forward; original retained as Phase 7 reference
  only
- Handoff summary rewritten to reflect the scope decision rather than an
  Azure-blocker-in-progress framing
- Project Summary retitled and revised (v5 → v6): dropped tri-cloud/4-plane
  language throughout, added ADR-007 and Phase 6.5 to Key Numbers/ADR table,
  removed SC-300 from near-term certification sequencing
- `SCREENSHOT_LOG.md` recreated: Phase 0 marked complete, Phase 1–3 marked
  deferred (not deleted), Phase 4 checklist rewritten for Okta-based
  findings, Phase 6.5 checklist added
- ADR-001, ADR-002, ADR-004 given revision/adaptation notes rather than
  being rewritten outright — preserves original decision context while
  clearly marking what changed for the current build
- ADR-007 (circuit breaker) added as new

---

## Open Items Going Into Next Session

- [ ] Confirm local folder actually renamed `sc300-multicloud` →
      `multicloud-identity-governance` (was planned, not confirmed executed)
- [ ] Confirm original Microsoft/Azure account closure was completed
- [ ] Commit all revised ADRs (001, 002, 004, 007) and new docs
      (`SCREENSHOT_LOG.md`, this build log) to `docs/`
- [ ] Begin Phase 4.1 — Okta org setup
- API token rotated same-day to capture missed confirmation screenshot; no functional impact, old token revoked

## Screenshot Workflow
Screenshots captured to Windows host (C:\Users\RSysAdmin\Desktop\Studies\
Multicloud Identity Governance\MIG Screenshots) during build, reviewed for
sensitive info at project end, then transferred into docs/screenshots/ in
the repo. SCREENSHOT_LOG.md tracks capture status only, not repo presence.

## GCP Org Policy Constraint — Service Account Key Creation Blocked
`orphan-svc` service account created successfully, but user-managed key
creation blocked by org-level constraint `iam.disableServiceAccountKeyCreation`
(enforced=true), inherited from the personal Gmail/Cloud Identity account tier.
No override permission available at this account level.

Decision: simulate the GCP_SA_KEY_SPRAWL finding via synthetic fixture data
in Phase 4.7's test suite rather than fight a security control that's
correctly doing its job. reconcile.py's diff logic reads from Cloud Asset
Inventory records, not live key-creation events, so a fixture representing
a USER_MANAGED key on orphan-svc exercises the same detection path a real
key would. Arguably more realistic than the original plan — real orgs
routinely have accounts you don't control the policy on.

## AWS Drift Subject — orphan-drift-user
Created orphan-drift-user with no MFA device attached and one deactivated
access key. Real AWS credential report confirms mfa_active=false and
access_key_1_active=false. access_key_1_last_rotated reflects actual
creation date (2026-07-29), not the originally planned 90-day-old
characteristic — same constraint as the GCP key-sprawl pivot: live AWS
resources can't be artificially aged. The "90-day-old inactive key" aging
attribute will be simulated via fixture data in Phase 4.7, consistent with
the GCP_SA_KEY_SPRAWL approach.

## AWS Client — MFA Check Moved to Live API
Discovered IAM credential reports only refresh once every 4 hours, causing
stale mfa_active values after remediating DENYLIST_ENTRY_27. Fixed by having
get_findings_data() call list_mfa_devices() directly for MFA status
instead of trusting the cached credential report column. Access key
status still sourced from the credential report, since key rotation/usage
data isn't available via a faster API. More accurate design overall, not
just a workaround for the stale-data symptom.

## GCP Client — Two Environment Issues Resolved
1. WIF auth initially failed with a 120s timeout trying to reach
   169.254.169.254 (AWS EC2 Instance Metadata Service) — google-auth's AWS
   credential source assumes it's running on EC2. Fixed by exporting
   AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION as environment
   variables manually for local dev testing. Needs a proper solution before
   reconcile.py runs unattended via systemd (Phase 4.9) — flagged for later.
2. Cloud Asset API was never enabled on DENYLIST_ENTRY_28 (separate from the
   three APIs enabled in Phase 4.2 for WIF itself). Enabled via
   `gcloud services enable cloudasset.googleapis.com --project=DENYLIST_ENTRY_28`.

get_service_accounts_with_keys() now correctly returns {} — orphan-svc has
no real key (org policy block, see earlier ADR/BUILD_LOG entry), and no
other service account in the project has a user-managed key either.
Confirms the fixture-based GCP_SA_KEY_SPRAWL simulation approach is sound.

## First Successful End-to-End Diff Run
diff.py validated against real Okta + AWS + GCP data (no fixtures).
Produced exactly the 4 expected findings with zero false positives:
- ORPHANED_ACCOUNT (orphan-drift-user, orphan-svc)
- MISSING_MFA (orphan-drift-user only — DENYLIST_ENTRY_27 correctly excluded post-remediation)
- INACTIVE_CREDENTIAL (orphan-drift-user)
No GCP_SA_KEY_SPRAWL, consistent with the org-policy-blocked key creation.
This is the first point where the reconciliation engine's core detection
logic is proven correct end-to-end, not just per-client.

## First Successful End-to-End Remediation Run
remediate.py validated against real findings: 1 auto-remediated
(INACTIVE_CREDENTIAL — orphan-drift-user's inactive key permanently
deleted), 3 alerted via SNS (MISSING_MFA, ORPHANED_ACCOUNT x2), circuit
breaker correctly not tripped (1 candidate vs threshold of 5). Confirms
the Option 3 hybrid remediation design (auto for low-risk/reversible,
alert for anything requiring human judgment) works correctly end-to-end.

## First Successful End-to-End Remediation Run
remediate.py validated against real findings: 1 auto-remediated
(INACTIVE_CREDENTIAL — orphan-drift-user's inactive key permanently
deleted, confirmed via list-access-keys returning empty), 3 alerted via
SNS (MISSING_MFA, ORPHANED_ACCOUNT x2), circuit breaker correctly not
tripped (1 candidate vs threshold of 5). Ledger correctly reflects
remediated=1 only on the auto-remediated finding. Confirms the Option 3
hybrid remediation design (auto for low-risk/reversible, alert for
anything requiring human judgment) works correctly end-to-end.

## S3 Data Lake Ingestion Validated
Created mcig-data-lake-123456789012 bucket (public access blocked, AES256
default encryption). s3_ingest.py successfully pushes ledger findings as
JSON Lines to a date-partitioned S3 key structure
(findings/year=Y/month=M/day=D/run_{timestamp}.jsonl), ready for Athena
querying in Phase 6. Confirmed DENYLIST_ENTRY_27 has sufficient S3 access via the
infra-administrators group — worth noting as a least-privilege gap for
the SCALING.md writeup, since this is broader access than a scoped
reconciliation identity would need in a production environment.

## Bug: Stale Credential Report Caused Phantom INACTIVE_CREDENTIAL Finding
After orphan-drift-user's access key was deleted via remediation,
subsequent reconciliation runs still reported an INACTIVE_CREDENTIAL
finding for it. Root cause: same 4-hour credential report caching issue
previously found with MFA — access_key_1_active and
access_key_1_last_rotated reflected the deleted key's last known state,
not its actual absence. Fixed by cross-checking live via
list_access_keys() in aws_client.py; diff.py now requires has_any_key=True
before evaluating access_key_1_active. Confirmed fix with two consecutive
reconciliation runs, both correctly returning 3 findings (down from 4).
Second instance of the same class of bug (first was MISSING_MFA) —
general lesson: AWS's credential report should be treated as a
slow-refreshing historical source, not a live-state source, for any
field a remediation action might change.

## Phase 4.7 — Test Suite Complete: 23/23 Passing
Built five test files (test_diff_logic, test_identity_mapping,
test_idempotency, test_failure_injection, test_circuit_breaker) plus two
fixtures (identity_map_fixture.json, gcp_asset_inventory_fixture.json).
All 23 tests passed on first run. Notably includes a regression test
(test_inactive_credential_requires_key_to_exist) directly encoding the
stale-credential-report bug found and fixed earlier — this test would
have caught that bug before it ever reached a live run. Also validates
the GCP_SA_KEY_SPRAWL fixture-based simulation approach from the Phase
4.3 pivot, and confirms ADR-007's circuit breaker correctly blocks ALL
auto-remediation (not just the excess) once the threshold is exceeded.

## Phase 4.8 — CI Pipeline Green
GitHub Actions workflow (.github/workflows/tests.yml) runs the full pytest
suite on every push/PR to main. Two real bugs found and fixed along the
way, both worth noting:
1. scripts/identity_map.py and scripts/clients/okta_client.py had never
   actually been committed to git, despite working locally the whole
   time — only discovered because CI runs against a truly clean checkout.
   This is exactly the kind of gap CI is meant to catch.
2. config.py eagerly instantiates Config() at import time, reading every
   env var immediately — this broke test isolation, since even unit tests
   that never touch AWS/GCP/Okta directly still failed on import in a
   credential-free CI environment. Fixed by providing dummy (non-secret)
   env vars in the workflow itself, since the test suite never calls
   config.get_okta_token() or config.get_gcp_wif_config() for real.
CI run green after both fixes: 23/23 tests passing.

## Phase 4.10 — Systemd Timer Scheduling Complete
Created run_reconciliation.sh (pre-flight clock sync + network reachability
checks, AWS credential export for GCP WIF auth chain, then invokes
reconcile.py) plus mcig-reconcile.service and mcig-reconcile.timer
(user-level systemd, 6-hour cadence, Persistent=true for missed-run
catch-up). Enabled loginctl linger so the timer runs even when logged out.
Manually triggered the service to validate the full unattended path before
waiting for the real 6am run — confirmed working end-to-end: pre-flight
checks pass, reconciliation completes, 3 findings correctly detected,
ledger + S3 ingestion both succeed, clean exit code 0. Timestamped log
files in logs/ serve as the evidence trail (journalctl --user unavailable
on this RHEL install — not configured for persistent user journaling, not
a blocker since the script's own logging is comprehensive).

## Phase 4.10 — Systemd Timer Scheduling Complete
Created run_reconciliation.sh (pre-flight clock sync + network reachability
checks, AWS credential export for GCP WIF auth chain, then invokes
reconcile.py) plus mcig-reconcile.service and mcig-reconcile.timer
(user-level systemd, 6-hour cadence, Persistent=true for missed-run
catch-up). Enabled loginctl linger so the timer runs even when logged out.
Manually triggered the service to validate the full unattended path before
waiting for the real 6am run — confirmed working end-to-end: pre-flight
checks pass, reconciliation completes, 3 findings correctly detected,
ledger + S3 ingestion both succeed, clean exit code 0. Timestamped log
files in logs/ serve as the evidence trail (journalctl --user unavailable
on this RHEL install — not configured for persistent user journaling, not
a blocker since the script's own logging is comprehensive).

## Phase 4.9 — Heartbeat Monitor Validated
heartbeat.py checks time since the last successful ledger write against
HEARTBEAT_MAX_HOURS (12). Tested both paths: healthy (0.3 hours since last
run, exit 0, no alert) and stalled (threshold temporarily lowered to 0.1
hours, correctly fired RECONCILIATION_STALLED via SNS, exit 1). Threshold
reverted to 12 after testing. This is the meta-monitoring layer that
catches failures the main reconciliation pipeline can't detect about
itself (auth expiry, timer misconfiguration, crashed process, host
offline).

## Phase 4.6 Fully Closed — Glue/Athena Registration Complete
Created mcig_findings_db Glue database (pre-existed from Phase 0, verified
schema matched exactly) and mcig-athena-results-123456789012 results
bucket. Ran MSCK REPAIR TABLE to register existing S3 partitions, then a
real GROUP BY query against mcig_findings_db.findings returned accurate
aggregate counts across all test runs today (MISSING_MFA: 5,
INACTIVE_CREDENTIAL: 2, ORPHANED_ACCOUNT: 10). Confirms the full data
lake pipeline — S3 ingestion, partition structure, Glue schema, Athena
querying — works correctly end-to-end. Phase 4.6 (S3 upload, SNS alerts,
Glue/Athena registration) is now fully complete.

## Drift Subject Refreshed for Phase 4.11 Recording
orphan-drift-user's original access key was already remediated (deleted)
during Phase 4.5 testing. Created a fresh access key and immediately
deactivated it (DENYLIST_ENTRY_26) to restore a genuine
INACTIVE_CREDENTIAL finding for the master asciinema recording, so the
demo shows real detection and remediation rather than a replay of
already-resolved findings.

## Phase 4.6 Fully Closed — Glue/Athena Registration Complete
Created mcig_findings_db Glue database (pre-existed from Phase 0, verified
schema matched exactly) and mcig-athena-results-123456789012 results
bucket. Ran MSCK REPAIR TABLE to register existing S3 partitions, then a
real GROUP BY query against mcig_findings_db.findings returned accurate
aggregate counts across all test runs today (MISSING_MFA: 5,
INACTIVE_CREDENTIAL: 2, ORPHANED_ACCOUNT: 10). Confirms the full data
lake pipeline — S3 ingestion, partition structure, Glue schema,

[C
quit






## Phase 4.11 — Master Recording Complete
Recorded the end-to-end demo (mcig_automated_drift_detection_and_remediation.cast):
live detection (4 findings) -> remediation (orphan-drift-user's fresh
INACTIVE_CREDENTIAL auto-remediated, 3 alert-only findings fired via SNS)
-> proof of deletion (list-access-keys empty) -> Athena query showing
historical aggregate counts across all test runs. gitleaks correctly
flagged the access key ID on first scan pass (pattern-based detection,
not context-aware of already-deleted status) -- redacted manually,
re-scanned clean, finalized. Recording will be embedded on personal site
via asciinema-player, not committed to the repo or hosted on asciinema.org.
