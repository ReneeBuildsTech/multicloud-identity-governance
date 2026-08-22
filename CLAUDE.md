# multicloud-identity-governance (MIG)

## Project overview
Multi-cloud identity governance & entitlement engine spanning AWS, GCP, and
Okta. Decentered from Azure/Entra ID by design (see repo ADRs) — Azure is a
future, unprioritized add-on, not part of the core project.

## Build & verify commands
- Terraform: `terraform plan` / `terraform apply` from `terraform/gcp-hosting/`
- Kubernetes: `kubectl apply -f k8s/` — confirm live state with `kubectl get`
  after every apply, don't assume success from a clean exit code
- Ansible: `ansible-playbook -i ansible/inventory/hosts.ini ansible/playbooks/provision_mig_observability.yml -e "grafana_admin_password=..."`
  — idempotent, confirm with a second run reporting `changed=0`
- Tests: `source venv/bin/activate && python -m pytest tests/ -q`

## Verification standard (non-negotiable)
- Nothing is marked "done," "complete," or "verified" without live,
  reproducible command output backing the claim
- Don't summarize a result as successful based on an assumed state — show
  the actual `kubectl get`, `curl`, log line, or metric that proves it
- If a claim can't be verified live, say so explicitly rather than
  presenting it as confirmed

## Current initiative: ITDR Wave
Platform-wide Observability & Response enhancement spanning this repo and
`iam-auditor-ai` (P4). Full scope tracked outside this repo; ask before
assuming scope — do not invent scope items.

Branch: `feature/observability-hardening`

Sub-wave sequence (do not jump ahead — confirm current sub-wave before
starting work):
1. Foundation — Grafana/Prometheus, Ansible-as-code provisioning,
   NetworkPolicy, ServiceAccount/RBAC audit
2. Detection & findings — 4th Azure-RBAC finding type, detection-latency
   metric, tested FP/FN note, JIT/time-bound access
3. Cross-project layer — correlation dashboard, session/token risk signal,
   Alertmanager routing consistency (spans both repos)
4. NHI governance — entitlement engine extended to service
   accounts/workload identities
5. Docs/ADRs — observability ADR, Verification Methodology ADR

## Conventions (match existing portfolio pattern)
- Plain Prometheus rule files, not Operator/CRDs
- NetworkPolicy scoped to named pods only, never namespace-wide
- Postgres/other stateful services pinned by version tag, not `latest`
  or digest
- Every wave gets a `WAVE_BUILD_LOG.md` (this one: `ITDR_WAVE_BUILD_LOG.md`)
  documenting real findings, bugs, and root causes — don't smooth over
  friction in the summary

## Related repos
- `iam-auditor-ai` (P4) — paired repo for ITDR Wave cross-project work
- [FILL] other related repo links as needed
