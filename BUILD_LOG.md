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

## Phase 5.1 — Terraform GCP + Cloudflare Infra
Stale `terraform` binary in ~/.local/bin (v1.11.4) was shadowing the
dnf-installed v1.15.8 earlier in $PATH — removed, resolved. GCP rejected
the requested project ID `reneebuilds-hosting` (taken/reserved), assigned
`reneebuilds-hosting-000000` instead; updated `variables.tf` default and
`terraform.tfvars` to match. No `cloudflare/*` secret existed in Secrets
Manager under either the old or reconciled naming — created
`cloudflare/mcig/credentials` fresh. First `put-secret-value` attempt
silently stored literal placeholder text (`PASTE_TOKEN_HERE`) instead of
real values due to a copy/paste substitution failure; caught via a
length-check verification step, fixed using `read -s` to capture values
into shell variables rather than hand-editing the command string. Initial
`terraform apply` succeeded for 8/11 resources; two Cloudflare CNAME
creates failed ("expected DNS record to not already be present") — root
cause was a **type conflict**, not a duplicate: the apex already had 4
live A records (GitHub Pages) and Cloudflare won't let a CNAME coexist at
the same name. Imported the `www` CNAME cleanly (same resource type);
apex CNAME creation deliberately held, since resolving it means deleting
the live A records — paused pending real site content in the bucket
(domain is currently serving production traffic via GitHub Pages).
Ruleset creation also failed as a genuine provider bug (GitHub issue
#2343): Cloudflare returns `headers` blocks alphabetically sorted
regardless of config order, causing a false "inconsistent result after
apply" — reordered the three header blocks alphabetically in `main.tf`,
resolved. The ruleset had actually been created successfully on
Cloudflare's side despite Terraform reporting the error; `terraform
untaint` corrected state without needing to destroy/recreate.

## Phase 5.3 — GitHub Actions Deploy Workflow
Discovered the documented deploy target (`site/` folder inside this repo)
doesn't match reality — actual site content lives in a separate repo,
`ReneeBuildsTech/reneebuildstech.github.io`. Rebuilt the workflow to live
in that repo instead of cross-checking out from this one; updated the WIF
provider's `attribute_condition` to match. `gh` CLI install initially
failed via PackageKit (`pkcon`) hanging on a missing polkit agent in this
headless session — bypassed by installing directly via `dnf` against
GitHub's own repo. First green-adjacent run failed at the auth step:
GitHub silently renamed the repo to canonical casing
(`ReneeBuildsTech.github.io`), and the WIF `attribute_condition`'s
case-sensitive string match rejected the new casing — updated to match.
Second run passed auth, failed at upload:
`upload-cloud-storage@v2`'s header parser only recognizes lowercase
header keys; our workflow had `Cache-Control` (capitalized), silently
falling through to "invalid custom header" instead of being recognized
as the built-in `cacheControl` field — fixed to lowercase. Third run
failed with a disabled-API error: `iamcredentials.googleapis.com` was
never enabled on `reneebuilds-hosting-000000` (enabling it on the other
GCP project during Phase 4.2 didn't carry over — API enablement is
per-project). Fourth run failed with `iam.serviceAccounts.getAccessToken`
permission denied: `roles/iam.workloadIdentityUser` alone isn't
sufficient for the token-generation flow this action uses — also needs
`roles/iam.serviceAccountTokenCreator` on the same SA, added as a
separate binding. Fifth run: full green, keyless WIF auth validated
end-to-end, real files landed in `gs://reneebuilds.com/`.

## Phase 5.4 — Partial: State Reconciled, Cutover Paused
`www` CNAME imported into Terraform state cleanly. S3 remote backend
confirmed functioning correctly throughout (no state-loss risk from the
VM). Apex CNAME creation + `www` CNAME proxy/TLS update remain
un-applied — deliberately held until end-of-project DNS cutover, given
the domain is live production traffic on GitHub Pages today.

## Phase 5.5 — Infrastructure Page
Adapted target location from v2's `site/infrastructure.html` (wrong repo)
to the real site repo root. Caught a factual-accuracy problem before
publishing: the page's original security-headers claim assumed the
Cloudflare ruleset was reachable, but DNS-only CNAMEs (required at the
time for TLS reasons — see below) bypass Cloudflare's proxy entirely,
meaning the ruleset was live but structurally unreachable. Reworded to
state this plainly as a known, documented tradeoff rather than an
inaccurate claim.

## Security-Headers / DNS-Only Proxy Conflict — Root Cause & Resolution
Investigated why the ruleset (response-header transform, requires
proxied/orange-cloud traffic) was incompatible with `proxied = false`
(believed required for GCS TLS validation). Research surfaced the actual
root cause: GCS custom-domain static website hosting has **no native
HTTPS support at all** — `c.storage.googleapis.com` only serves HTTP for
non-Google custom domains, regardless of the headers question. The
original `proxied = false` design note had the causality backwards.
Resolution: flip `proxied = true` on both CNAME records and set
Cloudflare's zone-wide SSL/TLS mode to "Flexible" — Cloudflare terminates
HTTPS at the edge with its own certificate (fixing the previously-latent
HTTPS gap), while the Cloudflare→GCS backend hop stays HTTP (GCS has no
cert to negotiate there regardless). This simultaneously fixes the
headers-unreachable problem, since proxied traffic is exactly what the
ruleset needs. Explicit risk-acceptance tradeoff, documented in code
comments and flagged for full writeup in SECURITY.md/COMPLIANCE.md: the
backend hop is unencrypted, accepted because this bucket serves only
public static assets with no sensitive data or auth. Terraform updated,
**not yet applied** — bundled with the paused DNS cutover.

## WIF Binding Drift Discovered (Targeted-Apply Side Effect)
While planning the cutover-ready changeset, found
`google_service_account_iam_binding.wif_binding` (the
`workloadIdentityUser` role) still held the *original* repo principal
(`multicloud-identity-governance`) in Terraform state, despite the WIF
provider's `attribute_condition` having been corrected days earlier.
Root cause: the targeted (`-target=`) applies used to fix the
provider's condition never included this binding, so it silently
drifted out of sync with config. Interesting side note: the deploy
pipeline worked correctly regardless, suggesting `workloadIdentityUser`
wasn't actually load-bearing for this specific
`google-github-actions/auth` flow — but a stale, wrong-repo IAM binding
is bad hygiene regardless of whether it was being exercised. Queued for
correction alongside the cutover-ready plan (IAM-only change, safe to
apply independent of DNS).

## Near-Miss: terraform.tfvars Staged for Commit
`git add terraform/` (this repo had never gitignored the new
`gcp-hosting/` subdirectory) staged `terraform.tfvars` containing the
real Cloudflare API token. Caught by the pre-commit gitleaks hook before
any commit completed — nothing reached GitHub. Added
`terraform.tfvars`, `tfplan*`, and `.terraform/` to `.gitignore` under
`terraform/gcp-hosting/`; also excluded Terraform plan files generally,
since sensitivity markers on variables only suppress CLI display, not
what a saved plan file itself contains.

## Phase 6 — Handoff v4 Reconciliation
Introduced Handoff_Summary_v4.md and Project_Summary_v7.md mid-session as
the authoritative source of truth, superseding Walkthrough v1/v3 where
they conflict. Real drift found: v3's Step 6.2 "federated query" assumed
a 3-table JOIN (findings/remediation_log/pim_events) with Entra/PIM
references that don't exist in the actual build — confirmed via live
`SHOW CREATE TABLE` that there's a single Glue table (`findings`) with a
`remediated` column folded into each row. ADR count also diverged from
v3's expectation (5 files) — actual repo has 7 (`ADR-006` and `ADR-007`
exist beyond what v3 anticipated); `ADR-006`'s real title confirms it
covers the AWS/GCP-first scope decision, consistent with (not
contradicting) Handoff v4's Entra-deferred framing. All narrative
documentation (README, COMPLIANCE, SECURITY, CHANGELOG, INCIDENTS,
RUNBOOK, THREAT_MODEL, CONTRIBUTING, LICENSE,
`terraform.tfvars.example`, `SCALING.md`) held until a single pass at the
end of the project.

