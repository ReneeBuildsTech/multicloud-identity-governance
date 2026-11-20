# multicloud-identity-governance (MIG)

## Project overview
Multi-cloud identity governance & entitlement engine spanning AWS, GCP, and
Okta. Decentered from Azure/Entra ID by design (see repo ADRs) — Azure is a
future, unprioritized add-on, not part of the core project.

## Build & verify commands
- Terraform: `terraform plan` / `terraform apply` from `terraform/gcp-hosting/`
- Kubernetes: `kubectl apply -f k8s/` — confirm live state with `kubectl get`
  after every apply, don't assume success from a clean exit code
- Ansible: `ansible-playbook -i ansible/inventory/hosts.ini ansible/playbooks/provision_mig_observability.yml -e "@$HOME/.config/mig-observability-vars.json"` (mode-600 file holding grafana_admin_password, athena_aws_access_key_id and athena_aws_secret_access_key)
  — idempotent, confirm with a second run reporting `changed=0`
- Tests: `source venv/bin/activate && python -m pytest tests/ -q`

## Verification standard (non-negotiable)
- Nothing is marked "done," "complete," or "verified" without live,
  reproducible command output backing the claim
- Don't summarize a result as successful based on an assumed state — show
  the actual `kubectl get`, `curl`, log line, or metric that proves it
- If a claim can't be verified live, say so explicitly rather than
  presenting it as confirmed

## Current initiative: ITDR Wave — COMPLETE
Platform-wide Observability & Response enhancement spanning this repo and
`iam-auditor-ai`. All 5 sub-waves closed; see `ADR-010-platform-wide-observability.md`
for the wave's closing narrative and `ADR-009-verification-methodology.md`
for the verification discipline applied throughout. Named gaps were
carried forward on purpose (not hidden) — see ADR-010's Consequences
section — so "complete" means the scoped work closed, not that every
adjacent gap was fixed.

Branch: `feature/observability-hardening` (merged into `main`)

Sub-wave sequence (all closed, kept here as a historical record):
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
- `iam-auditor-ai` — paired repo for ITDR Wave cross-project work
- [FILL] other related repo links as needed
