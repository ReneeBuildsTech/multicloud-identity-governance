# Multicloud Identity Governance & Entitlement Engine — Walkthrough v1
**Repo slug:** `multicloud-identity-governance`
**Display title:** Multicloud Identity Governance & Entitlement Engine
**Local path:** `~/multicloud-identity-governance`
**Supersedes:** `SC300_Multicloud_Walkthrough_v3.md` for Phases 0 and active build
scope. That document remains valid **reference material for Phase 7**
(Microsoft Entra ID integration) — see Section 7 below.

---

## How to Read This Document

- **[DONE]** — completed in the prior session, verified, committed to git.
  No action needed; included for context and evidence traceability.
- **[NEXT]** — not yet started. These are the actual next steps.
- Steps are numbered by phase (`4.1`, `4.2`, ...) rather than continuing the
  old `0.1`–`0.17` global numbering, since several original steps no longer
  apply.

---

## Phase 0 — Environment & Tooling — [DONE]

All non-Azure-dependent Phase 0 work is complete. Summary, not a replay:

| Area | Status | Detail |
|---|---|---|
| GCP projects | [DONE, revised] | `reneebuilds-hosting` unchanged; `sc300-gcp-lab` deleted and replaced with `DENYLIST_ENTRY_28` prior to Phase 4 |
| Cloudflare | [DONE] | API token + Zone ID recorded (not yet in `.env` — see 0.1 below) |
| RHEL session tooling | [DONE] | Clock sync/network check pattern established; `session_start.sh` 6-check idempotent startup script built and tested |
| Project scaffold | [DONE] | Directory structure created under `~/multicloud-identity-governance` (renamed from `sc300-multicloud`) |
| Python environment | [DONE] | venv created, all packages installed, `requirements.txt` committed |
| AWS pre-flight | [DONE] | Account `123456789012` (`DENYLIST_ENTRY_27`), S3 data lake, SNS topic, Glue database all verified |
| GCP pre-flight | [DONE] | `gcloud` CLI installed (RHEL 10 GPG workaround documented below), authenticated, ADC configured |
| Git | [DONE] | Repo initialized, `.gitignore` in place, 4+ commits on `main`, `gitleaks` pre-commit hook active and passing |
| Evidence logging | [DONE] | `SCREENSHOT_LOG.md` scaffold created |
| ADRs | [DONE] | ADR-001 (revised, canonical source now Okta), ADR-002 through 005 (original), ADR-006 (scope revision — AWS+GCP first, Entra deferred) |
| asciinema | [DONE] | Installed; `record_demo.sh` v2 built with mandatory pre-upload secret-scan gate |

**Known environment quirk, for reference:** RHEL 10 + Google Cloud SDK yum
repo GPG import fails with "No binding signature at time" — a known RHEL 10
`rpm-sequoia` issue, not Google-specific. Fix: `sudo update-crypto-policies
--set LEGACY`, install, then `sudo update-crypto-policies --set DEFAULT`
(restart recommended, not urgent, after reverting).

### 0.1 — [NEXT] Populate `.env`

The `.env.example` template (already revised, Azure fields commented out
under a Phase 7 marker) needs to become a real `.env` with actual values
for everything already gathered:

```bash
cd ~/multicloud-identity-governance
cp .env.example .env
```

Fill in: `AWS_REGION`, `S3_DATA_LAKE_BUCKET`, `SNS_TOPIC_ARN`,
`GLUE_DATABASE`, `ATHENA_RESULTS_BUCKET`, `GCP_LAB_PROJECT_ID`,
`GCP_HOSTING_PROJECT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ZONE_ID`,
`PROJECT_DIR`, `LOG_DIR`, `DB_PATH`. Leave `OKTA_*` and `GCP_SECRET_ARN`
blank for now — those get populated in Phase 4 once the corresponding
secrets exist in Secrets Manager.

`.env` is already gitignored — confirm before moving on:
```bash
git check-ignore -v .env
```
- No screenshot needed — `.env` is never captured in evidence (secrets risk)

### 0.2 — [NEXT] Seed AWS Secrets Manager placeholders

No secrets exist yet. Confirm access, don't create anything yet (Phase 4
creates the real ones once Okta/GCP WIF config exist):
```bash
aws secretsmanager list-secrets --region us-east-1
```
- No screenshot needed — empty list check only, nothing evidentiary yet

---

## Phase 1–3 — Deferred (Entra ID: B2B Guests, PIM, Conditional Access)

Not part of this build. Fully documented in the original
`SC300_Multicloud_Walkthrough_v3.md` and revisited only under **Phase 7**
(Section 7 below), per **ADR-006**.

