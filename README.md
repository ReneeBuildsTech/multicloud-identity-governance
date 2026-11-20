# Multicloud Identity Governance & Entitlement Engine

> **Portfolio context:** Part of the [ReneeBuilds Identity & Compliance Platform](https://reneebuilds.com).
> Paired with [iam-auditor-ai](https://github.com/ReneeBuildsTech/iam-auditor-ai) for the ITDR Wave: shared observability, shared Alertmanager routing, and a cross-project Athena correlation dashboard.
> Exports findings into the same shared data lake consumed by [okta-aws-siem-stage2](https://github.com/ReneeBuildsTech/okta-aws-siem-stage2).

---

## Portfolio Summary

Identity governance rarely fails inside one system — it fails in the gaps *between* systems: a user Okta deactivated but AWS never heard about, a GCP service account nobody ever put on a map, an AWS access key that's been dead for months but is still sitting there, deletable, unnoticed. MIG is a reconciliation and entitlement engine that treats those gaps as the actual attack surface: it pulls live state from Okta, AWS IAM, and GCP Cloud Asset Inventory / IAM Admin API on a 6-hour cadence, diffs it against a static identity map and against itself, and turns real drift into findings — some auto-remediated under a circuit breaker, most alerted for human review.

After the core reconciliation loop was working, I extended it into the ITDR Wave: a detection-and-response layer with Prometheus/Grafana/Alertmanager observability, a cross-project Athena correlation dashboard shared with `iam-auditor-ai`, and non-human-identity (NHI) governance. In its first live run, the NHI check flagged the reconciliation engine's own GCP service account as ungoverned.

All five sub-waves are complete and merged into `main`. The closing narrative is in `ADR-010`, and `ADR-009` documents how I verified each step.

**Scope:** Okta, AWS, and GCP. Microsoft Entra ID/Azure was part of the original three-plane design, but I deferred it after spending six days on a tenant-creation attempt that was blocked by an undocumented Microsoft policy requiring a paid Entra ID P1/P2 license. Full reasoning: `docs/adr/ADR-006-scope-revision-aws-gcp-first.md`.

This repo has zero Azure coverage. The paired `iam-auditor-ai` repo adds Azure RBAC detection, but it's fixture-based, and no live Azure tenant exists anywhere in my portfolio.

**Key capabilities:**
- **Reconciliation engine** — `identity_map.py` + `diff.py` + `reconcile.py`; 10 finding types (two with subtypes) spanning identity drift, credential hygiene, GCP IAM/resource posture, and non-human-identity governance (full list below)
- **Circuit-breaker-gated remediation** — `remediate.py` auto-remediates only `INACTIVE_CREDENTIAL` (AWS key deletion). `MISSING_MFA`, `ORPHANED_ACCOUNT`, `GCP_SA_KEY_SPRAWL`, and `IDENTITY_MAP_DRIFT` are alert-only, and the remaining finding types aren't wired into either path yet. A run that would auto-remediate past a configured threshold halts entirely instead of acting at scale (`ADR-007`). The engine also has no production trigger yet (see Known Limitations).
- **Full observability stack** — Prometheus + Grafana + Pushgateway in the `mig` namespace, metrics wired into every stage, Prometheus queries confirmed rendering through Grafana's datasource proxy
- **Shared Alertmanager routing** — this repo's and `iam-auditor-ai`'s Prometheus instances both route to one shared Alertmanager; both namespaces' alerts independently verified `pending` → `firing` → `active`
- **Cross-project ITDR correlation** — a shared Athena catalog joins this repo's findings against `iam-auditor-ai`'s. No live rows have fired yet (see Known Limitations).
- **NHI governance** — `UNGOVERNED_SERVICE_ACCOUNT` extends the entitlement engine to GCP service accounts, GCP-only by design; its live-fire proof was catching the reconciliation engine's *own* service account as ungoverned
- **Public status page** — static, no-auth, Athena-backed (`generate_status.py`), deployed to GCS via a WIF-federated GitHub Actions pipeline — separate infrastructure from the governance engine itself
- **Optional AI risk narrative** — Bedrock/Claude-generated findings narratives (`generate_risk_narrative.py`), standalone and run on demand; not wired into the core engine

---

## Threat Model

There's no standalone threat model document for MIG. This section is drawn from decisions recorded in the ADRs and build logs.

**Adversary:** not a single attacker, but *drift itself* — an identity or credential whose access silently outlives the event that should have revoked it, across three separately-governed planes that don't automatically reconcile with each other.

**Attack vectors addressed:**
- An identity deactivated or absent in Okta (the canonical source, per `ADR-001` as revised by `ADR-006`) that's still live in AWS IAM or GCP — `ORPHANED_ACCOUNT`
- An active AWS IAM user with no MFA factor enrolled — `MISSING_MFA`
- An AWS access key that's inactive but not deleted, so it still exists and could be reactivated or leaked — `INACTIVE_CREDENTIAL`
- `identity_map.json` (the static config mapping identities across planes) drifting from live reality in either direction, either a stale mapping pointing at an identity that's gone or a live identity with no mapping at all — `IDENTITY_MAP_DRIFT` (`STALE_MAPPING` / `UNMAPPED_LIVE_USER`)
- Un-inventoried GCP service account keys — `GCP_SA_KEY_SPRAWL` (fixture-simulated; the lab's GCP org policy blocks real service-account-key creation)
- A live, enabled GCP service account with no entry in the governance map at all (in its first real run, this caught the reconciliation engine's own identity) — `UNGOVERNED_SERVICE_ACCOUNT`
- An overly-permissive GCP IAM role binding (`roles/owner`, `roles/editor`, and other broad/primitive grants) — `OVERLY_PERMISSIVE_IAM_BINDING` (live-verified: flagged the one real `roles/owner` binding in the lab project's IAM policy)
- A GCP service account's user-managed key older than the 90-day CIS-recommended threshold — `GCP_SA_KEY_ROTATION_DRIFT` (negative case live-verified; positive case fixture-simulated — same org-policy constraint as `GCP_SA_KEY_SPRAWL` blocks a real overdue key from existing to test against)
- `identity_map.json` drift on the GCP plane (IAM bindings and the service account inventory stand in for Okta users) — `GCP_IDENTITY_MAP_DRIFT` (`STALE_MAPPING` / `UNMAPPED_LIVE_PRINCIPAL`). `UNMAPPED_LIVE_PRINCIPAL` was live-verified against 2 real unmapped principals; `STALE_MAPPING`'s positive case is fixture-simulated.
- A GCS bucket exposed to `allUsers`/`allAuthenticatedUsers` — `PUBLIC_GCS_BUCKET` (synthetic-only: no real bucket exists in the lab project, and I tested against labeled fixture data rather than create a real public bucket just to prove a check)

**Detection boundary:** reconciles Okta + AWS IAM + GCP on a 6-hour scheduled cadence, not real-time. GCP coverage spans service account inventory, IAM role bindings, key age, identity-map drift, and public bucket exposure — not just service-account governance. Does not cover: Azure/Entra ID (deferred, `ADR-006`), AWS IAM role governance, an MFA-equivalent check for non-human identities, or extending `INACTIVE_CREDENTIAL`-style checks to IAM roles — all ruled out of scope during Sub-wave 4.

---

## Operational Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          Reconciliation Engine                          │
│                        RHEL 10 VM · Python 3.12                         │
│                                                                         │
│  reconcile.py (systemd timer, every 6h)                                 │
│  6 sources, 3 in parallel: okta · aws · gcp ·                           │
│  gcp_service_accounts · gcp_iam_bindings · gcp_key_metadata             │
│       │                                                                 │
│       ▼                                                                 │
│  diff.py ──► 10 finding types (two with subtypes)                       │
│       │                                                                 │
│       ▼                                                                 │
│  ledger.py (SQLite) — idempotent: run_timestamp + finding_id            │
│  (ADR-002's adapted pattern)                                            │
│       │                                                                 │
│       ├──────────────► remediate.py                                     │
│       │               circuit breaker (ADR-007); only                   │
│       │               INACTIVE_CREDENTIAL is auto-remediated,           │
│       │               others: alert-only or unwired                     │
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

**Separate, secondary infrastructure — portfolio delivery, not the governance engine itself:** `terraform/gcp-hosting/` provisions a GCS static bucket + Cloudflare DNS/SSL/security-headers ruleset serving `reneebuilds.com`, deployed via a WIF-federated GitHub Actions pipeline (no long-lived GCP keys). `generate_status.py` renders `status.json` from Athena data after every successful reconciliation run — a public, no-auth summary, not a management interface.

---

## Component Breakdown

- **Identity Map** (`scripts/identity_map.py`) — resolves `config/identity_map.json`'s static cross-plane mapping (`canonical_id` linking Okta/AWS/GCP identities) against live source data. The GCP project in the map is a `${GCP_LAB_PROJECT_ID}` token filled in from the environment at load time, and loading fails with a clear error if the variable is unset.
- **Diff Engine** (`scripts/diff.py`) — the core comparison logic. 10 finding types (two with subtypes): `ORPHANED_ACCOUNT`, `MISSING_MFA`, `INACTIVE_CREDENTIAL`, `GCP_SA_KEY_SPRAWL` (fixture-simulated), `IDENTITY_MAP_DRIFT` (two subtypes: `STALE_MAPPING`, `UNMAPPED_LIVE_USER`), `UNGOVERNED_SERVICE_ACCOUNT` (GCP-only, reuses `IDENTITY_MAP_DRIFT`'s live-vs-static comparison pattern). The GCP coverage expansion added: `OVERLY_PERMISSIVE_IAM_BINDING`, `GCP_SA_KEY_ROTATION_DRIFT`, `GCP_IDENTITY_MAP_DRIFT` (two subtypes: `STALE_MAPPING`, `UNMAPPED_LIVE_PRINCIPAL`), `PUBLIC_GCS_BUCKET` (synthetic-only; see Known Limitations for the per-check live/synthetic breakdown).
- **Reconciliation Orchestrator** (`scripts/reconcile.py`) — six `ThreadPoolExecutor` sources (`fetch_okta`, `fetch_aws`, `fetch_gcp`, `fetch_gcp_service_accounts`, `fetch_gcp_iam_bindings`, `fetch_gcp_key_metadata`); any one source's failure aborts the entire run (verified via `tests/test_failure_injection.py`, 8 cases).
- **Ledger** (`scripts/ledger.py`) — SQLite persistence; idempotent on a `run_timestamp + finding_id` composite key (adapted from a pattern originally written for a different mechanism; see `ADR-002`'s adaptation note); bounded queries (`get_recent_findings`, `get_occurrences_for_finding`) added specifically to back the automated log-review path without an unbounded table scan on every run.
- **Remediation Engine** (`scripts/remediate.py`) — only `INACTIVE_CREDENTIAL` is auto-remediated (it deletes an already-inactive AWS access key). `ORPHANED_ACCOUNT`, `MISSING_MFA`, `GCP_SA_KEY_SPRAWL`, and `IDENTITY_MAP_DRIFT` are alert-only. `UNGOVERNED_SERVICE_ACCOUNT` and the four GCP coverage-expansion types aren't in either set (see Known Limitations). A circuit breaker (`ADR-007`, default threshold 5) halts *all* auto-remediation for a run and fires a distinct `CIRCUIT_BREAKER_TRIPPED` alert if candidates exceed it. **`ADR-004`'s original text describes Okta deactivation as the sole automated action, which no longer matches this code; see the revision note in `ADR-004`.** This engine also has no production trigger yet (see Known Limitations).
- **Alerting** (`scripts/alerting.py`) — `publish_with_deadletter()` wraps every SNS publish; a failure is dead-lettered to a local JSON Lines file and logged rather than crashing a run mid-report.
- **S3 Ingest** (`scripts/s3_ingest.py`) — writes findings to this repo's own bucket as date-partitioned JSON Lines; `review_run()` runs an automated `RECURRING`/`VOLUME_ANOMALY` check against ledger history after every ingest, firing to a dedicated log-review SNS topic; `export_to_shared_lake()` (`ADR-008`) copies findings into okta-aws-siem-stage2's shared catalog for cross-project correlation, failing closed (dead-lettered, not raised) if that catalog is unreachable.
- **Heartbeat** (`scripts/heartbeat.py`) — meta-monitoring layer; fires `RECONCILIATION_STALLED` if no successful run completes within `HEARTBEAT_MAX_HOURS` (12). It catches failures the main pipeline can't detect about itself (auth expiry, timer misconfiguration, a crashed process).
- **Metrics** (`scripts/metrics.py`) — Prometheus counters/gauges/histograms wrapping `reconcile.py`/`remediate.py`/`alerting.py`'s outcomes, pushed best-effort to a Pushgateway; a metrics outage can never fail the pipeline it's describing.
- **Status Page Generator** (`scripts/generate_status.py`) — renders `status.json` (finding-type summary, last-run timestamp, recent findings) from Athena data; hooked into `run_reconciliation.sh`, gated on a successful run — a static page, not a Flask app (this repo has no dashboard server). Writes into a separate repo clone, `SITE_CONTENT_DIR` (optional; defaults to a `site-content-actual` sibling of `PROJECT_DIR` if unset — see `.env.example`; if that directory isn't a git clone of the site repo, the script's first `git pull` step fails with git's own error). The script then commits and pushes the regenerated `status.json` to that clone's origin `main` (`scripts/generate_status.py:149`).
- **AI Risk Narrative** (`scripts/generate_risk_narrative.py`) — Bedrock/Claude-generated narrative extension, run on demand; the reconciliation run does not call it. It's standalone and not part of the core engine.
- **RBAC Audit** (`k8s/rbac_audit.sh`) — live per-workload RBAC sweep. It reads the live ConfigMap's data, not the source file on disk; checking live state caught a bug in the script's own first draft.

---

## Technology Stack

| Layer | Technology | Justification |
|---|---|---|
| Language | Python 3.12 | `boto3`, Okta SDK, `google-cloud-*` clients; `ThreadPoolExecutor` for concurrent source fetches |
| Identity sources | Okta API, AWS IAM, GCP Cloud Asset Inventory + IAM Admin API | Three independently-governed planes reconciled against one static map |
| Persistence | SQLite (`db/`) | Idempotent composite-key ledger; no RDS dependency for a single-host pipeline |
| IaC (identity federation) | Terraform (`terraform/wif/`) | GCP Workload Identity Federation pool/provider — the AWS `<iam-admin-user>` identity authenticates to GCP with no long-lived GCP service account key |
| IaC (hosting) | Terraform (`terraform/gcp-hosting/`) | GCS static site + Cloudflare DNS/SSL/security-headers ruleset + WIF-federated GitHub Actions deploy |
| IaC (shared data lake) | Terraform (`terraform/shared_lake_export.tf`, `terraform/sns_log_review.tf`) | Glue table in okta-aws-siem-stage2's shared catalog (`ADR-008`); dedicated log-review SNS topic |
| Analytics | AWS Glue + Athena | Own dedicated table (`mcig_findings_db.findings`) plus a shared table (`mcig_governance_findings`) for cross-project correlation |
| Observability | Prometheus + Grafana + Pushgateway (k3s) | Host-side pipeline has no in-cluster workload to scrape directly; Pushgateway bridges the gap |
| Alerting routing | Shared Alertmanager (`keycloak` namespace, same cluster) | Same shared instance `iam-auditor-ai`'s Prometheus also routes to |
| IaC (observability) | Ansible (`kubernetes.core.k8s`) | Dashboards + alerting rules provisioned as code, not manual `kubectl`/ConfigMap edits |
| Scheduler | systemd user timer (6h cadence, `Persistent=true`) | Catches up on missed runs; `loginctl linger` keeps it running when logged out |
| AI (optional) | Amazon Bedrock — Claude | Standalone risk-narrative extension, run on demand and not called by the reconciliation run, never blocking the core engine |
| Runtime | RHEL 10 VM | Same host as `iam-auditor-ai`, `keycloak-iam-lab`, and other portfolio projects sharing the k3s cluster |

---

## Security & Governance Controls

There's no formal compliance-framework mapping for MIG. These are the controls the code implements, with the file each one lives in.

| Control | Implementation | File |
|---|---|---|
| Automated remediation circuit breaker | Halts *all* auto-remediation for a run and fires a distinct alert if candidates exceed a configured threshold (default 5) | `scripts/remediate.py`, `ADR-007` |
| Remediation scope limited to reversible, low-blast-radius actions | Only `INACTIVE_CREDENTIAL` is auto-remediated; four other types are alert-only, requiring human judgment. Five newer types aren't wired into either path yet (see Known Limitations) | `scripts/remediate.py` (see `ADR-004`'s revision note on this) |
| `NetworkPolicy` default-deny, negative-tested | Per-pod-scoped allow-lists for Prometheus/Pushgateway/Grafana; a throwaway unlabeled pod confirmed denied (`curl: (7)`) against all three Services | `k8s/*/network-policy.yaml`, `ITDR_WAVE_BUILD_LOG.md` |
| RBAC least-privilege, live-audited | `automountServiceAccountToken: false` on all three observability pods; live `kubectl auth can-i --list` confirms no elevated grants | `k8s/rbac_audit.sh` |
| Dead-letter alerting | SNS publish failures fail closed to a local JSON Lines file rather than crashing a run mid-report | `scripts/alerting.py` |
| Automated log-review anomaly detection | `RECURRING` (unresolved finding persisting across runs) and `VOLUME_ANOMALY` (finding count spikes vs. rolling average) checks, dedicated SNS topic | `scripts/s3_ingest.py::review_run()` |
| Meta-monitoring heartbeat | Fires if no successful run completes within 12 hours — catches pipeline failures invisible to the pipeline itself | `scripts/heartbeat.py` |
| Verification methodology | Five standing habits, each tied to evidence in the build logs | `docs/adr/ADR-009-verification-methodology.md` |

---

## Known Limitations

I'd rather list what isn't proven than let a green test count imply it is. Tests against synthetic data are stated as such in the table below.

- **`RemediationEngine` has no production trigger.** Only `tests/test_circuit_breaker.py` instantiates it, and `run_reconciliation.sh` calls only `reconcile.py`. The circuit breaker and `INACTIVE_CREDENTIAL` auto-remediation are tested, but nothing invokes them on a schedule today.
- **`ADR-004` is out of date against `remediate.py`.** Its statement that Okta deactivation is the sole automated remediation action no longer matches `AUTO_REMEDIATE_TYPES` / `ALERT_ONLY_TYPES`. I've noted this in the ADR's own revision note.
- **Cross-project correlation hasn't fired a live row yet.** The join (`mcig_governance_findings` ⋈ `iam_auditor_findings`) works and is code-verified, but my lab's flagged identities don't overlap with real IAM users in the shared AWS account.
- **`okta_siem_logs`** (okta-aws-siem-stage2's data, behind the session/token signal panel). When I wrote this, rows were still arriving from a hand-deployed poller on okta-aws-siem-stage2's EC2 instance, and they carried heavy duplication — measured at 9,828 rows against 26 distinct events across the 2026-10-10 through 2026-10-16 date partitions (two of the 26 were published on 2026-10-08). That poller's timer was paused on 2026-10-16, so no new rows arrive. On 2026-10-19 okta-aws-siem-stage2 added a `uuid` column and a Terraform-managed `okta_siem_logs_dedup` view that keeps one row per `uuid` (falling back to a key built from `target` and `published` when `uuid` is null; `ADR-008`'s correction note covers the cause), and the panel now queries that view; the base table still holds the duplicate rows. The panel's outer `SELECT DISTINCT` is kept as a guard on the join.
- **Meta-monitoring runs on the same VM it watches.** The heartbeat timer, Prometheus and Alertmanager all run on the one RHEL 10 VM that runs the reconciliation timer, so a VM outage silences all of them together. `Persistent=true` only catches up the missed reconciliation run once the VM is back. The heartbeat covers a stalled or failing pipeline, not a host that is down.
- **Live vs. synthetic verification varies by GCP finding type.** Only one of the five below has a fully live-verified positive case:

  | Finding type | Positive case | Negative case |
  |---|---|---|
  | `GCP_SA_KEY_SPRAWL` | Fixture-simulated. Org policy blocks real key creation, so this type has never fired against genuinely live key data | Fixture-simulated (no real-data test exists yet) |
  | `OVERLY_PERMISSIVE_IAM_BINDING` | Live: flagged the one real `roles/owner` binding on the lab project | Live (lab project) |
  | `GCP_SA_KEY_ROTATION_DRIFT` | Fixture-simulated, for the same org-policy reason: no real overdue key can exist to test against | Live (lab project) |
  | `GCP_IDENTITY_MAP_DRIFT` | `UNMAPPED_LIVE_PRINCIPAL`: live (2 real unmapped principals). `STALE_MAPPING`: fixture-simulated | Live (lab project) |
  | **`PUBLIC_GCS_BUCKET`** | **Synthetic-only: no real bucket exists in the lab project; this finding type has never fired against genuinely live bucket data** | Live (the lab project's real IAM bindings confirm no bucket resource exists at all) |

  `OVERLY_PERMISSIVE_IAM_BINDING` is the only check in this table with a fully live-verified positive case.
- **Five finding types aren't wired into `remediate.py`.** `UNGOVERNED_SERVICE_ACCOUNT` and the four GCP coverage-expansion types (`OVERLY_PERMISSIVE_IAM_BINDING`, `GCP_SA_KEY_ROTATION_DRIFT`, `GCP_IDENTITY_MAP_DRIFT`, `PUBLIC_GCS_BUCKET`) are in neither `AUTO_REMEDIATE_TYPES` nor `ALERT_ONLY_TYPES`, so they fall through unhandled. That's moot while the engine has no production trigger, but it's a gap in the mapping itself.
- **NHI governance covers GCP service accounts only.** AWS IAM role governance, redefining `ORPHANED_ACCOUNT` for service accounts, an MFA-equivalent check for NHIs, and extending `INACTIVE_CREDENTIAL` to IAM roles are all out of scope. I ruled them out on purpose.
- **Azure/Entra ID has no coverage in this repo, by design** (`ADR-006`). The Azure RBAC detection in `iam-auditor-ai` is the only Azure-adjacent work in my portfolio, and it's fixture-based.

---

## Prerequisites

- AWS account with IAM, S3, SNS, Glue, and Athena access under the `<iam-admin-user>` identity
- Okta org with an admin-scoped API token (lifecycle actions require it)
- Two GCP projects (`ADR-005`) — a lab project (service accounts, WIF federation) and a hosting project (static site), kept IAM-isolated from each other
- GCP Workload Identity Federation pool federated to the AWS `<iam-admin-user>` identity — no long-lived GCP service account keys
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
pip install -r requirements.txt -r requirements-dev.txt   # dev file: pytest, needed for the test suite

# 4. Configure
cp .env.example .env
# Required vars include AWS_REGION, AWS_ACCOUNT_ID, S3_DATA_LAKE_BUCKET,
# OKTA_ORG_URL, OKTA_SECRET_ARN, GCP_LAB_PROJECT_ID, LAB_ADMIN_IAM_USER, GCP_SECRET_ARN,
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
#    ITDR_WAVE_BUILD_LOG.md for the unit definitions
loginctl enable-linger "$(whoami)"
# systemctl --user enable --now mcig-reconcile.timer

# 8. Optional: observability stack (Prometheus/Grafana/Alertmanager)
#    The Grafana admin password and the two Athena datasource values live
#    in a mode-600 vars file outside the repo, so a re-run supplies the
#    same values. Grafana applies the admin password only when its data
#    volume is first initialised, so a password generated anew on each
#    run would drift from the real one.
VF="$HOME/.config/mig-observability-vars.json"
# First run only: create the file, then replace the two Athena
# placeholders with real values before continuing.
[ -e "$VF" ] || (umask 077; cat > "$VF" <<EOF
{"grafana_admin_password": "$(openssl rand -base64 18 | tr -d '/+=')",
 "athena_aws_access_key_id": "<AWS key id for the Athena datasource>",
 "athena_aws_secret_access_key": "<its secret access key>"}
EOF
)
ansible-playbook -i ansible/inventory/hosts.ini \
  ansible/playbooks/provision_mig_observability.yml \
  -e "@${VF}"
```

---

## Verification

```bash
# Full test suite — 112 tests (set the variables listed in .env.example first)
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
│   ├── diff.py                     # Core comparison logic — 10 finding types (two with subtypes)
│   ├── reconcile.py                # Orchestration entrypoint — 6 sources, 3 in parallel
│   ├── remediate.py                # Circuit-breaker-gated remediation (1 auto type, 4 alert-only;
│   │                                # 5 types unhandled — see Known Limitations)
│   ├── ledger.py                   # SQLite persistence — idempotent composite key
│   ├── alerting.py                 # publish_with_deadletter() — dead-letter on SNS failure
│   ├── s3_ingest.py                # Own bucket export + log-review + shared-lake export (ADR-008)
│   ├── heartbeat.py                # Meta-monitoring — stalled-pipeline detection
│   ├── metrics.py                  # Prometheus instrumentation — best-effort, non-blocking
│   ├── generate_status.py          # Static status page data generator
│   ├── generate_risk_narrative.py  # Optional Bedrock AI narrative — standalone, not core
│   ├── config.py                   # Env var + Secrets Manager resolution
│   └── clients/                    # okta_client.py, aws_client.py, gcp_client.py
├── tests/                          # 112 tests — diff, remediation, idempotency, failure
│                                    # injection, circuit breaker, identity-map drift,
│                                    # log review, shared export, ungoverned service accounts,
│                                    # overly-permissive IAM bindings, SA key rotation drift,
│                                    # GCP identity-map drift, public GCS buckets
├── terraform/
│   ├── wif/                        # GCP Workload Identity Federation
│   ├── gcp-hosting/                # Static site + Cloudflare
│   ├── shared_lake_export.tf       # Shared Glue tables (ADR-008) — own + iam-auditor-ai's
│   └── sns_log_review.tf           # Dedicated log-review SNS topic
├── k8s/                            # Prometheus/Pushgateway/Grafana manifests + RBAC audit
│                                    # — see k8s/README.md
├── ansible/                        # Provisions k8s/ as code (kubernetes.core.k8s)
├── config/
│   └── identity_map.json           # Static cross-plane identity map (GCP project templated from env)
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
└── ITDR_WAVE_BUILD_LOG.md          # ITDR Wave build log, Sub-waves 1–4 (Sub-wave 5 = ADRs, see docs/adr/)
```

---

## Related Projects

| Project | Repo | Relationship |
|---|---|---|
| iam-auditor-ai | [ReneeBuildsTech/iam-auditor-ai](https://github.com/ReneeBuildsTech/iam-auditor-ai) | ITDR Wave peer — shared Alertmanager routing (`keycloak` namespace) and a cross-project Athena correlation dashboard (`mcig_governance_findings` ⋈ `iam_auditor_findings`, hosted in this repo's Grafana). No live correlation rows yet; see Known Limitations. |
| okta-aws-siem-stage2 | [ReneeBuildsTech/okta-aws-siem-stage2](https://github.com/ReneeBuildsTech/okta-aws-siem-stage2) | Owns the shared `org-siem-logs` S3 bucket and Glue catalog this repo exports into (`ADR-008`); also the source of the Okta session/token signal panel, which now reads its `okta_siem_logs_dedup` view (added 2026-10-19) rather than the duplicate-heavy base table; its ingest poller was paused on 2026-10-16 (see `ADR-008`'s correction note) |
| ciem-engine | [ReneeBuildsTech/ciem-engine](https://github.com/ReneeBuildsTech/ciem-engine) | Platform sibling: least-privilege recommendations from effective permissions; correlates with this repo's findings (the tests use synthetic findings today) |
| zero-trust-mcp | [ReneeBuildsTech/zero-trust-mcp](https://github.com/ReneeBuildsTech/zero-trust-mcp) | Platform sibling: zero-trust access-control proxy for MCP servers; its audit output is designed to pair with this repo's and ciem-engine's findings (exporter-only) |

**Note on repository history:** History was rewritten before public release to remove environment-specific identifiers.

**Author:** [ReneeBuilds.com](https://reneebuilds.com)