## Phase 6.5.1 — Public Status Page
Built as a static page + generated `status.json` (Athena-backed:
finding-type summary via GROUP BY, last-run timestamp, 10 most recent
findings) rather than a Flask app, since Phase 5's hosting is static-only
GCS. Hooked into `run_reconciliation.sh`, gated on successful
reconciliation. While reading that script to find the hook point, found
an unrelated, real bug: it never called `exit $EXIT_CODE` — under
`set -euo pipefail`, the script's own final exit status was always `0`
regardless of whether `reconcile.py` itself failed, meaning a systemd
timer would silently report success on failed runs. Fixed alongside the
hook. `deploy-gcp.yml`'s upload glob didn't include `.json` — added.
Validated end-to-end against real Athena data; output matches Handoff
v4's hybrid remediation design exactly (INACTIVE_CREDENTIAL: 1
auto-remediated / 4 alert-only; ORPHANED_ACCOUNT, MISSING_MFA:
alert-only).

## Phase 6.5.3 — AI Risk Narrative Extension
Standalone CLI script (`generate_risk_narrative.py`), deliberately not
wired into `reconcile.py` or the reconciliation hook — must stay
optional/toggleable per the constraint in 6.5.3. Looks up a single
finding from the local SQLite ledger (same schema as the Athena table)
and sends it to Claude via Bedrock for a short risk narrative. First
attempt failed: the requested model ID isn't invocable via on-demand
throughput — newer Claude models on Bedrock require an inference-profile
ID (`us.` region-prefixed) instead of the raw model ID. Corrected to
`us.anthropic.claude-sonnet-4-5-20250929-v1:0`; validated end-to-end with
a real prompt/response round trip against a live `ORPHANED_ACCOUNT`
finding.