**Reserved but currently unused:**
- `guest+eve@example.com`, `guest+frank@example.com` — B2B guest test
  addresses, held for Phase 7, not needed for the current Okta-based
  identity provisioning

---

## Phase 4 — Reconciliation Engine (Okta + AWS + GCP) — [NEXT]

Canonical source of truth: **Okta** (ADR-001 as revised by ADR-006).

### 4.1 — [NEXT] Okta org setup + API token
- Sign up for an Okta Developer org if not already done: `https://developer.okta.com/signup`
- Create a small set of test users representing your identity population
  (mirrors the old `provision_identities.py` concept, Okta-native)
- **Security → API → Tokens → Create Token** → name it, copy immediately
- Store in Secrets Manager:
```bash
aws secretsmanager create-secret \
  --name okta/mcig/api_token \
  --secret-string '{"token":"YOUR_TOKEN"}' \
  --region us-east-1
```
- Record the returned ARN → `OKTA_SECRET_ARN` in `.env`
- **Screenshot:** Okta org dashboard showing test users provisioned →
  `P4_okta_users_provisioned.png`
- **Screenshot:** API token creation confirmation (**do not** capture the
  token value itself — screenshot the confirmation screen only, same
  discipline as the Cloudflare token step) → `P4_okta_token_created.png`

### 4.2 — [NEXT] GCP Workload Identity Federation config
- Per ADR-003: AWS `DENYLIST_ENTRY_27` identity as the external IdP for GCP token exchange
- Build the WIF pool + provider (Terraform, ties into Phase 5's IaC — build
  once, reuse for both the reconciliation script and later the GitHub
  Actions deploy pipeline)
- Store the resulting WIF config JSON in Secrets Manager:
```bash
aws secretsmanager create-secret \
  --name gcp/mcig/wif_config \
  --secret-string file://wif_config.json \
  --region us-east-1
```
- Record ARN → `GCP_SECRET_ARN` in `.env`
- **Screenshot:** WIF pool + provider created in GCP Console →
  `P4_gcp_wif_provider_created.png`
- **Screenshot:** Secrets Manager `describe-secret` output showing both
  ARNs (Okta + GCP WIF) → `P4_secrets_stored.png`

### 4.3 — [NEXT] Deliberate drift subjects
- GCP: create `orphan-svc@DENYLIST_ENTRY_28.iam.gserviceaccount.com` with a NOTE: key creation blocked by org policy (iam.disableServiceAccountKeyCreation); finding simulated via fixture data in Phase 4.7 instead — see BUILD_LOG.md
  `USER_MANAGED` key (intentional `GCP_SA_KEY_SPRAWL` finding)
NOTE: key creation blocked by org policy (iam.disableServiceAccountKeyCreation);
finding simulated via fixture data in Phase 4.7 instead — see BUILD_LOG.md
- AWS: one IAM user with no MFA and a 90-day-old inactive access key
- Document both in `docs/adr/` or a `DRIFT_SUBJECTS.md` — needed later for
  the asciinema demo and blog post narrative
- **Screenshot:** GCP IAM showing `orphan-svc@...` with its `USER_MANAGED`
  key → `P4_drift_subjects_planted.png`
- **Screenshot:** AWS IAM credential report showing the no-MFA, stale-key
  user → include in same `P4_drift_subjects_planted.png` or a second shot,
  your call

### 4.4 — [NEXT] Core reconciliation script
- `scripts/reconcile.py` — `ThreadPoolExecutor` (3 workers): Okta Management
  API, AWS IAM + credential report, GCP Cloud Asset Inventory
- Diff logic: any account active in AWS/GCP but disabled/absent in Okta →
  `ORPHANED_ACCOUNT` finding (ADR-001/006)
- AWS credential report → `INACTIVE_CREDENTIAL` / `MISSING_MFA` finding types
- GCP `USER_MANAGED` key → `GCP_SA_KEY_SPRAWL` finding type
- SQLite ledger with idempotent `INSERT OR REPLACE` keying (ADR-002 pattern,
  adapted from Graph webhook context to a scheduled-run context — key
  becomes `run_timestamp + finding_id` instead of `clientState + object ID`)
- **Screenshot:** first successful reconciliation run's terminal output
  showing findings detected → `P4_reconciliation_diff_output.png`
- **Screenshot:** SQLite row confirming the orphan finding was written →
  `P4_sqlite_row_inserted.png`

### 4.5 — [NEXT] Remediation — with safety circuit breaker (Strengthening #1)
- Per ADR-004 (as revised): automated **Okta deactivate** on
  `ORPHANED_ACCOUNT` findings; AWS IAM and GCP findings flagged for manual
  review only, never auto-remediated
