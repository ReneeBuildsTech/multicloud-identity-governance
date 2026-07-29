# Screenshot & Evidence Log
**Location:** `docs/screenshots/SCREENSHOT_LOG.md`
**Screenshots stored in:** `docs/screenshots/phase0/`, `phase4/`, `phase5/`,
`phase6/` (create `phase4/` through `phase6/` subfolders as you go — only
`phase0`–`phase5` existed from the original scaffold)

---

## Phase 0 — [COMPLETE]

- [x] P0_gcp_projects_created.png
- [x] P0_gcp_apis_enabled.png
- [x] P0_cloudflare_token_created.png
- [x] P0_cloudflare_zone_id.png
- [x] P0_session_start_verified.png

*(Original Phase 0 checklist also included Azure-specific items —
`P0_tenant_overview.png`, `P0_e5_subscription_active.png`,
`P0_p2_license_assigned.png`, `P0_app_registration_overview.png`,
`P0_client_secret_created.png`, `P0_api_permissions_granted.png`,
`P0_cloudflare_tunnel_created.png`, `P0_graph_token_verified.png` — these
are removed from the active checklist per ADR-006 and belong to Phase 7
if/when Entra ID integration resumes.)*

---

## Phase 1–3 — Deferred (Phase 7 / Entra ID)

Not part of the active checklist. Original items preserved in
`SC300_Multicloud_Walkthrough_v3.md` for reference when Phase 7 begins:
security groups, B2B guest invites, access reviews, PIM role activation,
Conditional Access enforcement, risky sign-in simulation.

---

## Phase 4 — Reconciliation Engine (Okta + AWS + GCP)

- [ ] P4_okta_users_provisioned.png
- [ ] P4_okta_token_created.png
- [ ] P4_gcp_wif_provider_created.png
- [ ] P4_secrets_stored.png
- [ ] P4_drift_subjects_planted.png
- [ ] P4_reconciliation_diff_output.png
- [ ] P4_sqlite_row_inserted.png
- [ ] P4_circuit_breaker_triggered.png
- [ ] P4_orphaned_account_found.png
- [ ] P4_remediation_executed.png
- [ ] P4_s3_upload_confirmed.png
- [ ] P4_sns_alert_sent.png
- [ ] P4_athena_query_results.png
- [ ] P4_pytest_local_pass.png
- [ ] P4_ci_workflow_green.png
- [ ] P4_heartbeat_alert_triggered.png
- [ ] P4_systemd_timer_active.png
- [ ] P4_asciinema_recording_url.png

---

## Phase 5 — GCP Hosting, Terraform, Cloudflare

*(Unchanged from original — no Azure dependency, no revision needed)*

- [ ] P5_terraform_apply_output.png
- [ ] P5_wif_provider_created.png
- [ ] P5_cloudflare_cname_created.png
- [ ] P5_github_secrets_configured.png
- [ ] P5_github_actions_deploy_green.png
- [ ] P5_site_live_on_gcp.png
- [ ] P5_cloudflare_cname_active.png
- [ ] P5_terraform_state_in_s3.png
- [ ] P5_infrastructure_page_live.png

---

## Phase 6 — Cross-Cloud Data Lake

- [ ] P6_athena_federated_query.png

---

## Phase 6.5 — Portfolio Hardening

- [ ] P6.5_status_page_live.png
- [ ] P6.5_ai_narrative_example.png

*(`SCALING.md` — documentation only, no screenshot required)*

---

## Phase 7 — Microsoft Entra ID (Future, Not Scheduled)

Original Phase 0–3 Azure-specific checklist items above apply here when
this phase resumes. Not tracked as pending in the active build.
