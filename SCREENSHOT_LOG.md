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
