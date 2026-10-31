# Screenshot Log — Multicloud Identity Governance & Entitlement Engine

**Workflow:** Captured to Windows host during build → reviewed for sensitive
info at project end → transferred into `docs/screenshots/` in the repo.
This log tracks capture status only, not repo presence, until the final
transfer pass.

---

## Phase 0 — Environment & Tooling — [COMPLETE]
All Phase 0 screenshots confirmed captured (per Handoff_Summary_v3, session
of 2026-07-28). Itemized list not reconstructed here since Phase 0 is
closed — see Walkthrough_v1.md Phase 0 table for what was covered.

## Phase 1–3 — Deferred (Entra ID) — [DEFERRED, not deleted]
Not part of current build scope (ADR-006). No screenshots expected until
Phase 7.

## Phase 4 — Reconciliation Engine (Okta + AWS + GCP) — [IN PROGRESS]
- [x] P4_okta_users_provisioned.png
- [x] P4_okta_token_created.png — captured (token rotated for screenshot
      completeness, see BUILD_LOG.md)
- [x] P4_gcp_wif_provider_created.png
- [x] P4_secrets_stored.png
- [x] P4_drift_subjects_planted.png
- [x] P4_reconciliation_diff_output.png
- [x] P4_sqlite_row_inserted.png
- [ ] P4_orphaned_account_found.png
- [x] P4_remediation_executed.png
- [x] P4_s3_upload_confirmed.png
- [x] P4_sns_alert_sent.png
- [x] P4_athena_query_results.png
- [x] P4_pytest_local_pass.png
- [x] P4_ci_workflow_green.png
- [x] P4_heartbeat_alert_triggered.png
- [x] P4_systemd_timer_active.png
- [x] N/A — recording embedded via asciinema-player on personal site, not asciinema.org hosting

## Phase 5 — GCP Hosting, Terraform, Cloudflare — [NOT STARTED]
- [ ] P5_terraform_apply_output.png
- [ ] P5_infrastructure_page_live.png

## Phase 6 — Cross-Cloud Data Lake & Federated Queries — [NOT STARTED]
- [ ] P6_athena_federated_query.png

## Phase 6.5 — Portfolio Hardening — [NOT STARTED]
- [ ] P6.5_status_page_live.png
- [ ] P6.5_ai_narrative_example.png (SCALING.md has no screenshot requirement)

## Phase D: Regression & Multi-Cloud Identity Drift Validation

### 1. Terminal Demo Recording (.cast)
* **File:** `mig_regression_demo_identity_map_drift.cast`
* **Timestamp:** 2026-08-04
* **Description:** Recorded asciinema session verifying full engine execution pipeline, including mock Okta deactivation triggering orphan detection and identity map drift output.
* **Sanitization Check:** Gitleaks validated; zero active API tokens or AWS credentials exposed.

### 2. Okta Admin Portal Deactivation
* **File:** `mig_okta_admin_test_user_deactivated.png`
* **Timestamp:** 2026-08-04
* **Description:** Console confirmation showing status update for target identity user (`test_user_01`) set to `DEACTIVATED`.

### 3. Engine Ledger Output
* **File:** `mig_ledger_identity_map_drift_and_orphaned_account_rows.png`
* **Timestamp:** 2026-08-04
* **Description:** CLI output rendering `drift_report` table highlighting orphan account row anomalies across AWS/Okta identity mappings.

### 4. AWS SNS Alert Dispatch
* **File:** `mig_sns_email_alert_received.png`
* **Timestamp:** 2026-08-04
* **Description:** End-to-end notification validation displaying received SNS email payload for elevated IAM drift event.

## Phase E: Cross-Project Shared Lake Verification & Correlation (Completed)

### 1. Glue Data Catalog Table Registration
* **File:** `mig_glue_table_mcig_governance_findings_console.png`
* **Timestamp:** 2026-08-04
* **Description:** AWS Glue Console verification showing `mcig_governance_findings` cataloged under `okta_siem_db` with correct S3 backing location.

### 2. Cross-Project Terminal Join Query (.cast)
* **File:** `recordings/mig_cross_project_athena_correlation_query_20260804_220426.cast`
* **Timestamp:** 2026-08-04
* **Description:** Terminal recording executing cross-project Athena join linking governance findings to Okta SIEM event logs.
* **Sanitization Check:** Gitleaks validated; zero secrets or active tokens exposed.

### 3. Athena Cross-Project Join Results
* **File:** `mig_shared_lake_athena_join_query_result.png`
* **Timestamp:** 2026-08-04
* **Description:** Athena Web Console rendering correlated row results, captioned at the time as proving ADR-008 schema unification across project boundaries.
* **Caveat added 2026-08-28:** the okta-aws-siem-stage2 side schema fix required for this join predicate to match any real row (`actor.alternateId`) wasn't added until 2026-08-07, three days after this screenshot. Whether this session's rows were genuine matches or ran under different conditions is not fully resolved from the record — see `ADR-008`'s Consequences section for the full, honestly-unresolved account. Not editing the original caption or timestamp; adding the caveat alongside it instead.