- **New: ADR-007 — Remediation Circuit Breaker.** Before executing any
  remediation action, count findings-to-remediate for the run. If count
  exceeds a configured threshold (start with `5`), **halt all remediation
  for that run**, fire a distinct `CIRCUIT_BREAKER_TRIPPED` SNS alert, and
  write the full finding set to S3/SQLite as `pending_review` instead of
  executing. This protects against a bug, bad API response, or Okta outage
  being misread as mass legitimate drift.
- Write `docs/adr/ADR-007-remediation-circuit-breaker.md` documenting this
  before implementing — decision-first, same discipline as ADR-001–006
- **Screenshot:** a deliberately-triggered circuit breaker test (temporarily
  lower threshold to 1, run against your planted drift subjects) showing the
  `CIRCUIT_BREAKER_TRIPPED` alert and `pending_review` state →
  `P4_circuit_breaker_triggered.png` — this is a strong demo moment, worth
  an asciinema clip too, not just a screenshot
- **Screenshot:** normal-threshold run showing successful Okta deactivation
  → `P4_orphaned_account_found.png`, `P4_remediation_executed.png`

### 4.6 — [NEXT] Ingest pipeline
- S3 upload of findings + remediation log (JSON, partitioned by date)
- SNS alert on new findings (and separately on circuit breaker trips —
  distinct topic or clearly distinguishable message attribute)
- Glue database/table registration for Athena querying
- **Screenshot:** S3 upload confirmed → `P4_s3_upload_confirmed.png`
- **Screenshot:** SNS alert email received → `P4_sns_alert_sent.png`
- **Screenshot:** Athena query against the new Glue table returning results
  → `P4_athena_query_results.png`

### 4.7 — [NEXT] Testing (Strengthening #2)
- `tests/test_diff_logic.py` — unit tests for the Okta/AWS/GCP diff and
  classification logic; cover each finding type explicitly
- `tests/test_idempotency.py` — run reconciliation twice against the same
  fixture data, assert no duplicate SQLite rows and no duplicate
  remediation actions
- `tests/test_failure_injection.py` — mock one of the three APIs (Okta, AWS,
  GCP) as unavailable mid-run; assert the pipeline degrades gracefully
  (partial findings still processed, failure logged, no crash)
- `tests/test_circuit_breaker.py` — fixture with >5 findings; assert
  remediation is skipped and `CIRCUIT_BREAKER_TRIPPED` alert fires
- **Screenshot:** local `pytest` run, all tests passing →
  `P4_pytest_local_pass.png` (asciinema is arguably better here — a recorded
  test run doubles as both evidence and a demo clip)

### 4.8 — [NEXT] CI workflow (Strengthening #2, continued)
- `.github/workflows/test.yml` — run `pytest` + `gitleaks` on every PR
  (formalizes what's currently a manual pre-commit habit)
- Fail the PR check if either tool reports a failure
- **Screenshot:** GitHub Actions run showing green checks for both `pytest`
  and `gitleaks` on a real PR → `P4_ci_workflow_green.png`

### 4.9 — [NEXT] Meta-monitoring heartbeat (Strengthening #3)
- Separate lightweight check (systemd timer, hourly): if no successful
  reconciliation run has completed in >12 hours, fire a distinct
  `RECONCILIATION_STALLED` SNS alert
- This catches silent failures the main pipeline itself can't detect (auth
  token expiry, systemd timer misconfiguration, crashed process)
- **Screenshot:** deliberately stop the systemd timer, wait past the
  12-hour threshold (or temporarily lower it to test faster), confirm the
  `RECONCILIATION_STALLED` alert fires → `P4_heartbeat_alert_triggered.png`

### 4.10 — [NEXT] Scheduling
- systemd timer, 6-hour cadence (per original design)
- Confirm `session_start.sh`'s AWS/GCP checks still gate correctly before
  each manual run; the systemd timer path runs independently and should
  have its own pre-flight check baked in (don't assume an interactive
  session ran first)
- **Screenshot:** `systemctl status` / `systemctl list-timers` showing the
  timer active and scheduled → `P4_systemd_timer_active.png`

### 4.11 — [NEXT] Master evidence recording
- Individual screenshots for each sub-step are called out above as you
  build. This step is the **one polished, end-to-end `asciinema` recording**
  for the portfolio/blog post — not a repeat of the dev-time screenshots.
- Use `record_demo.sh` v2 (secret-scan gate already built) to capture: a
  clean run showing detection → (safe, non-circuit-breaker) remediation →
  SNS alert → S3/Athena ingestion, start to finish
- Run the pre-upload secret scan, confirm clean, then `asciinema upload`
- Paste the resulting URL into the README's Demo section
- Update `SCREENSHOT_LOG.md` Phase 4 section to check off everything
  captured above and add `P4_asciinema_recording_url.png` (a screenshot of
  the hosted recording page itself, for the evidence archive)