## Incident: Live GCP Credentials Leaked to Public Bucket
While doing a pre-cutover bucket sanity check, found three
`gha-creds-*.json` files in the publicly readable `reneebuilds.com`
bucket — the short-lived WIF federated-token credential files
`google-github-actions/auth@v2` creates in the GitHub Actions workspace
root each run. Root cause: adding `json` to the deploy workflow's glob
pattern (to get `status.json` deployed) unintentionally matched these
credential files too, since `auth@v2` writes them to the same directory
the upload step syncs from (`path: .`). Three separate pipeline runs,
three separate leaked credential files. Tokens were short-lived
(1-hour `access_token_lifetime` per Terraform config) but real and
scoped (bucket write, SA token creation) — genuine exposure regardless
of duration. **Notably, gitleaks never had a chance to catch this** —
its pre-commit hook only scans git commits; this upload path bypasses
git entirely via direct bucket sync, a real blind spot in the existing
secret-scanning coverage that's worth carrying into any future
CI/CD-adjacent secret-scanning decisions. Remediated: deleted all three
files from the bucket immediately; fixed the workflow glob to an
explicit allowlist (fixed extensions + literal `status.json`, no
wildcard `*.json`) so no future credential file can match regardless of
filename pattern. Side discovery during the fix: the *original* glob
had no `.js` extension at all, meaning `asciinema-player.min.js` had
never actually deployed despite being committed weeks earlier — fixed
in the same change.

## DNS Cutover — GitHub Pages to GCP (P5_tf_dns_cutover_ghpages_to_gcp)
First recorded attempt failed cleanly: `record_demo.sh` spawns a fresh
subshell, so `CF_ZONE`/`CF_TOKEN` (exported in an earlier terminal) weren't
present — all 4 apex A-record deletions failed with empty credentials, and
Terraform's own apply then surfaced two real config bugs: the Cloudflare
token lacked the "Zone Settings" permission needed to read/write SSL/TLS
mode (had DNS + Transform Rules, not Zone Settings — three distinct
permission groups, easy to under-scope), and `ttl = 300` was hardcoded on
both CNAME records regardless of proxy status — Cloudflare requires
`ttl = 1` ("automatic") whenever `proxied = true`. Net result of the first
attempt: nothing live changed, safe failure. Fixed both issues, re-derived
credentials, re-attempted — this time inside the recorded session as
intended. Second attempt: DNS deletion calls again reported `success:
false` despite valid credentials (cause not fully diagnosed — possibly a
response-parsing quirk, possibly already-applied by the time of the status
check), but the live DNS state confirmed the A records were in fact gone
and both CNAMEs correctly pointed at GCS, proxied. `ssl_mode` hit a
provider-level error (`prefetch_preload... cannot be set as read only`)
during a destroy-then-recreate forced by an earlier taint — investigation
showed the resource was tainted-but-actually-correct (same pattern as the
earlier ruleset incident), untainted rather than forced through another
risky replace.

