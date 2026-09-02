# Multicloud Identity Governance & Entitlement Engine

> **Portfolio context:** Part of the [ReneeBuilds Identity & Compliance Platform](https://reneebuilds.com).
> Paired with [iam-auditor-ai (P4)](https://github.com/ReneeBuildsTech/iam-auditor-ai) for the ITDR Wave — shared observability, shared Alertmanager routing, and a cross-project Athena correlation dashboard.
> Exports findings into the same shared data lake consumed by [project-3-okta-siem-stage2 (P3)](https://github.com/ReneeBuildsTech/project-3-okta-siem-stage2).

---

## Portfolio Summary

Identity governance rarely fails inside one system — it fails in the gaps *between* systems: a user Okta deactivated but AWS never heard about, a GCP service account nobody ever put on a map, an AWS access key that's been dead for months but is still sitting there, deletable, unnoticed. MIG is a reconciliation and entitlement engine that treats those gaps as the actual attack surface: it pulls live state from Okta, AWS IAM, and GCP Cloud Asset Inventory / IAM Admin API on a 6-hour cadence, diffs it against a static identity map and against itself, and turns real drift into findings — some auto-remediated under a circuit breaker, the rest alerted for human review.

The ITDR Wave (`feature/observability-hardening`) extended this from a working reconciliation loop into a platform-wide detection-and-response layer: real Prometheus/Grafana/Alertmanager observability, a cross-project Athena correlation dashboard shared with `iam-auditor-ai`, and non-human-identity (NHI) governance that — in its first live run — caught the reconciliation engine's own GCP service account as ungoverned.

**Scope, stated plainly:** Okta + AWS + GCP. Microsoft Entra ID/Azure was the original three-plane design and is **explicitly deferred**, not built — six days were spent on a genuinely blocked Azure tenant-creation attempt (an undocumented Microsoft policy requiring a paid Entra ID P1/P2 license) before the scope was formally revised. Full reasoning: `docs/adr/ADR-006-scope-revision-aws-gcp-first.md`. This repo has zero Azure coverage; the paired `iam-auditor-ai` repo added Azure RBAC detection separately, and it's fixture-based there too — no live Azure tenant exists anywhere in this portfolio.

**Key capabilities:**
- **Reconciliation engine** — `identity_map.py` + `diff.py` + `reconcile.py`; 6 finding types spanning identity drift, credential hygiene, and non-human-identity governance (full list below)
- **Circuit-breaker-gated remediation** — `remediate.py` auto-remediates only `INACTIVE_CREDENTIAL` (AWS key deletion); everything else is alert-only; a run that would auto-remediate past a configured threshold halts entirely instead of acting at scale (`ADR-007`) — see Known Limitations for a real gap in how this engine is actually triggered
- **Full observability stack** — Prometheus + Grafana + Pushgateway in the `mig` namespace, metrics wired into every stage, real Prometheus queries confirmed rendering through Grafana's own datasource proxy
- **Shared Alertmanager routing** — this repo's and `iam-auditor-ai`'s Prometheus instances both route to one shared Alertmanager; both namespaces' alerts independently verified `pending` → `firing` → `active`
- **Cross-project ITDR correlation** — a shared Athena catalog joins this repo's findings against `iam-auditor-ai`'s; the join is real and code-verified, with an honestly-documented zero-live-fired-rows caveat (below)
- **NHI governance** — `UNGOVERNED_SERVICE_ACCOUNT` extends the entitlement engine to GCP service accounts, GCP-only by design; its live-fire proof was catching the reconciliation engine's *own* service account as ungoverned
- **Public status page** — static, no-auth, Athena-backed (`generate_status.py`), deployed to GCS via a WIF-federated GitHub Actions pipeline — separate infrastructure from the governance engine itself
- **Optional AI risk narrative** — Bedrock/Claude-generated findings narratives (`generate_risk_narrative.py`), explicitly standalone and toggleable, not wired into the core engine

---

## Threat Model

MIG has no standalone `THREAT_MODEL.md`; the reasoning below is reconstructed from real decisions already made and documented in the ADRs and build logs, not a separate document written after the fact.

**Adversary:** not a single attacker, but *drift itself* — an identity or credential whose access silently outlives the event that should have revoked it, across three separately-governed planes that don't automatically reconcile with each other.

**Attack vectors addressed:**
- An identity deactivated or absent in Okta (the canonical source, per `ADR-001` as revised by `ADR-006`) that's still live in AWS IAM or GCP — `ORPHANED_ACCOUNT`
- An active AWS IAM user with no MFA factor enrolled — `MISSING_MFA`
- An AWS access key that's inactive but not deleted — still a credential that exists and could be reactivated or leaked — `INACTIVE_CREDENTIAL`
- `identity_map.json` (the static config mapping identities across planes) drifting from live reality in either direction — a stale mapping pointing at an identity that's gone, or a live identity with no mapping at all — `IDENTITY_MAP_DRIFT` (`STALE_MAPPING` / `UNMAPPED_LIVE_USER`)
- Un-inventoried GCP service account keys — `GCP_SA_KEY_SPRAWL` (fixture-simulated; the lab's GCP org policy blocks real service-account-key creation, stated here rather than left implicit)
- A live, enabled GCP service account with no entry in the governance map at all — including, in its first real run, the reconciliation engine's own identity — `UNGOVERNED_SERVICE_ACCOUNT`

**Detection boundary:** reconciles Okta + AWS IAM + GCP on a 6-hour scheduled cadence, not real-time. Does not cover: Azure/Entra ID (deferred, `ADR-006`), AWS IAM role governance, an MFA-equivalent check for non-human identities, or extending `INACTIVE_CREDENTIAL`-style checks to IAM roles — all named explicitly out of scope during Sub-wave 4 rather than left ambiguous.

---

## Operational Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          Reconciliation Engine                          │
│                        RHEL 10 VM · Python 3.12                         │
│                                                                         │
│  reconcile.py (systemd timer, every 6h)                                 │
│  4 concurrent sources: okta · aws · gcp · gcp_service_accounts          │
│       │                                                                 │
│       ▼                                                                 │
│  diff.py ──► 6 finding types                                            │
│       │                                                                 │
│       ▼                                                                 │
│  ledger.py (SQLite) — idempotent: run_timestamp + finding_id            │
│  (ADR-002's adapted pattern)                                            │
│       │                                                                 │
│       ├──────────────► remediate.py                                     │
│       │               circuit breaker (ADR-007); only                   │
│       │               INACTIVE_CREDENTIAL is auto-remediated,           │
│       │               everything else is alert-only                     │
│       ▼                                                                 │
│       s3_ingest.py — own bucket + review_run() log-review +             │
│         shared-lake export (ADR-008)                                    │
└─────────────────────────────────────────────────────────────────────────┘

      │                                            (fan-out, not boxed)
      ▼
Amazon SNS (findings, circuit-breaker, log-review alerts)
AWS Glue + Athena — mcig_findings_db (own) + okta_siem_db (shared)
      │
      ▼
QuickSight / status.json (public status page)
```

```
┌─────────────────────────────────────────────────────────────────────────┐
│             ITDR Wave: Observability & Cross-Project Layer              │
│                                                                         │
│  mig namespace (k3s, rhel10-iam.local), NodePort 30091                  │
│  Pushgateway ◄── metrics.py (best-effort, non-blocking)                 │
│       │                                                                 │
│       ▼                                                                 │
│  Prometheus ──► Grafana (own dashboard + Athena datasource)             │
│       │                                                                 │
│       ▼                                                                 │
│  shared Alertmanager (keycloak namespace, same cluster)                 │
│       ▲                                                                 │
│       │  same routing pattern, same cluster                             │
│  Prometheus ◄── iam-auditor namespace (peer, NodePort 30092)            │
│                                                                         │
│  Cross-project correlation (hosted here, in this Grafana):              │
│  mcig_governance_findings (this repo) ⋈ iam_auditor_findings            │
│  (iam-auditor-ai) — same okta_siem_db catalog, joined via Athena.       │
│  Zero live-fired rows to date — this lab's flagged identities           │
│  don't currently overlap with real IAM users in the shared              │
│  AWS account, a documented data-overlap gap, not a defect.              │
└─────────────────────────────────────────────────────────────────────────┘
```

**Separate, secondary infrastructure — portfolio delivery, not the governance engine itself:** `terraform/gcp-hosting/` provisions a GCS static bucket + Cloudflare DNS/SSL/security-headers ruleset serving `reneebuilds.com`, deployed via a WIF-federated GitHub Actions pipeline (no long-lived GCP keys). `generate_status.py` renders `status.json` from real Athena data after every successful reconciliation run — a public, no-auth summary, not a management interface.

---

## Component Breakdown

- **Identity Map** (`scripts/identity_map.py`) — resolves `config/identity_map.json`'s static cross-plane mapping (`canonical_id` linking Okta/AWS/GCP identities) against live source data.
- **Diff Engine** (`scripts/diff.py`) — the core comparison logic. Six finding types: `ORPHANED_ACCOUNT`, `MISSING_MFA`, `INACTIVE_CREDENTIAL`, `GCP_SA_KEY_SPRAWL` (fixture-simulated), `IDENTITY_MAP_DRIFT` (two subtypes: `STALE_MAPPING`, `UNMAPPED_LIVE_USER`), `UNGOVERNED_SERVICE_ACCOUNT` (GCP-only, reuses `IDENTITY_MAP_DRIFT`'s live-vs-static comparison pattern).
- **Reconciliation Orchestrator** (`scripts/reconcile.py`) — four `ThreadPoolExecutor` sources (`fetch_okta`, `fetch_aws`, `fetch_gcp`, `fetch_gcp_service_accounts`); any one source's failure aborts the entire run (verified via `tests/test_failure_injection.py`, 6 cases).
- **Ledger** (`scripts/ledger.py`) — SQLite persistence; idempotent on a `run_timestamp + finding_id` composite key (the adapted pattern from `ADR-002`, originally written for a different mechanism entirely — see that ADR's own adaptation note); bounded queries (`get_recent_findings`, `get_occurrences_for_finding`) added specifically to back the automated log-review path without an unbounded table scan on every run.
- **Remediation Engine** (`scripts/remediate.py`) — real remediation posture, verified against the code: only `INACTIVE_CREDENTIAL` is auto-remediated (deletes an already-inactive AWS access key); `ORPHANED_ACCOUNT`, `MISSING_MFA`, `GCP_SA_KEY_SPRAWL`, and `IDENTITY_MAP_DRIFT` are alert-only. A circuit breaker (`ADR-007`, default threshold 5) halts *all* auto-remediation for a run and fires a distinct `CIRCUIT_BREAKER_TRIPPED` alert if candidates exceed it. **`ADR-004`'s original text describes Okta deactivation as the sole automated action — that's now stale against this real code; see `ADR-004`'s own revision note.** Also see Known Limitations: this engine currently has no production trigger.
- **Alerting** (`scripts/alerting.py`) — `publish_with_deadletter()` wraps every SNS publish; a failure is dead-lettered to a local JSON Lines file and logged rather than crashing a run mid-report.
- **S3 Ingest** (`scripts/s3_ingest.py`) — writes findings to this repo's own bucket as date-partitioned JSON Lines; `review_run()` runs an automated `RECURRING`/`VOLUME_ANOMALY` check against ledger history after every ingest, firing to a dedicated log-review SNS topic; `export_to_shared_lake()` (`ADR-008`) copies findings into P3's shared catalog for cross-project correlation, failing closed (dead-lettered, not raised) if that catalog is unreachable.
- **Heartbeat** (`scripts/heartbeat.py`) — meta-monitoring layer; fires `RECONCILIATION_STALLED` if no successful run completes within `HEARTBEAT_MAX_HOURS` (12) — catches failures the main pipeline can't detect about itself (auth expiry, timer misconfiguration, a crashed process).
- **Metrics** (`scripts/metrics.py`) — Prometheus counters/gauges/histograms wrapping `reconcile.py`/`remediate.py`/`alerting.py`'s real outcomes, pushed best-effort to a Pushgateway; a metrics outage can never fail the pipeline it's describing.
- **Status Page Generator** (`scripts/generate_status.py`) — renders `status.json` (finding-type summary, last-run timestamp, recent findings) from real Athena data; hooked into `run_reconciliation.sh`, gated on a successful run — a static page, not a Flask app (this repo has no dashboard server).
- **AI Risk Narrative** (`scripts/generate_risk_narrative.py`) — Bedrock/Claude-generated narrative extension, gated behind `ENABLE_AI_NARRATIVES`, explicitly standalone — described this way deliberately, not oversold as a core capability.
- **RBAC Audit** (`k8s/rbac_audit.sh`) — live per-workload RBAC sweep; queries the live ConfigMap's actual data, not the source file on disk — a bug this exact discipline caught in the audit script's own first draft.

---

## Technology Stack

| Layer | Technology | Justification |
|---|---|---|
| Language | Python 3.12 | `boto3`, Okta SDK, `google-cloud-*` clients; `ThreadPoolExecutor` for concurrent source fetches |
| Identity sources | Okta API, AWS IAM, GCP Cloud Asset Inventory + IAM Admin API | Three independently-governed planes reconciled against one static map |
| Persistence | SQLite (`db/`) | Idempotent composite-key ledger; no RDS dependency for a single-host pipeline |
| IaC (identity federation) | Terraform (`terraform/wif/`) | GCP Workload Identity Federation pool/provider — the AWS `DENYLIST_ENTRY_27` identity authenticates to GCP with no long-lived GCP service account key |
| IaC (hosting) | Terraform (`terraform/gcp-hosting/`) | GCS static site + Cloudflare DNS/SSL/security-headers ruleset + WIF-federated GitHub Actions deploy |
| IaC (shared data lake) | Terraform (`terraform/shared_lake_export.tf`, `terraform/sns_log_review.tf`) | Glue table in P3's shared catalog (`ADR-008`); dedicated log-review SNS topic |
| Analytics | AWS Glue + Athena | Own dedicated table (`mcig_findings_db.findings`) plus a shared table (`mcig_governance_findings`) for cross-project correlation |
| Observability | Prometheus + Grafana + Pushgateway (k3s) | Host-side pipeline has no in-cluster workload to scrape directly; Pushgateway bridges the gap |
| Alerting routing | Shared Alertmanager (`keycloak` namespace, same cluster) | Same shared instance `iam-auditor-ai`'s Prometheus also routes to |
| IaC (observability) | Ansible (`kubernetes.core.k8s`) | Dashboards + alerting rules provisioned as code, not manual `kubectl`/ConfigMap edits |
| Scheduler | systemd user timer (6h cadence, `Persistent=true`) | Catches up on missed runs; `loginctl linger` keeps it running when logged out |
| AI (optional) | Amazon Bedrock — Claude | Standalone risk-narrative extension, gated behind `ENABLE_AI_NARRATIVES`, never blocking the core engine |
| Runtime | RHEL 10 VM | Same host as `iam-auditor-ai`, `keycloak-iam-lab`, and other portfolio projects sharing the k3s cluster |

---

## Security & Governance Controls

MIG has no `COMPLIANCE.md` or formal regulatory-framework mapping — this table lists real, implemented controls with their real source file, not a compliance-framework citation this repo doesn't actually document anywhere else.

| Control | Implementation | File |
|---|---|---|
| Automated remediation circuit breaker | Halts *all* auto-remediation for a run and fires a distinct alert if candidates exceed a configured threshold (default 5) | `scripts/remediate.py`, `ADR-007` |
| Remediation scope limited to reversible, low-blast-radius actions | Only `INACTIVE_CREDENTIAL` is auto-remediated; all other finding types are alert-only, requiring human judgment | `scripts/remediate.py` (see `ADR-004`'s revision note on this) |
| `NetworkPolicy` default-deny, negative-tested | Per-pod-scoped allow-lists for Prometheus/Pushgateway/Grafana; a throwaway unlabeled pod confirmed denied (`curl: (7)`) against all three Services | `k8s/*/network-policy.yaml`, `ITDR_WAVE_BUILD_LOG.md` |
| RBAC least-privilege, live-audited | `automountServiceAccountToken: false` on all three observability pods; live `kubectl auth can-i --list` confirms no elevated grants | `k8s/rbac_audit.sh` |
| Dead-letter alerting | SNS publish failures fail closed to a local JSON Lines file rather than crashing a run mid-report | `scripts/alerting.py` |
| Automated log-review anomaly detection | `RECURRING` (unresolved finding persisting across runs) and `VOLUME_ANOMALY` (finding count spikes vs. rolling average) checks, dedicated SNS topic | `scripts/s3_ingest.py::review_run()` |
| Meta-monitoring heartbeat | Fires if no successful run completes within 12 hours — catches pipeline failures invisible to the pipeline itself | `scripts/heartbeat.py` |
| Verification methodology | Five standing habits, each cited against real build-log evidence rather than asserted in the abstract | `docs/adr/ADR-009-verification-methodology.md` |

---

## Known Limitations

- **`RemediationEngine` has no production trigger.** It's only ever instantiated by `tests/test_circuit_breaker.py` — `run_reconciliation.sh` calls `reconcile.py` only. The circuit breaker and `INACTIVE_CREDENTIAL` auto-remediation described above are real, tested code paths with zero scheduled invocation today.
- **`ADR-004` is stale against the real `remediate.py` code** — its "Okta deactivation is the sole automated remediation action" text no longer matches `AUTO_REMEDIATE_TYPES`/`ALERT_ONLY_TYPES`. Flagged directly in that ADR's own revision note, not just here.
- **Cross-project correlation has zero live-fired rows to date.** The join (`mcig_governance_findings` ⋈ `iam_auditor_findings`) is real and code-verified; this lab's flagged identities don't currently overlap with real IAM users in the shared AWS account.
- **`okta_siem_logs`** (P3's data, backing the session/token signal panel) **is a static historical snapshot** (through 2026-08-06), not a live feed — that source pipeline is confirmed stopped, not merely quiet.
- **`GCP_SA_KEY_SPRAWL` is fixture-simulated** — this lab's GCP org policy blocks real service-account-key creation, so this finding type has never fired against genuinely live key data.
- **NHI governance covers GCP service accounts only.** AWS IAM role governance, redefining `ORPHANED_ACCOUNT` for real service accounts, an MFA-equivalent check for NHIs, and extending `INACTIVE_CREDENTIAL` to IAM roles are all named explicitly out of scope, not silently dropped.
- **Azure/Entra ID has zero coverage in this repo**, by design (`ADR-006`). The paired `iam-auditor-ai` repo's `azure_rbac` detection is the only Azure-adjacent work in this portfolio, and it's fixture-based too.

---

## Prerequisites

- AWS account with IAM, S3, SNS, Glue, and Athena access under the `DENYLIST_ENTRY_27` identity
- Okta org with an admin-scoped API token (lifecycle actions require it)
- Two GCP projects (`ADR-005`) — a lab project (service accounts, WIF federation) and a hosting project (static site), kept IAM-isolated from each other
- GCP Workload Identity Federation pool federated to the AWS `DENYLIST_ENTRY_27` identity — no long-lived GCP service account keys
- Cloudflare account (DNS zone) — hosting only, not required for the core reconciliation pipeline
- Python 3.12 with pip
- Optional: k3s cluster access + Ansible — only for the observability stack, not the core pipeline — see `k8s/README.md`

---

## Deployment

```bash
# 1. Clone
git clone https://github.com/ReneeBuildsTech/multicloud-identity-governance.git
cd multicloud-identity-governance

# 2. Virtual environment
python3 -m venv venv && source venv/bin/activate

# 3. Dependencies
pip install -r requirements.txt

# 4. Configure
cp .env.example .env
# Required vars include AWS_REGION, AWS_ACCOUNT_ID, S3_DATA_LAKE_BUCKET,
# OKTA_DOMAIN, OKTA_SECRET_ARN, GCP_LAB_PROJECT_ID, GCP_SECRET_ARN,
# GLUE_DATABASE, ATHENA_RESULTS_BUCKET — see .env.example for the full list

# 5. Terraform — applied as separate concerns, not one root module
cd terraform/wif && terraform init && terraform apply        # GCP WIF federation
cd ../gcp-hosting && terraform init && terraform apply         # static site hosting
cd .. && terraform init && terraform apply -target=aws_glue_catalog_table.mcig_governance_findings
                                                                # shared lake export (ADR-008)

# 6. Run once, manually, before scheduling
cd /path/to/multicloud-identity-governance
source venv/bin/activate
python3 -m scripts.reconcile

# 7. Install the systemd timer (6h cadence) — user-level units, not
#    committed to this repo; see run_reconciliation.sh and
#    ITDR_WAVE_BUILD_LOG.md for the real unit definitions
loginctl enable-linger "$(whoami)"
# systemctl --user enable --now mcig-reconcile.timer

# 8. Optional: observability stack (Prometheus/Grafana/Alertmanager)
GRAFANA_PW=$(openssl rand -base64 18 | tr -d '/+=')
ansible-playbook -i ansible/inventory/hosts.ini \
  ansible/playbooks/provision_mig_observability.yml \
  -e "grafana_admin_password=${GRAFANA_PW}"
```

---

## Verification

```bash
# Full test suite — 70 tests, real output confirmed live
source venv/bin/activate && python -m pytest tests/ -q

# Run a real reconciliation
python3 -m scripts.reconcile

# Verify findings in the ledger
sqlite3 db/*.db "SELECT finding_type, COUNT(*) FROM findings GROUP BY finding_type;"

# Verify S3 ingestion
aws s3 ls s3://<your-bucket>/findings/ --recursive | tail -5

# Verify the public status page
curl https://reneebuilds.com/status.json | python3 -m json.tool

# If the observability stack is deployed:
kubectl get pods -n mig
kubectl get pods -n keycloak -l app=alertmanager   # shared Alertmanager
```

---

## Repository Structure

```
multicloud-identity-governance/
├── scripts/
│   ├── identity_map.py             # Static map ↔ live-source resolution
│   ├── diff.py                     # Core comparison logic — 6 finding types
│   ├── reconcile.py                # Orchestration entrypoint — 4 concurrent sources
│   ├── remediate.py                # Circuit-breaker-gated remediation (1 auto type, 4 alert-only)
│   ├── ledger.py                   # SQLite persistence — idempotent composite key
│   ├── alerting.py                 # publish_with_deadletter() — dead-letter on SNS failure
│   ├── s3_ingest.py                # Own bucket export + log-review + shared-lake export (ADR-008)
│   ├── heartbeat.py                # Meta-monitoring — stalled-pipeline detection
│   ├── metrics.py                  # Prometheus instrumentation — best-effort, non-blocking
│   ├── generate_status.py          # Static status page data generator
│   ├── generate_risk_narrative.py  # Optional Bedrock AI narrative — standalone, not core
│   ├── config.py                   # Env var + Secrets Manager resolution
│   └── clients/                    # okta_client.py, aws_client.py, gcp_client.py
├── tests/                          # 70 tests — diff, remediation, idempotency, failure
│                                    # injection, circuit breaker, identity-map drift,
│                                    # log review, shared export, ungoverned service accounts
├── terraform/
│   ├── wif/                        # GCP Workload Identity Federation
│   ├── gcp-hosting/                # Static site + Cloudflare
│   ├── shared_lake_export.tf       # Shared Glue tables (ADR-008) — own + iam-auditor-ai's
│   └── sns_log_review.tf           # Dedicated log-review SNS topic
├── k8s/                            # Prometheus/Pushgateway/Grafana manifests + RBAC audit
│                                    # — see k8s/README.md
├── ansible/                        # Provisions k8s/ as code (kubernetes.core.k8s)
├── config/
│   └── identity_map.json           # Static cross-plane identity map
├── docs/
│   └── adr/                        # 10 ADRs — identity/reconciliation decisions (001–007),
│                                    # shared data lake export (008), verification
│                                    # methodology (009), platform-wide observability (010)
├── db/                              # SQLite ledger (gitignored)
├── logs/                            # Reconciliation run logs (gitignored)
├── .env.example                    # Safe config template — no secrets
├── requirements.txt
├── CLAUDE.md                       # Project instructions/conventions
├── BUILD_LOG.md                    # Chronological build history, Phases 0–6.5
└── ITDR_WAVE_BUILD_LOG.md          # ITDR Wave build log, Sub-waves 1–4
```

---

## Related Projects

| Project | Repo | Relationship |
|---|---|---|
| iam-auditor-ai (P4) | [ReneeBuildsTech/iam-auditor-ai](https://github.com/ReneeBuildsTech/iam-auditor-ai) | ITDR Wave peer — shared Alertmanager routing (`keycloak` namespace) and a cross-project Athena correlation dashboard (`mcig_governance_findings` ⋈ `iam_auditor_findings`, hosted in this repo's Grafana); zero live-fired correlation rows to date, a documented data-overlap gap in current lab data, not a defect |
| project-3-okta-siem-stage2 (P3) | [ReneeBuildsTech/project-3-okta-siem-stage2](https://github.com/ReneeBuildsTech/project-3-okta-siem-stage2) | Owns the shared `org-siem-logs` S3 bucket and Glue catalog this repo exports into (`ADR-008`); also the source of the historical Okta session/token signal panel (data through 2026-08-06, confirmed stopped, not live) |

- **Author:** [ReneeBuilds.com](https://reneebuilds.com)