---

## Phase 5 — GCP Hosting, Terraform, Cloudflare — [NEXT, unchanged from original]

No Azure dependency in this phase; original walkthrough's Phase 5 steps
apply as-is once you reach it: Terraform for GCP static hosting + Cloud
CDN, WIF-based GitHub Actions deploy pipeline (reuses the WIF pattern from
4.2), Cloudflare CNAME cutover, Terraform state in S3.

Evidence call-outs for this phase are already correctly specified in
`SC300_Multicloud_Walkthrough_v3.md`'s Phase 5 section and in
`SCREENSHOT_LOG.md` (P5_terraform_apply_output.png through
P5_infrastructure_page_live.png) — none of those needed revision, since
Phase 5 was never Entra-dependent.

---

## Phase 6 — Cross-Cloud Data Lake & Federated Queries — [NEXT, unchanged from original]

Athena federated queries across the 4 telemetry sources (down from 5 —
Entra PIM events removed, see ADR-006). Original walkthrough's Phase 6
steps apply as-is.

Evidence: `P6_athena_federated_query.png` per `SCREENSHOT_LOG.md`, unchanged.

---

## Phase 6.5 — Portfolio Hardening (New)

These three additions came out of a "how do I strengthen this project"
review — they're enhancements, not corrections, so they sit here rather
than inside Phase 4's core build steps.

### 6.5.1 — [NEXT] Public status page (Strengthening #4)
- Lightweight Flask app or static site (deployed alongside Phase 5's GCP
  hosting) showing recent findings + remediation history, read-only
- No auth required to view (nothing sensitive — finding types and
  timestamps, not credentials or PII)
- Solves the "recruiter can't easily see QuickSight without AWS login"
  problem — QuickSight stays for your own deep-dive analysis, this page is
  the public-facing summary
- **Screenshot:** live status page showing real findings/remediation
  history → `P6.5_status_page_live.png`

### 6.5.2 — [NEXT] Scaling considerations doc (Strengthening #5)
- `SCALING.md` — no new code required, documentation only
- Cover: pagination handling for Okta/GCP list APIs at >1000 identities,
  rate-limit backoff strategy per API, what changes operationally at
  enterprise scale vs. this lab's handful of accounts
- Demonstrates forward-thinking without requiring you to actually build
  for a scale you don't have
- No screenshot needed — documentation-only step

### 6.5.3 — [NEXT] AI security tie-in (Strengthening #6)
- Extend Phase 4 findings to optionally generate a Bedrock-based risk
  narrative per orphaned-account finding — same pattern already established
  in `iam-auditor-ai`'s P4 AI Security Forward-Link section
- Consistent with your existing "GRC Engineering → Cloud Security
  Engineering → AI Security Engineering" platform trajectory across repos
- Keep this optional/toggleable — don't let it become a hard dependency for
  the core reconciliation engine to function
- **Screenshot:** example Bedrock-generated risk narrative for one of your
  planted orphan findings → `P6.5_ai_narrative_example.png`

---

## Phase 7 — Microsoft Entra ID Integration (Future, Not Scheduled)

Per **ADR-006**. When Azure access is viable (clean account, or Microsoft
resolves the paid-license purchase gate):
- `SC300_Multicloud_Walkthrough_v3.md` remains the valid reference for
  original Phase 0 (Azure tenant/App Registration), Phase 1 (B2B guests,
  Access Reviews), Phase 2 (PIM), and Phase 3 (Conditional Access, Identity
  Protection) steps
- Add Entra ID as a fourth identity plane to the Phase 4 engine's diff
  logic — extension, not rewrite, per ADR-003's WIF-consistent design
  philosophy
- Re-decide canonical source of truth at that time: revert to Entra ID per
  original ADR-001, or keep Okta canonical and treat Entra ID as a
  reconciled plane like AWS/GCP — don't assume the original answer still
  applies
- Full six-day blocker history preserved in ADR-006 for context — no need
  to re-diagnose root causes when this phase actually begins

---

## Document Index — What Lives Where

| Document | Purpose |
|---|---|
| This file | Active build walkthrough (Phase 0 status, Phase 4–6.5 next steps) |
| `SC300_Multicloud_Walkthrough_v3.md` | Reference only, for Phase 7 |
| `SC300_Project_Summary_v4.md` (superseded by `Project_Summary_v6.md`) | Portfolio framing, blog post outlines, resume hooks |
| `docs/adr/ADR-001` through `ADR-007` | All design decisions, in order, including the scope revision itself |
| `SCALING.md` | New in Phase 6.5 |
| `SCREENSHOT_LOG.md` | Evidence checklist, needs a pass to remove Entra-specific entries and add Okta-based equivalents |