**Real design correction discovered mid-incident:** the original plan set
SSL mode to "Flexible," accepting an unencrypted Cloudflare→GCS backend hop
as a deliberate, documented tradeoff. Live testing showed the zone was
still on "Full" (never actually changed) and the site was working
correctly anyway — investigation revealed "Full" mode (unlike "Full
Strict") validates only that the origin presents *a* valid certificate,
not that it matches the requested hostname. GCS's `storage.googleapis.com`
endpoint has a real, valid Google-issued cert; "Full" mode accepts it
without a hostname match. Result: genuine end-to-end encryption with zero
tradeoff, better than the originally planned "Flexible" approach — dropped
Flexible entirely, codified `ssl = "full"` in Terraform to match. Verified
end-to-end: `curl` with a browser User-Agent (plain `curl` gets Cloudflare
bot-challenged, a 403 with `cf-mitigated: challenge` — not a real failure,
confirmed via actual browser access working throughout) against both
`reneebuilds.com` and `www.reneebuilds.com` confirms all three ruleset
headers (HSTS, CSP, X-Content-Type-Options) firing correctly on both.
`infrastructure.html` updated to remove the now-stale "ruleset live but
unreachable" caveat.

## Incident: Recording Session Also Surfaced a Credential Leak (see above)
During pre-cutover bucket verification, found `gha-creds-*.json` files
publicly exposed in the hosting bucket — full incident and remediation
logged separately above ("Incident: Live GCP Credentials Leaked to Public
Bucket"), discovered and fixed in the same working session as the cutover,
before the cutover recording was made.

## CSP/Beacon Investigation, Cache-Control Root Cause Fix, Docs Pass Begins
Post-cutover DevTools check surfaced four apparent CSP violations
(Google Fonts blocked, Cloudflare Web Analytics beacon blocked, an
inline bot-challenge script blocked, integrity-hash mismatch on the
beacon). Fixed the ruleset's CSP to add `style-src`/`font-src` for
Google Fonts and `script-src` for the beacon domain per Cloudflare's
official Web Analytics docs — resolved the fonts issue, but the beacon
and inline-script errors persisted even after a full Cloudflare cache
purge (needed its own new token permission — "Cache Purge" — same
under-scoped-token pattern as the earlier SSL/TLS permission gap).

Root-caused the two remaining errors properly rather than guessing
further: the "computed hash" the browser reported for the beacon
script matched the well-known SHA-512 hash of an *empty string* —
meaning the browser was receiving zero bytes, not a different file.
Direct `curl` fetch from the server confirmed the real file and CORS
headers were both correct. Testing in a regular (non-private) window
with Firefox's own error text confirmed the actual cause: **Enhanced
Tracking Protection** silently blocking a known analytics domain — not
a misconfiguration at all, and consistent with Cloudflare's own
documented FAQ ("blocked by ad-blockers... Cloudflare is aware"). The
separate inline bot-challenge script (tied to zone Security Level, not
Web Analytics) embeds a fresh per-request token every load, so it can
never be allowlisted with a static CSP hash — inherent to using a
static Transform Rule (no per-request nonce generation without a
Worker). Both documented on `infrastructure.html` as expected,
non-bug interactions rather than left unexplained.

Added a placeholder favicon.ico (was 404ing, unrelated minor gap).

**Real root-cause fix, not a workaround:** traced the recurring
stale-header/stale-content confusion across this session (index.html
showing an old CSP after a ruleset update, the SRI-mismatch
investigation) back to the deploy pipeline applying a uniform
`cache-control: public, max-age=3600` to every uploaded file,
including HTML. Split the deploy workflow into two upload steps — HTML
and `status.json` now get `no-cache, must-revalidate`; static assets
(CSS/JS/images) keep the 1-hour cache. Verified via direct header
checks post-deploy.

**Closing documentation pass begins.** Found additional real drift
while gathering accurate source for the README: `.env.example`
referenced `BEDROCK_MODEL_ID` (wrong env var name — the actual script
reads `MCIG_BEDROCK_MODEL_ID`) with a stale model ID that would fail
the same inference-profile error hit earlier; `CLOUDFLARE_TUNNEL_NAME`/
`WEBHOOK_SUBDOMAIN` referenced a PIM webhook design that was never
built (deferred with Entra ID per ADR-006); and the status-page section
described a standalone Flask service on its own subdomain, not the
static `status.html`/`status.json` design actually shipped in 6.5.1.
All three corrected to match reality before README drafting began.

## Incident Addendum: Versioned Object Generations Also Needed Deletion
The original credential-leak remediation deleted the *current* version of
each `gha-creds-*.json` file, but the hosting bucket has object versioning
enabled (`versioning { enabled = true }` in Terraform) — meaning the prior
generations were still present and publicly fetchable via their
generation-specific URLs, discovered during a later review:
`gs://reneebuilds.com/gha-creds-*.json#<generation>`. Deleted explicitly
via `gcloud storage rm` with the generation number appended. Confirmed
clean via `gcloud storage ls -a`. Incident is now fully closed — the
original writeup's "deleted immediately" was accurate for current objects
but incomplete given versioning; worth remembering for any future
public-bucket secret exposure that this class of remediation isn't
finished until version history is checked too.

## Known Gap: sns_log_review.tf — Unverified IAM Grant, review_run() Untested Live

Recording two open items plainly rather than leaving them implicit:

1. **No `aws_iam_policy` or `aws_iam_role_policy` resource exists anywhere
   in this repo's terraform, for any SNS topic** — not for `SNS_TOPIC_ARN`,
   `CIRCUIT_BREAKER_SNS_TOPIC_ARN`, or the new `mcig-log-review` topic.
   Whatever currently grants the reconciliation engine's execution role
   `sns:Publish` on the first two topics isn't managed as IaC in this repo
   at all. It is genuinely unknown whether that role has publish rights on
   `mcig-log-review` — `sns_log_review.tf`'s own "IAM reminder" comment
   assumes a policy file exists to go find and update; it doesn't.

2. **`review_run()` has never been exercised end-to-end against live
   data.** Nothing in this log confirms an actual reconciliation run has
   triggered either the recurrence check or the volume-anomaly check, or
   that an email has ever actually arrived from `mcig-log-review`. If the
   IAM gap above is real, `publish_with_deadletter()` means a failure here
   fails closed into `deadletter_alerts.jsonl` rather than crashing a run
   — but that fallback path is untested too. Both items need a live
   verification pass before this feature can be called done.

## Cross-Project Athena Correlation — Root Cause Found and Fixed (okta-aws-siem-stage2 Side)

The zero-row join between `mcig_governance_findings` and okta-aws-siem-stage2's
`okta_siem_logs` (blocked at Handoff v6 §0) traced to a schema gap in
okta-aws-siem-stage2's own Glue table, not anything in this project's export path.

Real Okta System Log events carry the actor's identity in
`actor.alternateId` — there is no `actor.login` field in Okta's actual
schema. okta-aws-siem-stage2's `okta_siem_logs` table was defined with `actor struct<login,
displayName>`, missing `alternateId` entirely. With
`org.openx.data.jsonserde.JsonSerDe`, a declared struct field with no
matching JSON key deserializes to `NULL` silently, rather than erroring —
so `o.actor.login` returned `NULL` on every row, and the join predicate
(`m.okta_username = o.actor.login`) could never match anything. Confirmed
via `SHOW CREATE TABLE`, then via `SELECT actor ... LIMIT 5` showing
`login: null` on every row even post-fix, alongside a correctly populated
`alternateid`.

This is a pre-existing gap in okta-aws-siem-stage2, unrelated to `s3_ingest.py`,
`identity_map.json` resolution, or `shared_lake_export.tf`'s partition
config — all of which were re-verified correct during this investigation
and needed no changes. Confirms ADR-008's original caution about not
overclaiming an established cross-project pattern: this was the first
real query ever run against the join, and it surfaced a schema defect
nobody had previously exercised.

Fix applied in P3 (`project-3-okta-siem-stage2`, commit `8562493`... see
that repo's own build log for the fix commit and full verification
sequence). Confirmed via re-run: real joined rows returned, e.g.
`frank-true` (`ORPHANED_ACCOUNT`, `IDENTITY_MAP_DRIFT`) correctly matched
against real Okta event history (`user.session.start`,
`user.mfa.factor.activate`, etc.).

Recording: `mcig_p3_cross_project_correlation_debug.cast`. Screenshots:
real `terraform apply` diff (1 changed), `actor` struct post-fix, join
result set. Note: the recorded `terraform apply` correctly shows
`0 changed` — the actual state-changing apply was run and screenshotted
in an unrecorded verification pass immediately beforehand; the recording
demonstrates the resulting idempotency, not the change itself.

## GitHub Pages Never Actually Retired After the DNS Cutover

The "DNS Cutover — GitHub Pages to GCP" entry above closed out the DNS
side of the migration (A records removed, both CNAMEs pointed at GCS,
proxied). It did not close out the *GitHub Pages deployment itself* —
that gap sat unnoticed until a documentation-accuracy pass on
`ReneeBuildsTech.github.io` (prompted by `docs/Projects_Repo_Audit_Brief.md`
reading, correctly, like the site was still on GitHub Pages).

Verified via `gh api repos/ReneeBuildsTech/ReneeBuildsTech.github.io/pages`:
Pages was still fully enabled and `"status":"built"` for the same custom
domain (`reneebuilds.com`/`www`), with its HTTPS cert stuck in
`bad_authz` (permanently unable to renew, since DNS no longer points at
GitHub's Pages IPs). The repo's default `reneebuildstech.github.io`
fallback domain was still live and 301-redirecting to `reneebuilds.com`
— Pages was actively building on every push to `main`, not dormant. The
committed `CNAME` file is what kept it armed. Net effect: a full
duplicate copy of the site has been sitting on GitHub's infrastructure
this whole time, reachable only if Cloudflare's DNS/proxy ever changed
— silently unreachable by current routing, not by anything structurally
disabled.

Cross-checked the live site is genuinely GCP-served (not just claimed):
`curl` with a browser User-Agent against `https://reneebuilds.com`
returns `x-goog-generation`/`x-goog-storage-class` headers and a
Cloudflare `server` header — consistent with `infrastructure.html`'s
description and with the GCS bucket + Cloudflare DNS resources in this
repo's `terraform/gcp-hosting/main.tf`/`variables.tf`. That part of the
migration was real and correct; only the Pages-side teardown was missed.

Searched for any live reference to the raw `reneebuildstech.github.io`
fallback URL (which will 404 instead of 301-redirecting once Pages is
disabled) across all 10 locally-cloned portfolio repos — clean, only
repo-identity references (git remotes, WIF config), no actual hyperlinks
to it. Two acknowledged blind spots: the `gh` PAT in use at the time
could only see 2 of the 10 GitHub repos (fine-grained token scoped to
just `Sentinel` and `ReneeBuildsTech.github.io`), so 8 repos' *remote*
state (as opposed to local clones) went unchecked; and no visibility
into LinkedIn/resume/anything external. Proceeded anyway on explicit
confirmation: LinkedIn isn't built out yet, and nothing in locally
checked GitHub content links to the raw URL.

Remediation in `ReneeBuildsTech.github.io`, commit `ba6ef47` (message
amended to point back here): removed the `CNAME` file, and separately
deleted `Portfolio Site Architecture AWS Deployment.md` — an unrelated
stale planning doc for a different, never-implemented
S3/CloudFront/Route53/WordPress-Elementor architecture that predated and
was superseded by the actual GCP build (every checklist item in it was
unchecked). Also reworded `docs/Projects_Repo_Audit_Brief.md`'s
description of the site repo to stop reading as a current-hosting claim
(that file is gitignored/local-only, so no commit needed there).

Actually disabling Pages took three attempts. First, `DELETE
/repos/.../pages` failed with `403 Resource not accessible by personal
access token` — the fine-grained PAT had repo admin at the account
level but was never granted the `Pages` repository permission
specifically. Swapped in a new fine-grained PAT (Pages/Contents/Actions,
read and write, all 10 portfolio repos, expiring 2027-01-15 — confirmed
via the response's `Github-Authentication-Token-Expiration` header).
Retried: still `403`, this time with `X-Accepted-Github-Permissions:
pages=write,administration=write` in the response — the DELETE endpoint
needs both permissions, not just `Pages`. Added `Administration: read
and write` to the same PAT and retried again: past the permission wall,
but now a `422 Deactivating GitHub pages for this repository is not
allowed` — a GitHub-side restriction, specific to root `<user>.github.io`
repos, that has nothing to do with token scope and can't be worked
around via this API endpoint at all.

Resolved manually: on the repo's own Settings → Pages (not
`github.com/settings/pages`, which is the unrelated account-level
custom-domain-verification page — a real dead end hit first), "Build and
deployment" had Source = "Deploy from a branch" with Branch set to
`main`; changing Branch to "None" is what actually disables it for this
repo type. Confirmed via a fresh `GET /repos/.../pages`: clean `404`,
meaning the Pages resource no longer exists at all — no `status` field
to misread, no `https_certificate` block left over to worry about.
`https://reneebuildstech.github.io/` now correctly 404s instead of
301-redirecting; `https://reneebuilds.com` re-verified unaffected
(`200`, still GCS). Commit `01acf59` pushed to `origin/main`.

Worth remembering for next time a root `<user>.github.io` repo's Pages
needs disabling: skip straight to the repo-level Branch dropdown — the
DELETE API path doesn't work for this repo type regardless of token
scope.

## Reconciliation stall (2026-09-04) — trigger was fine, wrong interpreter

`mcig-reconcile.timer` alerted `RECONCILIATION_STALLED` (>247h since last
success, threshold 12h). Same session also diagnosed a paired
`IAMAuditorScanStale` alert in `iam-auditor-ai` — worth noting the two
looked like a shared/environmental cause (host reboot, dead credential)
at first glance, but turned out to be two unrelated causes that just
happened to surface together.

Ruled out first: no reboot since 2026-08-17 (`journalctl --list-boots`,
single continuous boot ID through the investigation date), and
`loginctl show-user $USER -p Linger` confirmed `Linger=yes` — so the
"systemd --user timer dies after logout without linger" hypothesis,
the leading suspicion going in, doesn't apply here.

`systemctl --user list-timers` showed `mcig-reconcile.timer` firing
exactly on its 6h cadence the entire time — the trigger was never
broken. `journalctl` showed every run since at least 2026-08-20 failing
with `ModuleNotFoundError` — first `dotenv`, then (from ~08-23, right
after the Sub-wave 1 Pushgateway-metrics commit landed) `prometheus_client`.
Both packages were confirmed correctly installed in `venv/`, matching
`requirements.txt` exactly — so the failure wasn't a missing dependency,
it was the wrong interpreter. `scripts/run_reconciliation.sh` invoked
the main reconcile step with bare `python3`; under `systemd --user`'s
minimal `PATH` (no venv activation), that resolves to `/usr/bin/python3`,
which has neither package. Reproduced directly:
`env -i PATH=/usr/bin:... python3 -c "import prometheus_client"` raises
the identical error. The fix pattern already existed two lines below in
the same file (the status-page step correctly used
`"${PROJECT_DIR}/venv/bin/python3"`) — the main invocation just never
matched it. Bug had existed since the script's creation (`b6aed6f`,
Phase 4.10); it only started erroring once code changes pulled in
packages the bare system interpreter never had.

Fixed in commit `363cfeb`: one-line change to use
`"${PROJECT_DIR}/venv/bin/python3"` for the reconcile invocation too.
Verified live, not just on a clean apply: manual `systemctl --user start
mcig-reconcile.service` completed `status=0/SUCCESS` with no import
errors; the next regularly-scheduled timer fire (18:00 EDT the same day)
was confirmed independently, not just assumed from the manual trigger.

`iam-auditor-ai`'s alert turned out to be a false "second occurrence" —
it wasn't a new incident at all, just the same crontab-disabled gap from
ITDR Sub-wave 1, still disabled, never actually re-enabled
(`logs/cron.log`'s last entry: 2026-07-18). Closed by migrating it off
cron onto a systemd user timer (`iam-auditor-scan.service`/`.timer`),
matching MIG's own pattern, specifically because cron gave zero
debugging signal for the original incident and systemd + journalctl is
what let this session pin an exact root cause quickly for MIG's half.
Full detail and live verification evidence in `iam-auditor-ai`'s own
`ITDR_WAVE_BUILD_LOG.md` (commit `504b388`).

Worth remembering: a timer firing on schedule doesn't mean the job is
succeeding — `systemctl list-timers`'s "LAST" timestamp only tells you
the trigger fired, not that the triggered service exited 0. Always check
`systemctl status <service>` / `journalctl -u <service>` for the actual
run outcome, not just the timer's own state.

## Status-Page Publish Silently Failing Since 2026-08-10 — Same Shape as the Interpreter Bug

Discovered while re-verifying the `ModuleNotFoundError` fix above: the
same 2026-09-05 run that confirmed reconciliation itself was healthy
again also showed `generate_status.py`'s publish step failing with a
`git push` rejection (`! [rejected] main -> main (fetch first)`).
Non-fatal by design — `run_reconciliation.sh` treats status-page
publish as best-effort and logs a WARNING rather than failing the run
— which is exactly why it went unnoticed for weeks instead of paging
anyone. Same failure shape as the interpreter bug above: a real defect
hiding behind a health signal (there, the timer firing; here, the
reconciliation service's own exit code) that only tells you the outer
layer is fine, not the thing you actually care about.

Root cause: two independent local clones of the same GitHub repo exist
on this host. `~/ReneeBuildsTech.github.io` is used for
manual portfolio-content edits (via Claude Code sessions) and stayed in
sync with `origin/main`. `~/site-content-actual` exists
solely for `generate_status.py` to write `status.json` and auto-commit
+ push — and it never pulled after its initial clone. Every manual edit
pushed from the other clone (5 commits, 2026-08-10 through 08-28: cert
roadmap updates, project-card status, an `.gitleaks.toml` cleanup, a
stale-CNAME/AWS-plan-doc removal) made `site-content-actual`'s base
stale, so its own auto-commits (one per successful reconciliation run:
08-10, 08-25, 09-04, 09-05) kept failing to push as non-fast-forwards.
Diagnosed read-only first — `git fetch` + `git log HEAD..origin/main` /
`git log origin/main..HEAD` plus `git merge-tree` (simulates a merge
without touching the working tree) confirmed zero file-level overlap
between the two sides (remote commits touched `about.html`,
`index.html`, `infrastructure.html`, `projects.html`,
`.gitleaks.toml`/`.gitleaksignore`, `CNAME`, `.gitignore`; local
commits touched only `status.json`) — so this was a clean divergence,
not a real conflict, and none of the local `status.json` snapshots were
lost content (fully regenerable from `db/mcig_ledger.db` + Athena, not
hand-authored).

Resolved: `git pull --rebase origin main` in `site-content-actual`
(zero conflicts, confirmed via `git status` and
`git merge-base --is-ancestor origin/main HEAD` before pushing), then
`git push origin main` — succeeded as a fast-forward
(`c772661..3ab63f8`).

Root-cause fix (`scripts/generate_status.py`): added
`git -C SITE_REPO_DIR pull --rebase origin main` before the commit/push
step, so this clone can no longer silently drift out of sync again.
First attempt placed the pull *after* `status.json` was already written
to disk, which made `git pull --rebase` fail outright
(`cannot pull with rebase: You have unstaged changes`) — moved it to
run *before* the file write instead. Verified live with two consecutive
manual `systemctl --user start mcig-reconcile.service` runs: both
pushed cleanly (`5516590..c8bc6a5` on the second, after confirming the
first fix attempt's failure mode and correcting it), `git status`
clean, `HEAD` matching `origin/main` after each.

The repurposed-clone-as-dedicated-automation-directory pattern itself
(a single-purpose clone with no human editing it) is fine — the actual
gap was the missing sync step, not the existence of two clones.
Considered pointing `generate_status.py` at the human-edited clone
instead, but rejected it: that directory can have interactive Claude
Code sessions active against it, and having a cron-triggered script
commit/push into a working tree someone else might be mid-edit in is a
worse failure mode than the one being fixed.

## mcig-heartbeat.service — Same Interpreter Bug, Caught Proactively This Time

While auditing every reference to the old pre-rewrite directory path
during the `-STALE-DO-NOT-USE` rename, found `mcig-heartbeat.service`'s
`ExecStart` was still `/usr/bin/python3 -m scripts.heartbeat` — the bare
system interpreter, same failure class as the `run_reconciliation.sh`
bug (`363cfeb`/`df02815`): under `systemd --user`'s minimal `PATH`, that
resolves to a Python with none of this project's dependencies.

Hadn't bitten yet only by luck — `scripts/heartbeat.py` happens not to
import anything venv-only (just `boto3`, stdlib, and this project's own
`config`/`ledger` modules, all of which the bare interpreter can't
actually resolve either, but hadn't been exercised in a way that
surfaced it). Fixed proactively rather than waiting for it to fail
silently the way the reconcile invocation did for weeks.

Fix: `ExecStart` changed to
`${PROJECT_DIR}/venv/bin/python3 -m scripts.heartbeat`
— same venv-python convention as the reconcile fix. `systemctl --user
daemon-reload` + `restart`, confirmed live: `status=0/SUCCESS`, and the
service's own log output confirms a genuine functional run, not just a
clean exit — `Last successful run: 2026-09-05T14:45:43.900196+00:00
(0.2 hours ago)` correctly read off this clone's own ledger (`config.db_path`,
itself only correct because of the `.env` `DB_PATH` fix made earlier
during the rename cleanup), then `Heartbeat OK — reconciliation running
on schedule`.

Note: this fix lives entirely in `~/.config/systemd/user/mcig-heartbeat.service`,
which is host configuration, not tracked in this repo — there is no
corresponding code diff. This entry is the fix's only record.

## GCP Coverage Expansion — Finding Type 1: Overly-Permissive IAM Role Bindings

New, multi-session effort (4 new GCP finding types, one per session, same
pacing discipline `ciem-engine`'s 12 sessions used) — full detail tracked
in `HANDOFF.md`, not duplicated here; this entry is a pointer, not the
record. `check_overly_permissive_iam_bindings()` (`scripts/diff.py`) flags
GCP's real basic/primitive roles (`roles/owner`, `roles/editor`) and
service-account impersonation roles (`roles/iam.serviceAccountUser`,
`roles/iam.serviceAccountTokenCreator`) — GCP's own analog of AWS's
wildcard/PassRole risk. Proven against `DENYLIST_ENTRY_28`'s real, live IAM
policy: the human account owner genuinely holds `roles/owner` today, a
real example, not a hypothetical.

Caught and fixed a real regression while building this: adding a 5th
`ThreadPoolExecutor` source to `reconcile.py` broke two existing
`test_failure_injection.py` tests, which only mocked the original 4
sources — the new, un-mocked `fetch_gcp_iam_bindings` attempted a real
WIF credential resolution and timed out. Fixed by mocking the new source
in every pre-existing test plus adding its own dedicated
failure-aborts-the-run test, matching every other source's coverage. Full
suite: `python -m pytest tests/ -q` → `78 passed`.

Also found and fixed this session, on request (see `HANDOFF.md` for full
detail): `config/identity_map.json`'s `orphan-svc` entry still referenced
the pre-rename lab project ID (`DENYLIST_ENTRY_28`), not the current
`DENYLIST_ENTRY_28` — a real, live drift bug that would presently have caused
a false `UNGOVERNED_SERVICE_ACCOUNT` finding. Updated to the real, live
service account email (`orphan-svc@DENYLIST_ENTRY_28.iam.gserviceaccount.com`,
re-verified against live `gcloud` output). Test fixtures (their own,
deliberately isolated `orphan-sa@DENYLIST_ENTRY_28...` identity) are
unaffected. Full suite re-run after: `78 passed`, unchanged.

## GCP Coverage Expansion — Finding Type 2: Service Account Key Rotation Drift

Full detail in `HANDOFF.md`, session 2 — this entry is a pointer.
`check_service_account_key_rotation_drift()` (`scripts/diff.py`) flags
`USER_MANAGED` service account keys older than 90 days (the real CIS
Google Cloud Platform Foundation Benchmark recommendation, not
invented). Investigated the real IAM Admin API live before building:
Cloud Asset Inventory's `search_all_resources` for
`iam.googleapis.com/ServiceAccountKey` — the same call
`get_service_accounts_with_keys()` already uses — returned zero results
on `DENYLIST_ENTRY_28` even for its two real `SYSTEM_MANAGED` keys, so this
uses the direct IAM Admin API instead
(`list_service_account_keys()`). Confirmed no "last used" field exists
anywhere in that API — the check is honestly scoped to key age, not
usage. Both real keys on the project are `SYSTEM_MANAGED` (Google's own
rotation cycle, correctly excluded); no real `USER_MANAGED` key exists
to test the positive case against (same org-policy block already
documented for `GCP_SA_KEY_SPRAWL`), so that branch is covered by
explicitly-labeled synthetic fixture data instead.

Applied the previous session's lesson proactively this time: the new
6th `ThreadPoolExecutor` source was mocked in every existing
`test_failure_injection.py` test *before* running the full suite, not
after a regression was found. Full suite: `87 passed`, no masked
failures.

## GCP Coverage Expansion — Finding Type 3: GCP-side IDENTITY_MAP_DRIFT Equivalent

Full detail in `HANDOFF.md` (untracked/gitignored, kept locally),
session 3 — this entry is a pointer. `check_gcp_identity_map_drift()`
(`scripts/diff.py`) mirrors `check_identity_map_drift()`'s two-direction
shape, but investigated rather than assumed symmetric with the AWS/Okta
side: `STALE_MAPPING` and `UNMAPPED_LIVE_PRINCIPAL` need two different
real GCP data sources. Confirmed live against `DENYLIST_ENTRY_28`:
`orphan-svc` (this project's only mapped `gcp_identity`, fixed in
finding type 1) holds zero real IAM bindings, so a bindings-based
comparison would have produced a false stale-mapping finding against a
correct mapping — `list_service_accounts()`'s real existence set is the
right basis for that direction instead, while `search_all_iam_policies`
is the right basis for `UNMAPPED_LIVE_PRINCIPAL` (two real, live
examples exist today: the human account owner and `DENYLIST_ENTRY_29`
itself, neither mapped).

Both real data sources needed were already fetched by existing sources
for other finding types — no new `GCPClient` method, fetch function, or
`ThreadPoolExecutor` source was needed at all, confirmed by re-running
`test_failure_injection.py` unmodified rather than assumed. A real bug
was caught in this session's own new tests (not production code) before
calling it done — two tests passed an empty service-account set that
incidentally triggered an unrelated stale-mapping finding neither was
checking for. Full suite: `97 passed`.

## GCP Coverage Expansion — Finding Type 4: Public GCS Bucket IAM Check (EFFORT COMPLETE)

Full detail in `HANDOFF.md` (untracked/gitignored, kept locally),
session 4 — this entry is a pointer. Last of the 4 locked-in finding
types for this effort; all four are now built, tested, and shipped.

Real finding, different in kind from every prior session: `DENYLIST_ENTRY_28`
has zero GCS buckets today, confirmed three independent ways
(`gcloud storage buckets list`, `gsutil ls`, CAI's own
`search_all_resources`), with the Storage API confirmed enabled — a
genuine "nothing here," not a permission gap. No real resource exists to
validate this check's logic against, positive or negative. Stopped and
asked before proceeding, given this repo's own documented history of a
real public-bucket-exposure incident — creating a real test bucket with
a deliberate public binding was a live option, mirroring this project's
own "plant a real drift fixture" pattern, but a genuinely consequential
one given that history. Decision: build against synthetic data only, no
live infra changes.

`check_public_gcs_buckets()` (`scripts/diff.py`) flags `allUsers`/
`allAuthenticatedUsers` bindings on GCS buckets — GCP's own real,
prefix-less special member identifiers. Deliberately distinct from
`OVERLY_PERMISSIVE_IAM_BINDING`: that check flags which role, regardless
of who; this one flags who, regardless of which role. Reuses
`get_iam_policy_bindings()`'s already-fetched data — no new fetch, no
new `GCPClient` method, and (checked, not assumed) no new dependency:
`google-cloud-storage` isn't installed in this project, and Cloud Asset
Inventory's already-proven, already-installed `search_all_iam_policies`
call plausibly covers bucket IAM policies for free, based on its
documented resource-type coverage and this effort's own established
multi-resource-type precedent — flagged honestly as the one piece of
this whole effort not independently live-verified, since no real bucket
exists to verify against. Confirmed (not assumed) no new
`test_failure_injection.py` mock was needed by running it unmodified.
Full suite: `107 passed`.
