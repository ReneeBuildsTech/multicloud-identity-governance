# ITDR Wave, Sub-wave 1: Grafana + Prometheus Foundation for MIG

Deployed to the `mig` namespace on the same single-node k3s cluster
(`rhel10-iam.local`) that already hosts `grc-p1`, `keycloak`, and
`pam-sim`. MIG's real workload (`reconcile.py`, `remediate.py`) runs as
host-side systemd-timer-invoked processes on that same VM, not as
in-cluster pods — so unlike those other namespaces' apps, there is
nothing here for Prometheus to scrape directly. A Pushgateway bridges the
host processes' metrics in.

## Layout

```
k8s/
├── 00-namespace.yaml          # `mig` namespace
├── prometheus/
│   ├── configmap.yaml         # scrape config: one static job, mig_pushgateway
│   ├── rules-configmap.yaml   # plain Prometheus rule file, no Operator/CRDs
│   ├── deployment.yaml        # PVC + Deployment + Service
│   └── network-policy.yaml
├── pushgateway/
│   ├── deployment.yaml        # Deployment + NodePort Service (host bridge)
│   └── network-policy.yaml
├── grafana/
│   ├── deployment.yaml        # PVC + Deployment + Service
│   ├── datasources-configmap.yaml
│   ├── dashboard-provider-configmap.yaml
│   ├── dashboard.json         # the actual dashboard, kept as plain JSON —
│   │                          # Ansible wraps it into a ConfigMap at apply
│   │                          # time (see ansible/), not committed pre-wrapped
│   └── network-policy.yaml
└── rbac_audit.sh              # live per-workload RBAC sweep

ansible/
├── inventory/hosts.ini
└── playbooks/provision_mig_observability.yml
```

## Reproducing this from scratch

```bash
# 1. Credentials: a mode-600 vars file outside the repo, never committed,
#    never silently defaulted (the playbook fails loudly if a value is
#    missing). It holds grafana_admin_password plus the two Athena
#    datasource values, athena_aws_access_key_id and
#    athena_aws_secret_access_key. Create it once; later runs reuse it,
#    because Grafana applies the admin password only at first start.
VF="$HOME/.config/mig-observability-vars.json"
# First run only: create the file, then replace the two Athena
# placeholders with real values before continuing.
[ -e "$VF" ] || (umask 077; cat > "$VF" <<EOF
{"grafana_admin_password": "$(openssl rand -base64 18 | tr -d '/+=')",
 "athena_aws_access_key_id": "<AWS key id for the Athena datasource>",
 "athena_aws_secret_access_key": "<its secret access key>"}
EOF
)

# 2. Apply everything via Ansible (kubernetes.core.k8s module) — this is
#    the deliberate objective for this sub-wave: dashboards + alerting
#    rules provisioned as code, not `kubectl apply` / `kubectl create
#    configmap --from-file` / manual ConfigMap edits.
ansible-playbook -i ansible/inventory/hosts.ini \
  ansible/playbooks/provision_mig_observability.yml \
  -e "@${VF}"

# Re-running the same command is idempotent — verified live, second run
# reports changed=0 across every task (see ITDR_WAVE_BUILD_LOG.md).

# 3. Point host-side scripts at the Pushgateway (NodePort, since the
#    scripts run on this same VM, outside the cluster):
export PUSHGATEWAY_URL="http://<node-ip>:30091"
```

`ansible_python_interpreter=/usr/bin/python3` is pinned explicitly in
`ansible/inventory/hosts.ini` — running this playbook from a shell with
this repo's own `venv` activated (this project's documented normal
workflow, via `session_start.sh`) would otherwise have Ansible's
interpreter auto-discovery pick that venv instead, which doesn't have the
`kubernetes` Python client installed. See `ITDR_WAVE_BUILD_LOG.md` for the
full story.

## Design decisions and why

- **NodePort + `externalTrafficPolicy: Local` for the Pushgateway, not
  ClusterIP.** The push source (`scripts/metrics.py`, invoked by
  `run_reconciliation.sh`) has no in-cluster identity to route through —
  it's a plain host process. `externalTrafficPolicy: Local` is safe here
  specifically because this is a single-node cluster (confirmed via
  `kubectl get nodes` — one node). The actual source IP the pod observes
  for this host-originated traffic turned out to be `10.42.0.1` (the cni0
  bridge gateway, a kube-proxy hairpin-NAT artifact), not the loopback or
  LAN address originally assumed — tested live with `tcpdump`, not
  guessed. Full story in `ITDR_WAVE_BUILD_LOG.md`.

- **`automountServiceAccountToken: false` on all three pods, no named
  ServiceAccounts.** Matches `grc-access-ai`'s exact established
  convention for this same trio (Prometheus/Grafana/Pushgateway all have
  no need to call the K8s API — static scrape config only, confirmed via
  `k8s/rbac_audit.sh`). No point creating dedicated ServiceAccounts for
  workloads that structurally can't and shouldn't reach the API at all.

- **Alerting rules loaded and routed to a shared Alertmanager**
  (`keycloak` namespace, same cluster) — built in Sub-wave 3.
  `prometheus/configmap.yaml`'s `alerting: alertmanagers:` block points
  at `alertmanager.keycloak.svc.cluster.local:9093`, with a matching
  egress `NetworkPolicy` rule; the shared Alertmanager's own ingress
  rules were updated to allow both this namespace and `iam-auditor-ai`'s.
  `MIGReconciliationStale` was confirmed transitioning `pending` →
  `firing` and showing `active` in that shared Alertmanager's own
  `/api/v2/alerts`, in the same verification pass that confirmed
  `iam-auditor-ai`'s `IAMAuditorScanStale`. Full story in
  `ITDR_WAVE_BUILD_LOG.md`.

- **Grafana datasource as a ConfigMap, not a Secret** (deviates from
  `grc-p1`'s pattern). MIG's Grafana has exactly one datasource
  (Prometheus, plain HTTP, no credentials) — a Secret would add no
  confidentiality here. Revisit if a credentialed datasource is ever
  added.

- **Real metrics instrumentation, not synthetic-only** (per explicit
  direction this sub-wave). `scripts/metrics.py` wraps
  `reconcile.py`/`remediate.py`/`alerting.py`'s existing outcomes with
  Prometheus counters/gauges/histograms, pushed best-effort — a metrics
  outage can never fail the pipeline it's describing. `reconcile.py`'s
  push was verified against a real reconciliation run and a real deployed
  Pushgateway. `remediate.py`'s was not — see
  "Known gaps" in `ITDR_WAVE_BUILD_LOG.md` for why (its `RemediationEngine`
  has no production trigger, and calling it with synthetic data still
  makes real AWS/SNS calls).

## Verification

Every claim above has a live command/output backing it in
`ITDR_WAVE_BUILD_LOG.md` — NodePort source-IP test, real reconciliation
run with metrics landing in Prometheus and rendering through Grafana's own
datasource proxy, NetworkPolicy allow *and* deny paths both tested, and
the RBAC audit's full live output (including the bug the audit script's
own first draft caught in itself).
